"""Local filesystem storage provider implementation."""

from __future__ import annotations

import os
from pathlib import Path
from typing import BinaryIO
from werkzeug.utils import secure_filename

from .base import StorageProvider


class LocalStorageProvider(StorageProvider):
    """Stores files on the local filesystem within a designated base directory."""

    def __init__(self, base_directory: str | Path):
        self.base_directory = Path(base_directory).resolve()
        self.base_directory.mkdir(parents=True, exist_ok=True)

    def _resolve_target_dir(self, subfolder: str = "") -> Path:
        target_dir = (self.base_directory / subfolder).resolve()
        # Security: prevent path traversal outside base_directory
        if not str(target_dir).startswith(str(self.base_directory)):
            raise ValueError(f"Path traversal detected: {subfolder}")
        target_dir.mkdir(parents=True, exist_ok=True)
        return target_dir

    def save_file(self, file_obj: BinaryIO | bytes | any, filename: str, subfolder: str = "") -> str:
        safe_name = secure_filename(filename)
        if not safe_name:
            raise ValueError("Invalid or empty filename provided.")

        target_dir = self._resolve_target_dir(subfolder)
        file_path = target_dir / safe_name

        if hasattr(file_obj, "save"):
            # Flask FileStorage object
            file_obj.save(str(file_path))
        elif hasattr(file_obj, "read"):
            with open(file_path, "wb") as f:
                f.write(file_obj.read())
        elif isinstance(file_obj, (bytes, bytearray)):
            with open(file_path, "wb") as f:
                f.write(file_obj)
        else:
            raise TypeError("Unsupported file object type for saving.")

        return safe_name

    def get_file_path(self, filename: str, subfolder: str = "") -> str:
        safe_name = secure_filename(filename)
        target_dir = self._resolve_target_dir(subfolder)
        return str(target_dir / safe_name)

    def delete_file(self, filename: str, subfolder: str = "") -> bool:
        try:
            path = Path(self.get_file_path(filename, subfolder))
            if path.exists() and path.is_file():
                path.unlink()
                return True
        except (ValueError, OSError):
            pass
        return False

    def file_exists(self, filename: str, subfolder: str = "") -> bool:
        try:
            path = Path(self.get_file_path(filename, subfolder))
            return path.exists() and path.is_file()
        except (ValueError, OSError):
            return False
