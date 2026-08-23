"""Storage provider package for Citizen Grievance System."""

from .base import StorageProvider
from .local_storage import LocalStorageProvider

__all__ = ["StorageProvider", "LocalStorageProvider"]
