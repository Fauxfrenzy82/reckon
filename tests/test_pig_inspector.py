from __future__ import annotations

import struct
import zipfile

import pytest

from reckon.pig_inspector import (
    PigFormatError, decode_mesh_buffer, export_pig_archive, inspect_pig,
    inspect_pig_archive,
)


def _string16(value: str) -> bytes:
    encoded = value.encode("utf-8")
    return struct.pack("<h", len(encoded)) + encoded


def _sample_pig() -> bytes:
    data = bytearray()
    data += struct.pack("<ih", 100, 1)
    data += struct.pack("<i", 100)
    data += _string16("root")
    data += struct.pack("<Bh", 0, -1)
    data += struct.pack("<3f4f3ffh", 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 0, 0)
    data += struct.pack("<Bh", 0, 1)
    data += struct.pack("<ii", 100, 0)
    data += struct.pack("<h", 1)
    data += struct.pack("<Bi", 0, 100)
    data += struct.pack("<h6fh", 0, 0, 0, 0, 0, 0, 0, 1)
    data += struct.pack("<iii", 100, 0, 3)
    data += struct.pack("<3f", 0, 0, 0)
    data += struct.pack("<Hi", 3, 3)
    data += _string16("body")
    data += struct.pack("<h", 1)
    data += _string16("body_diffuse")
    data += struct.pack("<Bi", 0, 0)
    data += struct.pack("<ii", 4, 12)
    data += b"lz4!"
    data += b"\x00\x00\x00\x00"
    return bytes(data)


def test_inspect_pig_reads_hierarchy_and_mesh_metadata():
    report = inspect_pig(_sample_pig(), "car_test.pig")

    assert report["header_marker"] == 100
    assert report["node_count"] == 1
    assert report["object_count"] == 1
    assert report["mesh_count"] == 1
    assert report["vertex_count"] == 3
    assert report["index_count"] == 3
    assert report["compressed_mesh_count"] == 1
    mesh = report["objects"][0]["lods"][0]["meshes"][0]
    assert mesh["material"] == "body"
    assert mesh["textures"] == ["body_diffuse"]
    assert mesh["vertex_attributes"] == ["position", "normal"]
    assert mesh["geometry"]["uncompressed_bytes"] == 12
    assert report["trailing_bytes"] == 4
    assert report["trailing_hex"] == "00000000"


def test_inspect_pig_archive_counts_all_models(tmp_path):
    archive_path = tmp_path / "data01.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("models/car_test.pig", _sample_pig())
        archive.writestr("misc/not-a-model.txt", b"ignore")

    report = inspect_pig_archive(archive_path)

    assert report["pig_file_count"] == 1
    assert report["parse_success_count"] == 1
    assert report["parse_failure_count"] == 0
    assert report["total_meshes"] == 1
    assert report["material_names"] == ["body"]


def test_inspect_pig_rejects_bad_marker():
    with pytest.raises(PigFormatError, match="expected marker"):
        inspect_pig(struct.pack("<ih", 99, 0) + b"\x00\x00\x00")



def test_decode_mesh_buffer_float_positions_and_indices():
    positions = struct.pack(
        "<9f", 1.0, 2.0, 3.0, -1.0, 0.0, 2.0, 0.5, 0.5, 0.5
    )
    geometry = struct.pack("<h", 0) + positions + struct.pack("<3H", 0, 1, 2)

    decoded = decode_mesh_buffer(geometry, 3, 3, 1)

    assert decoded["POSITION"] == [
        [1.0, 2.0, 3.0], [-1.0, 0.0, 2.0], [0.5, 0.5, 0.5]
    ]
    assert decoded["INDICES"] == [0, 1, 2]
    assert decoded["encoding"]["POSITION"] == "float32"
    assert decoded["POSITION_MIN"] == [-1.0, 0.0, 0.5]


def test_decode_mesh_buffer_packed_positions():
    packed = struct.pack("<12h", 32767, 0, -32767, 0, 0, 32767, 0, 0, -32767, 0, 0, 0)
    geometry = struct.pack("<h", 0) + packed + struct.pack("<h", 6) + struct.pack("<3H", 0, 1, 2)

    decoded = decode_mesh_buffer(geometry, 3, 3, 1)

    assert decoded["encoding"]["POSITION"] == "int16_normalized"
    assert decoded["POSITION"][0] == [1.0, 0.0, -1.0]
    assert decoded["INDICES"] == [0, 1, 2]


def test_decode_mesh_buffer_rejects_out_of_range_indices():
    geometry = struct.pack("<h", 0) + struct.pack("<9f", *([0.0] * 9)) + struct.pack("<3H", 0, 1, 3)

    with pytest.raises(PigFormatError, match="exceeds vertex count"):
        decode_mesh_buffer(geometry, 3, 3, 1)



def _sample_pig_raw() -> bytes:
    data = bytearray()
    data += struct.pack("<ih", 100, 1)
    data += struct.pack("<i", 100)
    data += _string16("root")
    data += struct.pack("<Bh", 0, -1)
    data += struct.pack("<3f4f3ffh", 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 0, 0)
    data += struct.pack("<Bh", 0, 1)
    data += struct.pack("<ii", 100, 0)
    data += struct.pack("<h", 1)
    data += struct.pack("<Bi", 1, 100)
    data += struct.pack("<h6fh", 0, -1, -1, -1, 1, 1, 1, 1)
    data += struct.pack("<iii", 100, 0, 1)
    data += struct.pack("<3f", 0, 0, 0)
    data += struct.pack("<Hi", 3, 3)
    data += _string16("body")
    data += struct.pack("<h", 0)
    geometry = (
        struct.pack("<h", 0)
        + struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
        + struct.pack("<3H", 0, 1, 2)
    )
    data += struct.pack("<Bi", 0, len(geometry))
    data += geometry
    data += b"\x00\x00\x00\x00"
    return bytes(data)


def test_export_pig_archive_writes_valid_multilod_gltf(tmp_path):
    archive_path = tmp_path / "data01.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("models/car_test.pig", _sample_pig_raw())

    output = tmp_path / "export"
    report = export_pig_archive(archive_path, output)
    gltf_path = output / "models" / "car_test.gltf"
    gltf = __import__("json").loads(gltf_path.read_text())

    assert report["exported_model_count"] == 1
    assert report["exported_mesh_count"] == 1
    assert gltf["asset"]["version"] == "2.0"
    assert gltf["scenes"][0]["name"] == "LOD 1"
    assert gltf["nodes"][0]["children"] == [1]
    assert gltf["nodes"][1]["mesh"] == 0
    assert (output / "models" / "car_test.bin").stat().st_size > 0
