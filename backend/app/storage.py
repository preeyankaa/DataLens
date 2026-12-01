"""
app/storage.py

Where uploaded files live. Today that is a folder on disk. Later the same
three methods can be backed by Amazon S3 without touching the rest of the app.
"""

import shutil
from pathlib import Path

from app.config import settings


class StorageError(RuntimeError):
    pass


class LocalStorage:
    def __init__(self, root):
        self.root = Path(root)

    def _path(self, key):
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:
            raise StorageError("Invalid storage key.")
        return path

    def save(self, key, data):
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".part")
        tmp.write_bytes(data)
        tmp.replace(path)

    def load(self, key):
        path = self._path(key)
        if not path.exists():
            raise StorageError("The stored file is missing.")
        return path.read_bytes()

    def delete(self, key):
        path = self._path(key)
        if path.exists():
            path.unlink()
        parent = path.parent
        try:
            if parent != self.root.resolve() and not any(parent.iterdir()):
                parent.rmdir()
        except OSError:
            pass

    def delete_prefix(self, prefix):
        path = self._path(prefix)
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)


storage = LocalStorage(settings.storage_dir)


def get_storage():
    return storage
