import json
import zipfile

import pytest

from reckon.bundle_inspector import BundleInspectionError, inspect_bundle


def test_xapk_inventory_finds_nested_apks_and_game_data(tmp_path):
    path = tmp_path / "game.xapk"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", json.dumps({"xapk_version": 1}))
        archive.writestr("base.apk", "fake-apk-bytes")
        archive.writestr("Android/obb/game/main.obb", "obb-data")
        archive.writestr("config.arm64_v8a.apk", "fake-split")
    report = inspect_bundle(str(path))
    assert report["container_type"] == "xapk"
    assert report["apk_members"] == ["base.apk", "config.arm64_v8a.apk"]
    assert "Android/obb/game/main.obb" in report["large_game_data_candidates"]
    assert report["extraction_performed"] is False
    assert report["metadata"]["manifest.json"]["xapk_version"] == 1


def test_apks_bundle_inventory_finds_dex_and_native(tmp_path):
    path = tmp_path / "splits.apks"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("splits/base-master.apk", "fake")
        archive.writestr("splits/config.arm64.apk", "fake")
        archive.writestr("lib/arm64-v8a/libgame.so", "fake")
        archive.writestr("classes.dex", "fake")
    report = inspect_bundle(str(path))
    assert len(report["apk_members"]) == 2
    assert report["dex_members"] == ["classes.dex"]
    assert report["native_libraries"] == ["lib/arm64-v8a/libgame.so"]


def test_rejects_path_traversal_member(tmp_path):
    path = tmp_path / "bad.apkm"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("../escape.apk", "fake")
    report = inspect_bundle(str(path))
    assert report["suspicious_entries"] == ["../escape.apk"]


def test_rejects_non_zip_and_unknown_extension(tmp_path):
    bad = tmp_path / "broken.xapk"
    bad.write_bytes(b"not a zip")
    with pytest.raises(BundleInspectionError):
        inspect_bundle(str(bad))
    other = tmp_path / "game.exe"
    other.write_bytes(b"x")
    with pytest.raises(BundleInspectionError):
        inspect_bundle(str(other))
