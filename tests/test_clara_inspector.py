from __future__ import annotations

import struct
import zipfile

from reckon.clara_inspector import inspect_clara_archive


def _string16(value: str) -> bytes:
    encoded = value.encode("utf-8")
    return struct.pack("<H", len(encoded)) + encoded


def _empty_clara_library(name: str) -> bytes:
    return (
        struct.pack("<HH", 0x1AAA, 12)
        + _string16(name)
        + b"f"
        + _string16("root")
        + struct.pack("<6H", 0, 0, 0, 0, 0, 0)
    )


def _empty_blibclara() -> bytes:
    schema = struct.pack("<IHH", 0, 0, 0)
    return schema + struct.pack("<H", 1) + _empty_clara_library("schema")


def test_inspect_clara_archive_roundtrips_blib_and_bclara(tmp_path):
    archive_path = tmp_path / "data01.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("levels/libraries.blibclara", _empty_blibclara())
        archive.writestr("levels/test.bclara", _empty_clara_library("test"))

    report = inspect_clara_archive(archive_path)

    assert report["parse_failures"] == 0
    assert report["all_byte_identical_roundtrips"] is True
    assert report["blibclara"]["library_names"] == ["schema"]
    assert report["bclara_files"][0]["library_name"] == "test"
    assert report["bclara_files"][0]["entity_count"] == 0
