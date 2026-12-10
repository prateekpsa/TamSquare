"""Object storage for raw snapshots and export files.

Local development stores files under STORAGE_LOCAL_ROOT; production will use Azure Blob
(added with the deployment work in Phase 5). Keys are content-addressed paths chosen by the
caller and are never built from user input.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

from django.conf import settings
from django.core import signing

_KEY_PATTERN = re.compile(r"^[a-z0-9_]+(/[a-zA-Z0-9_.\-]+)+$")
SIGNED_URL_MAX_AGE_SECONDS = 300  # 5 minutes (api_contracts.md §5.1, §7)
_SIGNER_SALT = "tamsquare.storage.download"


class Storage(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...


def validate_key(key: str) -> str:
    if not _KEY_PATTERN.match(key) or ".." in key:
        raise ValueError("invalid storage key")
    return key


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / validate_key(key)).resolve()
        if self.root not in path.parents:
            raise ValueError("storage key escapes the storage root")
        return path

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


def get_storage() -> Storage:
    backend = settings.STORAGE_BACKEND
    if backend == "local":
        return LocalStorage(Path(settings.STORAGE_LOCAL_ROOT))
    raise NotImplementedError(f"storage backend {backend!r} is added in Phase 5")


def sign_download(key: str) -> str:
    """Token for a short-lived download link; verified by `unsign_download`."""
    return signing.TimestampSigner(salt=_SIGNER_SALT).sign(validate_key(key))


def unsign_download(token: str) -> str:
    """Return the storage key, or raise signing.BadSignature / SignatureExpired."""
    return signing.TimestampSigner(salt=_SIGNER_SALT).unsign(
        token, max_age=SIGNED_URL_MAX_AGE_SECONDS
    )
