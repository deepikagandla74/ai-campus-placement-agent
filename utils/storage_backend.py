"""
Pluggable File Storage Backend (utils/storage_backend.py)
=======================================================
Separates file storage operations (`save`, `read`, `delete`, `exists`) from
application routes so self-hosted deployments can switch between local disk
and object storage via `STORAGE_BACKEND` without changing route logic (#1275).
"""

import os
from abc import ABC, abstractmethod
from typing import Dict, Optional


class StorageBackend(ABC):
    @abstractmethod
    def save(self, key: str, data: bytes) -> str:
        pass

    @abstractmethod
    def read(self, key: str) -> bytes:
        pass

    @abstractmethod
    def delete(self, key: str) -> bool:
        pass

    @abstractmethod
    def exists(self, key: str) -> bool:
        pass


class LocalDiskStorageBackend(StorageBackend):
    def __init__(self, base_dir: str) -> None:
        self.base_dir = os.path.abspath(base_dir)
        os.makedirs(self.base_dir, exist_ok=True)

    def _safe_path(self, key: str) -> str:
        clean = key.replace("\\", "/").lstrip("/")
        target = os.path.abspath(os.path.join(self.base_dir, clean))
        if not target.startswith(self.base_dir):
            raise ValueError("Invalid storage key path traversal detected.")
        return target

    def save(self, key: str, data: bytes) -> str:
        path = self._safe_path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return key

    def read(self, key: str) -> bytes:
        with open(self._safe_path(key), "rb") as f:
            return f.read()

    def delete(self, key: str) -> bool:
        path = self._safe_path(key)
        if os.path.exists(path):
            os.remove(path)
            return True
        return False

    def exists(self, key: str) -> bool:
        return os.path.exists(self._safe_path(key))


class InMemoryObjectStorageBackend(StorageBackend):
    """Drop-in object-storage adapter for testing or S3-compatible mocks."""

    def __init__(self) -> None:
        self._objects: Dict[str, bytes] = {}

    def save(self, key: str, data: bytes) -> str:
        self._objects[key] = data
        return key

    def read(self, key: str) -> bytes:
        if key not in self._objects:
            raise FileNotFoundError(key)
        return self._objects[key]

    def delete(self, key: str) -> bool:
        return self._objects.pop(key, None) is not None

    def exists(self, key: str) -> bool:
        return key in self._objects


def get_storage_backend(backend_type: Optional[str] = None, base_dir: str = "instance/uploads") -> StorageBackend:
    kind = (backend_type or os.environ.get("STORAGE_BACKEND", "local")).lower()
    if kind == "object":
        return InMemoryObjectStorageBackend()
    return LocalDiskStorageBackend(base_dir=base_dir)
