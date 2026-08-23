"""Base interface for file storage providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import BinaryIO


class StorageProvider(ABC):
    """Abstract interface for file storage providers (Local, Azure Blob, etc.)."""

    @abstractmethod
    def save_file(self, file_obj: BinaryIO | bytes, filename: str, subfolder: str = "") -> str:
        """Save a file and return the stored identifier or relative filename."""
        pass

    @abstractmethod
    def get_file_path(self, filename: str, subfolder: str = "") -> str:
        """Return the absolute path or URL for accessing the file."""
        pass

    @abstractmethod
    def delete_file(self, filename: str, subfolder: str = "") -> bool:
        """Delete a file by name. Return True if deleted, False if not found."""
        pass

    @abstractmethod
    def file_exists(self, filename: str, subfolder: str = "") -> bool:
        """Check if a file exists in the storage provider."""
        pass
