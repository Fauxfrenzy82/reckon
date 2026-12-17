import shutil

import pytest

from reckon import device_acquisition as device
from reckon.device_acquisition import DeviceAcquisitionError, acquire_installed_package


def test_acquires_installed_splits_and_obb(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _: "/usr/bin/adb")
    pulled = []

    def fake_run(command, timeout=120):
        if command[-1] == "get-state":
            return "device"
        if command[-4:] == ["shell", "pm", "path", "com.example.game"]:
            return "package:/data/app/game/base.apk\\npackage:/data/app/game/split_config.arm64_v8a.apk"
