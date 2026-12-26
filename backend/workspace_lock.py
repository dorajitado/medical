"""An OS-owned exclusive lock protects one workspace before recovery SQL.

The lock is held for the API lifespan, not represented by a stale PID file.
Windows releases its byte-range lock on process exit, including a crash. Other
platforms use flock so isolated regression tests remain portable.
"""
import os
from pathlib import Path


class WorkspaceBusy(RuntimeError):
    """Another live application already owns this workspace."""


class WorkspaceLock:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.file = None

    def acquire(self):
        """Fail before opening SQLite or changing another process's job state."""
        if self.file is not None:
            raise WorkspaceBusy('이 작업 공간은 이미 실행 중입니다.')
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / '.workspace.lock'
        if path.resolve().parent != self.root or path.is_symlink():
            raise WorkspaceBusy('작업 공간 잠금 경로를 확인할 수 없습니다.')
        handle = os.fdopen(os.open(path, os.O_RDWR | os.O_CREAT, 0o600), 'r+b')
        try:
            if os.name == 'nt':
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.file = handle
        except OSError as exc:
            handle.close()
            raise WorkspaceBusy('이 작업 공간은 다른 앱에서 실행 중입니다. 기존 창을 사용해 주세요.') from exc

    def release(self):
        """Never unlink the inode: another process may already be waiting on it."""
        if self.file is not None:
            self.file.close()
            self.file = None

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *_):
        self.release()
