"""Object storage abstraction: local filesystem or MinIO."""

from __future__ import annotations

import io
import json
import os
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from app.config import Settings, get_settings


class Storage(Protocol):
    def put_bytes(self, key: str, data: bytes, content_type: str = ...) -> None: ...
    def get_bytes(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def list_prefixes(self, prefix: str) -> list[str]: ...


def _retry_on_windows_lock(fn: Callable, attempts: int = 10):
    """Retry fn on PermissionError.

    On Windows a file can't be replaced (or sometimes opened) while another
    handle has it open, e.g. a concurrent status request reading book.json,
    or antivirus / the search indexer scanning it. These locks are transient.
    """
    for attempt in range(attempts):
        try:
            return fn()
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root.resolve()):
            raise ValueError(f"invalid key: {key}")
        return path

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_bytes(data)
        try:
            _retry_on_windows_lock(lambda: os.replace(tmp, path))
        finally:
            tmp.unlink(missing_ok=True)

    def get_bytes(self, key: str) -> bytes:
        try:
            return _retry_on_windows_lock(self._path(key).read_bytes)
        except FileNotFoundError as exc:
            raise KeyError(key) from exc

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def list_prefixes(self, prefix: str) -> list[str]:
        base = self._path(prefix) if prefix else self.root
        if not base.is_dir():
            return []
        return sorted(p.name for p in base.iterdir() if p.is_dir())


class MinioStorage:
    def __init__(self, settings: Settings):
        from minio import Minio

        self.bucket = settings.minio_bucket
        self.client = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_root_user,
            secret_key=settings.minio_root_password,
            secure=settings.minio_secure,
        )
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        self.client.put_object(self.bucket, key, io.BytesIO(data), len(data), content_type=content_type)

    def get_bytes(self, key: str) -> bytes:
        from minio.error import S3Error

        try:
            resp = self.client.get_object(self.bucket, key)
        except S3Error as exc:
            if exc.code in ("NoSuchKey", "NoSuchObject"):
                raise KeyError(key) from exc
            raise
        try:
            return resp.read()
        finally:
            resp.close()
            resp.release_conn()

    def exists(self, key: str) -> bool:
        from minio.error import S3Error

        try:
            self.client.stat_object(self.bucket, key)
            return True
        except S3Error:
            return False

    def list_prefixes(self, prefix: str) -> list[str]:
        prefix = f"{prefix.rstrip('/')}/" if prefix else ""
        names = []
        for obj in self.client.list_objects(self.bucket, prefix=prefix):
            if obj.is_dir:
                names.append(obj.object_name[len(prefix):].rstrip("/"))
        return sorted(names)


def put_json(storage: Storage, key: str, obj) -> None:
    storage.put_bytes(key, json.dumps(obj, ensure_ascii=False, indent=2).encode(), "application/json")


def get_json(storage: Storage, key: str):
    return json.loads(storage.get_bytes(key))


_storage: Storage | None = None


def get_storage() -> Storage:
    global _storage
    if _storage is None:
        settings = get_settings()
        if settings.storage_backend == "minio":
            _storage = MinioStorage(settings)
        else:
            _storage = LocalStorage(settings.local_storage_dir)
    return _storage
