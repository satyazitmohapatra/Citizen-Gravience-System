import io
import tempfile
from pathlib import Path
import pytest
from storage.local_storage import LocalStorageProvider


def test_local_storage_provider_crud():
    with tempfile.TemporaryDirectory() as tmpdir:
        storage = LocalStorageProvider(base_directory=tmpdir)

        # 1. Save byte stream
        content = b"test file content"
        saved_name = storage.save_file(io.BytesIO(content), "sample.txt", subfolder="test_uploads")
        assert saved_name == "sample.txt"
        assert storage.file_exists("sample.txt", subfolder="test_uploads")

        # 2. Retrieve path
        file_path = storage.get_file_path("sample.txt", subfolder="test_uploads")
        assert Path(file_path).exists()
        with open(file_path, "rb") as f:
            assert f.read() == content

        # 3. Delete file
        assert storage.delete_file("sample.txt", subfolder="test_uploads") is True
        assert storage.file_exists("sample.txt", subfolder="test_uploads") is False
        assert storage.delete_file("sample.txt", subfolder="test_uploads") is False


def test_local_storage_path_traversal_prevention():
    with tempfile.TemporaryDirectory() as tmpdir:
        storage = LocalStorageProvider(base_directory=tmpdir)
        with pytest.raises(ValueError, match="Path traversal detected"):
            storage.save_file(b"data", "escaped.txt", subfolder="../../etc")
