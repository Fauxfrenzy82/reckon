import struct
import zipfile

import pytest

from reckon.texture_inspector import (
    TextureFormatError,
    _pvr_rgba,
    export_texture_archive,
    inspect_pvr,
    write_png,
)


def _pvr_rgba_2x2() -> bytes:
    pixel_format = int.from_bytes(b"rgba\x08\x08\x08\x08", "little")
    header = struct.pack(
        "<IIQ9I",
        0x03525650, 0, pixel_format,
        0, 0, 2, 2, 1, 1, 1, 1, 0,
    )
    pixels = bytes([
        255, 0, 0, 255, 0, 255, 0, 255,
        0, 0, 255, 255, 255, 255, 255, 255,
    ])
    return header + pixels


def test_inspect_pvr_v3_rgba_header_and_payload():
    data = _pvr_rgba_2x2()

    info = inspect_pvr(data, "textures/test.tga")

    assert info["container"] == "PVR v3"
    assert info["pixel_format"] == "RGBA8888"
    assert (info["width"], info["height"]) == (2, 2)
    assert info["payload_bytes"] == 16


def test_pvr_rgba_decode_preserves_channel_order():
    info, rgba = _pvr_rgba(_pvr_rgba_2x2(), "textures/test.tga")

    assert info["pixel_format"] == "RGBA8888"
    assert rgba[:4] == bytes([255, 0, 0, 255])
    assert rgba[4:8] == bytes([0, 255, 0, 255])


def test_inspect_pvr_rejects_truncated_payload():
    data = _pvr_rgba_2x2()[:-1]

    with pytest.raises(TextureFormatError, match="payload length"):
        inspect_pvr(data, "textures/truncated.tga")


def test_write_png_creates_valid_png_signature(tmp_path):
    path = tmp_path / "pixel.png"
    write_png(path, 1, 1, bytes([255, 0, 0, 255]))

    assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_export_texture_archive_converts_raw_rgba_pvr(tmp_path):
    archive_path = tmp_path / "data01.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("textures/test_texture.tga", _pvr_rgba_2x2())

    output = tmp_path / "export"
    report = export_texture_archive(archive_path, output)

    assert report["texture_member_count"] == 1
    assert report["unsupported_count"] == 0
    assert (output / "textures" / "test_texture.png").exists()


def test_etc1_decoder_is_available_when_texture_extra_installed():
    decoder = pytest.importorskip("texture2ddecoder")
    decoded = decoder.decode_etc1(bytes(8), 4, 4)

    assert len(decoded) == 4 * 4 * 4
