"""Apply a reviewed rigid LPS transform to actual prior CT intensities.

Only the requested current plane is produced. Sampling outside the prior field
is explicitly invalid, never a normal/air result. No registration optimization,
deformable correction or lesion identity is inferred by this display operation.
"""
import threading
import nibabel as nib
import numpy as np
from scipy.ndimage import map_coordinates

PREVIEW_LOCK = threading.Lock()
FLIP = np.diag([-1., -1., 1., 1.])


def preview_plane(analysis, current_run, prior_run, matrix_lps, z=None):
    """Return current/prior/valid planes in row-major YX order and source refs."""
    with PREVIEW_LOCK:
        current = analysis.result(current_run)
        prior = analysis.result(prior_run)
        matrix = np.asarray(matrix_lps, dtype=float)
        if (matrix.shape != (4,4) or not np.all(np.isfinite(matrix)) or
                not np.allclose(matrix[3], [0,0,0,1], atol=1e-8) or
                not np.allclose(matrix[:3,:3].T@matrix[:3,:3], np.eye(3), atol=1e-6) or
                not np.isclose(np.linalg.det(matrix[:3,:3]), 1, atol=1e-6)):
            raise ValueError('유효한 강체 LPS 정합 행렬이 필요합니다.')
        shape = current['shape_xyz']; prior_shape = np.array(prior['shape_xyz'])
        if shape[0]*shape[1] > 1_048_576:
            raise ValueError('정합 미리보기 단면의 초기 표시 한도를 초과했습니다.')
        z = shape[2]//2 if z is None else z
        if type(z) is not int or not 0 <= z < shape[2]:
            raise ValueError('현재 CT 단면 범위를 벗어났습니다.')
        current_image = nib.load(analysis.directory(current_run)/'input.nii.gz')
        prior_image = nib.load(analysis.directory(prior_run)/'input.nii.gz')
        x,y = np.meshgrid(np.arange(shape[0]),np.arange(shape[1]),indexing='ij')
        grid = np.array([x.ravel(),y.ravel(),np.full(x.size,z),np.ones(x.size)])
        current_lps = FLIP@current_image.affine
        prior_lps = FLIP@prior_image.affine
        mapping = np.linalg.inv(prior_lps)@np.linalg.inv(matrix)@current_lps
        coordinates = (mapping@grid)[:3]
        valid = np.all((coordinates >= -1e-6)&(coordinates <= prior_shape[:,None]-1+1e-6),axis=0)
        values = np.full(x.size,-1024.,dtype=np.float32)
        if np.any(valid):
            # Read only the bounding slab needed by this transformed plane.
            chosen = np.clip(coordinates[:,valid],0,prior_shape[:,None]-1)
            low = np.floor(chosen.min(axis=1)).astype(int)
            high = np.minimum(np.ceil(chosen.max(axis=1)).astype(int)+1,prior_shape)
            slab = np.asarray(prior_image.dataobj[tuple(slice(a,b) for a,b in zip(low,high))],dtype=np.float32)
            values[valid] = map_coordinates(slab,chosen-low[:,None],order=1,mode='nearest',prefilter=False)
        now = np.asarray(current_image.dataobj[:,:,z],dtype=np.float32)
        if not np.all(np.isfinite(now)) or not np.all(np.isfinite(values)):
            raise ValueError('CT 강도값에 유효하지 않은 수치가 있습니다.')
        def plane(array): return np.asarray(array).reshape(shape[:2]).T.ravel().tolist()
        return {'width':shape[0],'height':shape[1],'z':z,'depth':shape[2],
                'current_hu':now.T.ravel().tolist(),'prior_hu':plane(values),'prior_valid':plane(valid),
                'overlap_fraction':float(valid.mean()),'spacing_xy':current['source']['geometry'].get('spacing_xyz',current.get('spacing_xyz', [1,1]))[:2],
                'current_run':current_run,'prior_run':prior_run,'matrix_prior_to_current_lps':matrix.tolist(),
                'source_hashes':{'current':current['source']['input_sha256'],'prior':prior['source']['input_sha256']},
                'limitation':'수동 강체 정합 표시입니다. 호흡/변형 보정·자동 동일 병변·성장 판정이 아닙니다.'}
