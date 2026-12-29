"""
Storage Abstraction Layer with Multi-Backend Support

Supports local filesystem, AWS S3, and hybrid (local cache + S3 remote).
Provides unified interface for seamless backend switching.
"""

import io
import os
import shutil
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any, BinaryIO
from dataclasses import dataclass
from functools import wraps
import hashlib

from loguru import logger


@dataclass
class StorageObject:
    """Represents a stored object with metadata."""
    key: str
    size_bytes: int
    modified_at: datetime
    content_hash: str
    metadata: Dict[str, Any] = None


class StorageBackendError(Exception):
    """Base storage backend error."""
    pass


class StorageBackend(ABC):
    """Abstract storage backend interface."""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Check if object exists."""
        pass

    @abstractmethod
    def get(self, key: str) -> Optional[bytes]:
        """Get object content."""
        pass

    @abstractmethod
    def put(self, key: str, content: bytes, metadata: Dict[str, Any] = None) -> StorageObject:
        """Store object content."""
        pass

    @abstractmethod
    def delete(self, key: str) -> bool:
        """Delete object."""
        pass

    @abstractmethod
    def list_keys(self, prefix: str = "") -> List[str]:
        """List keys with optional prefix."""
        pass

    @abstractmethod
    def get_metadata(self, key: str) -> Optional[StorageObject]:
        """Get object metadata without fetching content."""
        pass

    @abstractmethod
    def health_check(self) -> tuple[bool, str]:
        """Check backend health."""
        pass


class LocalStorageBackend(StorageBackend):
    """Local filesystem storage backend."""

    def __init__(self, base_path: str):
        """Initialize with base directory."""
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
        logger.info(f"LocalStorage initialized at {self.base_path}")

    def _get_full_path(self, key: str) -> Path:
        """Get full filesystem path for key."""
        # Prevent directory traversal attacks
        safe_key = Path(key).name if "/" not in key else key.replace("..", "").lstrip("/")
        return (self.base_path / safe_key).resolve()

    def exists(self, key: str) -> bool:
        """Check if file exists."""
        try:
            return self._get_full_path(key).exists()
        except Exception as e:
            logger.error(f"Error checking existence of {key}: {e}")
            return False

    def get(self, key: str) -> Optional[bytes]:
        """Read file content."""
        try:
            full_path = self._get_full_path(key)
            if not full_path.exists():
                return None
            return full_path.read_bytes()
        except Exception as e:
            logger.error(f"Error reading {key}: {e}")
            raise StorageBackendError(f"Failed to read {key}: {e}")

    def put(self, key: str, content: bytes, metadata: Dict[str, Any] = None) -> StorageObject:
        """Write file content."""
        try:
            full_path = self._get_full_path(key)
            full_path.parent.mkdir(parents=True, exist_ok=True)
            full_path.write_bytes(content)

            content_hash = hashlib.sha256(content).hexdigest()
            stat = full_path.stat()

            return StorageObject(
                key=key,
                size_bytes=len(content),
                modified_at=datetime.fromtimestamp(stat.st_mtime),
                content_hash=content_hash,
                metadata=metadata or {},
            )
        except Exception as e:
            logger.error(f"Error writing {key}: {e}")
            raise StorageBackendError(f"Failed to write {key}: {e}")

    def delete(self, key: str) -> bool:
        """Delete file."""
        try:
            full_path = self._get_full_path(key)
            if full_path.exists():
                full_path.unlink()
                return True
            return False
        except Exception as e:
            logger.error(f"Error deleting {key}: {e}")
            return False

    def list_keys(self, prefix: str = "") -> List[str]:
        """List files with prefix."""
        try:
            if prefix:
                prefix_path = self.base_path / prefix
                if not prefix_path.exists():
                    return []
                return [str(p.relative_to(self.base_path)) for p in prefix_path.rglob("*") if p.is_file()]
            return [str(p.relative_to(self.base_path)) for p in self.base_path.rglob("*") if p.is_file()]
        except Exception as e:
            logger.error(f"Error listing keys with prefix {prefix}: {e}")
            return []

    def get_metadata(self, key: str) -> Optional[StorageObject]:
        """Get file metadata."""
        try:
            full_path = self._get_full_path(key)
            if not full_path.exists():
                return None

            stat = full_path.stat()
            content = full_path.read_bytes()
            content_hash = hashlib.sha256(content).hexdigest()

            return StorageObject(
                key=key,
                size_bytes=stat.st_size,
                modified_at=datetime.fromtimestamp(stat.st_mtime),
                content_hash=content_hash,
            )
        except Exception as e:
            logger.error(f"Error getting metadata for {key}: {e}")
            return None

    def health_check(self) -> tuple[bool, str]:
        """Check if local storage is accessible."""
        try:
            test_key = ".health_check"
            self.put(test_key, b"ok")
            self.delete(test_key)
            return True, "Local storage healthy"
        except Exception as e:
            return False, f"Local storage error: {e}"


class S3StorageBackend(StorageBackend):
    """AWS S3 storage backend."""

    def __init__(self, bucket: str, prefix: str = "", region: str = "us-east-1"):
        """Initialize S3 backend."""
        try:
            import boto3
            self.s3_client = boto3.client("s3", region_name=region)
            self.bucket = bucket
            self.prefix = prefix.rstrip("/") + "/" if prefix else ""
        except ImportError:
            raise StorageBackendError("boto3 required for S3 backend. Install with: pip install boto3")
        except Exception as e:
            raise StorageBackendError(f"Failed to initialize S3 client: {e}")

        logger.info(f"S3Storage initialized: s3://{bucket}/{prefix}")

    def _get_s3_key(self, key: str) -> str:
        """Get full S3 key with prefix."""
        return f"{self.prefix}{key}".lstrip("/")

    def exists(self, key: str) -> bool:
        """Check if S3 object exists."""
        try:
            self.s3_client.head_object(Bucket=self.bucket, Key=self._get_s3_key(key))
            return True
        except self.s3_client.exceptions.NoSuchKey:
            return False
        except Exception as e:
            logger.error(f"Error checking S3 object {key}: {e}")
            return False

    def get(self, key: str) -> Optional[bytes]:
        """Read S3 object content."""
        try:
            response = self.s3_client.get_object(Bucket=self.bucket, Key=self._get_s3_key(key))
            return response["Body"].read()
        except self.s3_client.exceptions.NoSuchKey:
            return None
        except Exception as e:
            logger.error(f"Error reading S3 object {key}: {e}")
            raise StorageBackendError(f"Failed to read S3 object {key}: {e}")

    def put(self, key: str, content: bytes, metadata: Dict[str, Any] = None) -> StorageObject:
        """Write S3 object."""
        try:
            s3_key = self._get_s3_key(key)
            content_hash = hashlib.sha256(content).hexdigest()

            self.s3_client.put_object(
                Bucket=self.bucket,
                Key=s3_key,
                Body=content,
                Metadata={"content-hash": content_hash, **(metadata or {})},
            )

            return StorageObject(
                key=key,
                size_bytes=len(content),
                modified_at=datetime.utcnow(),
                content_hash=content_hash,
                metadata=metadata or {},
            )
        except Exception as e:
            logger.error(f"Error writing S3 object {key}: {e}")
            raise StorageBackendError(f"Failed to write S3 object {key}: {e}")

    def delete(self, key: str) -> bool:
        """Delete S3 object."""
        try:
            self.s3_client.delete_object(Bucket=self.bucket, Key=self._get_s3_key(key))
            return True
        except Exception as e:
            logger.error(f"Error deleting S3 object {key}: {e}")
            return False

    def list_keys(self, prefix: str = "") -> List[str]:
        """List S3 objects with prefix."""
        try:
            full_prefix = f"{self.prefix}{prefix}".lstrip("/")
            response = self.s3_client.list_objects_v2(Bucket=self.bucket, Prefix=full_prefix)

            keys = []
            for obj in response.get("Contents", []):
                key = obj["Key"]
                if key.startswith(self.prefix):
                    keys.append(key[len(self.prefix):])
            return keys
        except Exception as e:
            logger.error(f"Error listing S3 objects with prefix {prefix}: {e}")
            return []

    def get_metadata(self, key: str) -> Optional[StorageObject]:
        """Get S3 object metadata."""
        try:
            response = self.s3_client.head_object(Bucket=self.bucket, Key=self._get_s3_key(key))
            return StorageObject(
                key=key,
                size_bytes=response["ContentLength"],
                modified_at=response["LastModified"],
                content_hash=response.get("Metadata", {}).get("content-hash", ""),
            )
        except self.s3_client.exceptions.NoSuchKey:
            return None
        except Exception as e:
            logger.error(f"Error getting metadata for S3 object {key}: {e}")
            return None

    def health_check(self) -> tuple[bool, str]:
        """Check S3 connectivity."""
        try:
            self.s3_client.head_bucket(Bucket=self.bucket)
            return True, f"S3 healthy: {self.bucket}"
        except Exception as e:
            return False, f"S3 error: {e}"


class HybridStorageBackend(StorageBackend):
    """Hybrid backend: local cache + S3 remote."""

    def __init__(self, local_backend: LocalStorageBackend, s3_backend: S3StorageBackend, 
                 cache_size_gb: float = 5.0):
        """Initialize hybrid backend."""
        self.local = local_backend
        self.s3 = s3_backend
        self.cache_size_bytes = int(cache_size_gb * 1024 * 1024 * 1024)
        logger.info(f"Hybrid Storage initialized: cache_size={cache_size_gb}GB")

    def _ensure_cache_space(self, needed_bytes: int):
        """Clean cache if needed to make space."""
        cache_path = self.local.base_path
        current_size = sum(f.stat().st_size for f in cache_path.rglob("*") if f.is_file())

        if current_size + needed_bytes > self.cache_size_bytes:
            files = sorted(cache_path.rglob("*"), key=lambda p: p.stat().st_mtime)
            freed = 0
            for f in files:
                if f.is_file():
                    size = f.stat().st_size
                    f.unlink()
                    freed += size
                    if freed > needed_bytes:
                        break

    def exists(self, key: str) -> bool:
        """Check if exists locally or remotely."""
        return self.local.exists(key) or self.s3.exists(key)

    def get(self, key: str) -> Optional[bytes]:
        """Get from cache first, then remote."""
        # Check local cache first
        if self.local.exists(key):
            return self.local.get(key)

        # Fetch from S3 and cache
        content = self.s3.get(key)
        if content:
            self._ensure_cache_space(len(content))
            try:
                self.local.put(key, content)
            except Exception as e:
                logger.warning(f"Failed to cache {key}: {e}")

        return content

    def put(self, key: str, content: bytes, metadata: Dict[str, Any] = None) -> StorageObject:
        """Store locally and remotely."""
        # Write to local cache
        self._ensure_cache_space(len(content))
        local_obj = self.local.put(key, content, metadata)

        # Write to S3
        s3_obj = self.s3.put(key, content, metadata)

        return s3_obj  # Return S3 object as source of truth

    def delete(self, key: str) -> bool:
        """Delete from both local and remote."""
        local_deleted = self.local.delete(key)
        s3_deleted = self.s3.delete(key)
        return local_deleted or s3_deleted

    def list_keys(self, prefix: str = "") -> List[str]:
        """List from S3 (source of truth)."""
        return self.s3.list_keys(prefix)

    def get_metadata(self, key: str) -> Optional[StorageObject]:
        """Get metadata from S3 (source of truth)."""
        metadata = self.s3.get_metadata(key)
        if metadata and not self.local.exists(key):
            logger.debug(f"Key {key} in S3 but not cached locally")
        return metadata

    def health_check(self) -> tuple[bool, str]:
        """Check both backends."""
        local_ok, local_msg = self.local.health_check()
        s3_ok, s3_msg = self.s3.health_check()

        if local_ok and s3_ok:
            return True, f"Hybrid storage healthy: local={local_msg}, s3={s3_msg}"
        elif local_ok:
            return True, f"Hybrid storage degraded: local OK, s3 failed ({s3_msg})"
        else:
            return False, f"Hybrid storage error: {local_msg}, {s3_msg}"


def get_storage_backend(config: Any) -> StorageBackend:
    """Factory function to create appropriate storage backend."""
    storage_cfg = config.storage

    if storage_cfg.backend.value == "local":
        return LocalStorageBackend(storage_cfg.local_path)

    elif storage_cfg.backend.value == "s3":
        return S3StorageBackend(
            bucket=storage_cfg.s3_bucket,
            prefix=storage_cfg.s3_prefix,
            region=storage_cfg.s3_region or "us-east-1",
        )

    elif storage_cfg.backend.value == "hybrid":
        local = LocalStorageBackend(storage_cfg.local_path)
        s3 = S3StorageBackend(
            bucket=storage_cfg.s3_bucket,
            prefix=storage_cfg.s3_prefix,
            region=storage_cfg.s3_region or "us-east-1",
        )
        return HybridStorageBackend(local, s3, storage_cfg.max_cache_size_gb)

    else:
        raise StorageBackendError(f"Unknown storage backend: {storage_cfg.backend}")
