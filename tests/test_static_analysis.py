import json
import zipfile

import pytest

from reckon.static_analysis import StaticAnalysisError, analyze_apk, write_report


def test_inventory_reports_dex_native_arch_and_engine(tmp_path):
    apk = tmp_path / "sample.apk"
    elf = bytearray(20)
    elf[:4] = b"\x7fELF"
    elf[4] = 2
    elf[5] = 1
    elf[18:20] = (183).to_bytes(2, "little")
    with zipfile.ZipFile(apk, "w") as archive:
        archive.writestr("classes.dex", b"dex\n039" + b"\0" * 40)
        archive.writestr("lib/arm64-v8a/libgame.so", bytes(elf))
        archive.writestr("assets/bin/Data/data.unity3d", b"unity")
        archive.writestr("assets/sharedassets0.assets", b"asset")

    report = analyze_apk(apk)
    assert report["zip_valid"] is True
    assert report["dex_versions"]["classes.dex"] == "039"
    assert report["native_architectures"] == ["arm64-v8a"]
    assert "unity_candidate" in report["engine_hints"]
    assert report["extraction_performed"] is False
    assert report["execution_performed"] is False


def test_rejects_non_apk_and_invalid_zip(tmp_path):
    other = tmp_path / "not.apk"
    other.write_text("not apk")
    with pytest.raises(StaticAnalysisError):
        analyze_apk(other)

    invalid = tmp_path / "bad.apk"
    invalid.write_text("not a zip")
    with pytest.raises(StaticAnalysisError):
        analyze_apk(invalid)


def test_write_report(tmp_path):
    apk = tmp_path / "empty-structure.apk"
    with zipfile.ZipFile(apk, "w") as archive:
        archive.writestr("AndroidManifest.xml", b"manifest")
    report = write_report(apk, tmp_path / "reports")
    saved = tmp_path / "reports" / f"{report['sha256']}.static-analysis.json"
    assert saved.exists()
    assert json.loads(saved.read_text())["sha256"] == report["sha256"]


def test_inspects_nested_game_data_zip_without_extracting(tmp_path):
    import io

    nested_bytes = io.BytesIO()
    with zipfile.ZipFile(nested_bytes, "w") as nested:
        nested.writestr("cars/car_001.mesh", b"mesh-data")
        nested.writestr("textures/vehicle_001.ktx", b"texture-data")
        nested.writestr("audio/engine.ogg", b"audio-data")

    apk = tmp_path / "nested.apk"
    with zipfile.ZipFile(apk, "w") as archive:
        archive.writestr("assets/data01.zip", nested_bytes.getvalue())

    report = analyze_apk(apk)
    nested = report["nested_archives"][0]
    assert nested["valid_zip"] is True
    assert nested["entry_count"] == 3
    assert nested["extension_counts"] == {
        ".ktx": 1,
        ".mesh": 1,
        ".ogg": 1,
    }
    assert report["extraction_performed"] is False
