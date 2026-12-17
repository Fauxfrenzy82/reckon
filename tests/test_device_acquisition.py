import shutil

import pytest

from reckon.device_acquisition import (
    DeviceAcquisitionError,
    acquire_installed_package,
)


def test_rejects_invalid_package_id(tmp_path):
    with pytest.raises(ValueError, match="package ID"):
        acquire_installed_package("../not-a-package", tmp_path)


def test_reports_missing_adb(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _: None)
    with pytest.raises(DeviceAcquisitionError, match="ADB executable not found"):
        acquire_installed_package("com.example.game", tmp_path)
