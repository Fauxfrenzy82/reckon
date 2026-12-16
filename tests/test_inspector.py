from pathlib import Path
from zipfile import ZipFile

import pytest

from reckon.inspector import InspectionError, inspect_apk
from reckon.models import Provenance


def make_apk(path: Path, entries: dict[str, bytes]) -> Path:
    with ZipFile(path, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return path


def test_inspects_minimal_apk(tmp_path: Path) -> None:
    apk = make_apk(tmp_path / "sample.apk", {
        "AndroidManifest.xml": b"binary-xml-placeholder",
        "classes.dex": b"dex\n035\0",
        "lib/arm64-v8a/libsample.so": b"\x7fELF",
        "res/layout/main.xml": b"<layout/>",
    })
    report = inspect_apk(apk, Provenance(source_name="test-fixture"), 1024 * 1024)
    assert report.zip_valid
    assert report.has_android_manifest
    assert report.dex_files == ["classes.dex"]
    assert report.native_libraries == ["lib/arm64-v8a/libsample.so"]
    assert report.resource_file_count == 1
    assert len(report.artifact.sha256) == 64


def test_rejects_non_apk_zip(tmp_path: Path) -> None:
    apk = make_apk(tmp_path / "not-apk.apk", {"readme.txt": b"no manifest"})
    with pytest.raises(InspectionError, match="AndroidManifest"):
        inspect_apk(apk, Provenance(source_name="test"), 1024 * 1024)


def test_rejects_non_zip(tmp_path: Path) -> None:
    apk = tmp_path / "broken.apk"
    apk.write_bytes(b"not a zip")
    with pytest.raises(InspectionError, match="valid ZIP"):
        inspect_apk(apk, Provenance(source_name="test"), 1024 * 1024)


def test_rejects_wrong_extension(tmp_path: Path) -> None:
    file = tmp_path / "sample.aab"
    make_apk(file, {"AndroidManifest.xml": b"manifest"})
    with pytest.raises(InspectionError, match="accepts .apk"):
        inspect_apk(file, Provenance(source_name="test"), 1024 * 1024)
