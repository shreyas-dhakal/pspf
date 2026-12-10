"""Local, namespaced storage under STORAGE_ROOT."""
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from app.core.config import get_settings


def storage_path(namespace: str, org_id: UUID, key: str) -> Path:
    root = Path(get_settings().storage_root).resolve()
    directory = (root / namespace / str(org_id)).resolve()
    path = (directory / key).resolve()
    if not directory.is_relative_to(root) or not path.is_relative_to(directory) or path == directory:
        raise ValueError("Invalid storage key")
    return path


def put_bytes(namespace: str, org_id: UUID, key: str, data: bytes) -> str:
    path = storage_path(namespace, org_id, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temp_path = Path(temporary.name)
        try:
            temporary.write(data)
            temporary.close()
            os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)
    return key

