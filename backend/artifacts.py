"""Shared verification of immutable analysis artifacts for every consumer.

Hash checks are cached by expected digest and actual file identity/size/mtime.
Changing a file invalidates the cache; failed verification is never cached.
This detects accidental modification, not a hostile OS administrator preserving
all filesystem metadata. New runs also bind JSON/metrics hashes in SQLite.
"""
import hashlib
import json
from pathlib import Path
import re
import threading
import nibabel as nib
import numpy as np
from .geometry import GeometryError

FILES = {'result.json', 'source.json', 'metrics.json', 'input.nii.gz', 'labels.npy', 'components.npy', 'detection-boxes.json'}


class ArtifactValidator:
    def __init__(self):
        self.cache = {}
        self.lock = threading.RLock()

    def digest(self, folder: Path, name: str, expected=None):
        """Read only fixed run-local filenames; retain no patient pixel data."""
        if name not in FILES or (folder/name).resolve().parent != folder.resolve():
            raise GeometryError('분석 산출물의 관리 경로가 유효하지 않습니다.')
        path = folder/name
        stat = path.stat()
        signature = (str(path.resolve()), stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        if expected is not None and not re.fullmatch(r'[0-9a-f]{64}', str(expected)):
            raise GeometryError('분석 산출물의 원래 해시가 없습니다.')
        with self.lock:
            digest = self.cache.get(signature)
            if digest is None:
                hasher = hashlib.sha256()
                with path.open('rb') as source:
                    for block in iter(lambda: source.read(1024*1024), b''):
                        hasher.update(block)
                digest = hasher.hexdigest()
                if len(self.cache) >= 256:
                    self.cache.pop(next(iter(self.cache)))
                self.cache[signature] = digest
        if expected is not None and digest != expected:
            raise GeometryError('분석 산출물이 변경되거나 손상되었습니다. 완료 근거로 사용할 수 없습니다.')
        return digest

    def validate(self, folder: Path, result, manifest=None):
        """Validate both historical recorded hashes and new DB-bound manifests.

        Historical runs have no independent JSON hash. Their original recorded
        input/mask hashes are still mandatory; never silently bless legacy JSON
        with a newly generated authenticity claim.
        """
        if manifest is not None:
            if not isinstance(manifest, dict) or not {'result.json','metrics.json','source.json','input.nii.gz','labels.npy'} <= manifest.keys():
                raise GeometryError('분석 산출물 목록이 불완전합니다.')
            for name, expected in manifest.items():
                self.digest(folder, name, expected)
        shape = result['shape_xyz']
        if len(shape) != 3 or any(type(n) is not int or n <= 0 for n in shape):
            raise GeometryError('분석 산출물의 격자 크기가 유효하지 않습니다.')
        source = result['source']
        if shape != source['geometry']['shape_xyz'] or len(source['sources']) != shape[2]:
            raise GeometryError('분석 산출물과 원본 격자/단면 수가 다릅니다.')
        recorded_source = json.loads((folder/'source.json').read_text(encoding='utf-8'))
        if recorded_source != source:
            raise GeometryError('분석 결과와 원본 출처 기록이 다릅니다.')
        expected_files = {'labels.npy': result['labels_sha256']}
        if result.get('components_sha256'):
            expected_files['components.npy'] = result['components_sha256']
        if result.get('boxes_sha256'):
            expected_files['detection-boxes.json'] = result['boxes_sha256']
        self.digest(folder, 'input.nii.gz', source['input_sha256'])
        image = nib.load(folder/'input.nii.gz')
        # NIfTI-1 sform stores float32 coefficients. Allow micron-scale header
        # quantization, while the input content digest remains exact.
        if list(image.shape) != shape or not np.allclose(image.affine, source['affine_ras'], atol=1e-3, rtol=0):
            raise GeometryError('분석 입력 영상의 격자/공간 정보가 다릅니다.')
        for name, expected in expected_files.items():
            self.digest(folder, name, expected)
            if name.endswith('.npy'):
                array = np.load(folder/name, mmap_mode='r', allow_pickle=False)
                try:
                    if list(array.shape) != shape or not np.issubdtype(array.dtype, np.integer):
                        raise GeometryError('분석 마스크의 격자/자료형이 유효하지 않습니다.')
                finally:
                    # Exception tracebacks can retain locals on Windows. Close
                    # the mapping explicitly so backup/deletion can proceed.
                    if isinstance(array, np.memmap): array._mmap.close()

    def capture(self, folder: Path, result):
        """Bind only fully verified worker output before publishing completion."""
        self.validate(folder, result)
        names = {'result.json','source.json','metrics.json','input.nii.gz','labels.npy'}
        if result.get('components_sha256'): names.add('components.npy')
        if result.get('boxes_sha256'): names.add('detection-boxes.json')
        return {name:self.digest(folder, name) for name in sorted(names)}
