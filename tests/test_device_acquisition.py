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
            return (\n                "package:/data/app/game/base.apk\\n"\n                "package:/data/app/game/split_config.arm64_v8a.apk"\n            )
        if command[-4:] == ["shell", "dumpsys", "package", "com.example.game"]:
            return "versionCode=42 minSdk=23\n versionName=1.2.3"
        if command[-4:] == ["shell", "ls", "-1", "/sdcard/Android/obb/com.example.game"]:
            return "main.42.com.example.game.obb"
        if command[1] == "pull":
            destination = command[-1]
            from pathlib import Path
            target = Path(destination)
            if target.suffix == ".apk":
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"apk-content")
            else:
                target.mkdir(parents=True, exist_ok=True)
                (target / "main.42.com.example.game.obb").write_bytes(b"obb-content")
            pulled.append(command[2])
            return "1 file pulled"
        raise AssertionError(command)

    monkeypatch.setattr(device, "_run", fake_run)
    report = acquire_installed_package("com.example.game", tmp_path)
    assert report["version_name"] == "1.2.3"
    assert report["version_code"] == 42
    assert len(report["apk_splits"]) == 2
    assert len(report["obb_files"]) == 1
    assert report["private_app_data_collected"] is False
    assert len(pulled) == 3


def test_rejects_invalid_package_id(tmp_path):
    with pytest.raises(ValueError):
        acquire_installed_package("../bad", tmp_path)


def test_rejects_not_installed_package(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _: "/usr/bin/adb")
    monkeypatch.setattr(device, "_run", lambda command, timeout=120: (
        "device" if command[-1] == "get-state" else ""
    ))
    with pytest.raises(DeviceAcquisitionError, match="not installed"):
        acquire_installed_package("com.example.missing", tmp_path)
