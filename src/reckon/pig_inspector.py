"""Read-only metadata parser for Gameloft PIG model containers.

The parser follows independently observed record layouts and does not decode
compressed geometry buffers yet. It never executes or extracts model payloads.
"""

from __future__ import annotations

import io
import re
import struct
from pathlib import Path
import zipfile
from typing import Any


PIG_MARKER = 100
MAX_RECORDS = 100_000
MAX_BUFFER_BYTES = 512 * 1024 * 1024

_FVF_FLAGS = {
    1: "position",
    2: "normal",
    4: "tangent",
    8: "attribute_8",
    16: "attribute_16",
    32: "attribute_32",
    64: "color",
    128: "texture0",
    256: "texture1",
    512: "attribute_512",
    1024: "attribute_1024",
}


class PigFormatError(ValueError):
    """Raised when a PIG file is truncated or structurally inconsistent."""


class _Reader:
    def __init__(self, data: bytes, source_name: str) -> None:
        self.stream = io.BytesIO(data)
        self.size = len(data)
        self.source_name = source_name

    @property
    def offset(self) -> int:
        return self.stream.tell()

    def read(self, count: int) -> bytes:
        if count < 0 or self.offset + count > self.size:
            raise PigFormatError(
                f"{self.source_name}: truncated at offset {self.offset}, need {count} bytes"
            )
        data = self.stream.read(count)
        if len(data) != count:
            raise PigFormatError(
                f"{self.source_name}: short read at offset {self.offset - len(data)}"
            )
        return data

    def unpack(self, fmt: str) -> tuple[Any, ...]:
        size = struct.calcsize(fmt)
        return struct.unpack(fmt, self.read(size))

    def u8(self) -> int:
        return self.unpack("<B")[0]

    def i16(self) -> int:
        return self.unpack("<h")[0]

    def u16(self) -> int:
        return self.unpack("<H")[0]

    def i32(self) -> int:
        return self.unpack("<i")[0]

    def f32s(self, count: int) -> list[float]:
        return list(self.unpack("<" + "f" * count))

    def skip(self, count: int) -> None:
        self.read(count)

    def string16(self) -> str:
        length = self.i16()
        if length < 0 or length > 32_768:
            raise PigFormatError(
                f"{self.source_name}: invalid UTF-8 string length {length} at {self.offset - 2}"
            )
        return self.read(length).decode("utf-8", errors="replace")

    def marker(self, label: str) -> int:
        value = self.i32()
        if value != PIG_MARKER:
            raise PigFormatError(
                f"{self.source_name}: expected marker {PIG_MARKER} for {label} "
                f"at {self.offset - 4}, got {value}"
            )
        return value


def inspect_pig(\n    data: bytes, source_name: str = "<memory>", *, include_geometry: bool = False,\n) -> dict[str, Any]:
    """Inspect PIG hierarchy and mesh metadata without decoding geometry."""
    reader = _Reader(data, source_name)
    reader.marker("file")
    node_count = reader.i16()
    if not 0 <= node_count <= MAX_RECORDS:
        raise PigFormatError(f"{source_name}: unreasonable node count {node_count}")

    nodes = []
    for index in range(node_count):
        reader.marker(f"node[{index}]")
        name = reader.string16()
        flags = reader.u8()
        parent_id = reader.i16()
        position = reader.f32s(3)
        rotation = reader.f32s(4)
        scale = reader.f32s(3)
        unknown_float = reader.f32s(1)[0]
        unknown_short = reader.i16()
        nodes.append({
            "name": name,
            "flags": flags,
            "parent_id": parent_id,
            "position": position,
            "rotation": rotation,
            "scale": scale,
            "unknown_float": unknown_float,
            "unknown_short": unknown_short,
        })

    separator = reader.u8()
    object_count = reader.i16()
    if not 0 <= object_count <= MAX_RECORDS:
        raise PigFormatError(f"{source_name}: unreasonable object count {object_count}")

    objects = []
    material_names: set[str] = set()
    texture_names: set[str] = set()
    total_meshes = 0
    total_vertices = 0
    total_indices = 0
    compressed_meshes = 0
    raw_meshes = 0

    for object_index in range(object_count):
        reader.marker(f"object[{object_index}]")
        node_id = reader.i32()
        lod_count = reader.i16()
        if not 0 <= lod_count <= 1024:
            raise PigFormatError(f"{source_name}: unreasonable LOD count {lod_count}")
        lods = []
        for lod_index in range(lod_count):
            lod_number = reader.u8()
            reader.marker(f"object[{object_index}].lod[{lod_index}]")
            extra_data_count = reader.i16()
            if not 0 <= extra_data_count <= MAX_RECORDS:
                raise PigFormatError(
                    f"{source_name}: unreasonable extra-data count {extra_data_count}"
                )
            bounds = reader.f32s(6)
            mesh_count = reader.i16()
            if not 0 <= mesh_count <= MAX_RECORDS:
                raise PigFormatError(f"{source_name}: unreasonable mesh count {mesh_count}")
            meshes = []
            total_meshes += mesh_count

            for mesh_index in range(mesh_count):
                reader.marker(
                    f"object[{object_index}].lod[{lod_index}].mesh[{mesh_index}]"
                )
                bitflags = reader.i32()
                fvf_code = reader.i32()
                pivot = reader.f32s(3)
                mesh_transform = None
                if bitflags & 1:
                    mesh_transform = {
                        "position": reader.f32s(3),
                        "scale": reader.f32s(3),
                    }
                vertex_count = reader.u16()
                index_count = reader.i32()
                if vertex_count > 1_000_000 or not 0 <= index_count <= 10_000_000:
                    raise PigFormatError(
                        f"{source_name}: unreasonable mesh counts "
                        f"vertices={vertex_count}, indices={index_count}"
                    )
                material_name = reader.string16()
                texture_count = reader.i16()
                if not 0 <= texture_count <= 256:
                    raise PigFormatError(
                        f"{source_name}: unreasonable texture count {texture_count}"
                    )
                textures = [reader.string16() for _ in range(texture_count)]
                material_names.add(material_name)
                texture_names.update(name for name in textures if name)
                separator_byte = reader.u8()
                buffer_size = reader.i32()
                geometry = {
                    "storage": "raw",
                    "buffer_bytes": buffer_size,
                    "compressed_bytes": 0,
                    "uncompressed_bytes": buffer_size,
                }
                if buffer_size == 0:
                    compressed_size = reader.i32()
                    uncompressed_size = reader.i32()
                    if (
                        not 0 <= compressed_size <= MAX_BUFFER_BYTES
                        or not 0 <= uncompressed_size <= MAX_BUFFER_BYTES
                    ):
                        raise PigFormatError(
                            f"{source_name}: invalid compressed geometry sizes "
                            f"{compressed_size}/{uncompressed_size}"
                        )
                    reader.skip(compressed_size)
                    geometry = {
                        "storage": "lz4",
                        "buffer_bytes": 0,
                        "compressed_bytes": compressed_size,
                        "uncompressed_bytes": uncompressed_size,
                    }
                    compressed_meshes += 1
                else:
                    if not 0 <= buffer_size <= MAX_BUFFER_BYTES:
                        raise PigFormatError(
                            f"{source_name}: invalid raw geometry size {buffer_size}"
                        )
                    reader.skip(buffer_size)
                    raw_meshes += 1

                for extra_index in range(extra_data_count):
                    reader.i16()
                    reader.i16()
                    extra_size = reader.i32()
                    if extra_size == 0:
                        compressed_size = reader.i32()
                        uncompressed_size = reader.i32()
                        if (
                            not 0 <= compressed_size <= MAX_BUFFER_BYTES
                            or not 0 <= uncompressed_size <= MAX_BUFFER_BYTES
                        ):
                            raise PigFormatError(
                                f"{source_name}: invalid extra-data sizes "
                                f"{compressed_size}/{uncompressed_size}"
                            )
                        reader.skip(compressed_size)
                    else:
                        if not 0 <= extra_size <= MAX_BUFFER_BYTES:
                            raise PigFormatError(
                                f"{source_name}: invalid extra-data size {extra_size}"
                            )
                        reader.skip(extra_size)

                meshes.append({
                    "lod": lod_number,
                    "bitflags": bitflags,
                    "fvf_code": fvf_code,
                    "vertex_attributes": [
                        label for flag, label in _FVF_FLAGS.items()
                        if fvf_code & flag
                    ],
                    "pivot": pivot,
                    "transform": mesh_transform,
                    "vertex_count": vertex_count,
                    "index_count": index_count,
                    "material": material_name,
                    "textures": textures,
                    "separator_byte": separator_byte,
                    "geometry": geometry,
                    "extra_data_records": extra_data_count,
                })
                total_vertices += vertex_count
                total_indices += index_count

            lods.append({
                "lod": lod_number,
                "bounds": bounds,
                "mesh_count": mesh_count,
                "meshes": meshes,
            })
        objects.append({
            "node_id": node_id,
            "lod_count": lod_count,
            "lods": lods,
        })

    trailing_bytes = reader.size - reader.offset
    trailer = reader.read(trailing_bytes)
    trailing_strings = [
        item.decode("ascii", errors="replace")
        for item in re.findall(rb"[ -~]{4,}", trailer)
    ]
    return {
        "status": "parsed",
        "source": source_name,
        "size_bytes": reader.size,
        "header_marker": PIG_MARKER,
        "node_count": node_count,
        "separator_byte": separator,
        "object_count": object_count,
        "mesh_count": total_meshes,
        "vertex_count": total_vertices,
        "index_count": total_indices,
        "compressed_mesh_count": compressed_meshes,
        "raw_mesh_count": raw_meshes,
        "material_names": sorted(material_names),
        "texture_names": sorted(texture_names),
        "nodes": nodes,
        "objects": objects,
        "trailing_bytes": trailing_bytes,
        "trailing_hex": trailer.hex(),
        "trailing_printable_strings": trailing_strings,
    }


def inspect_pig_archive(\n    archive_path: Path, *, include_geometry: bool = False,\n) -> dict[str, Any]:
    """Inspect all .pig model members in an embedded game-data ZIP."""
    if not archive_path.is_file():
        raise PigFormatError(f"game-data archive does not exist: {archive_path}")
    with zipfile.ZipFile(archive_path) as archive:
        names = sorted(
            info.filename for info in archive.infolist()
            if not info.is_dir() and info.filename.lower().endswith(".pig")
        )
        results = []
        for name in names:
            data = archive.read(name)
            try:
                results.append(inspect_pig(data, name, include_geometry=include_geometry))
            except PigFormatError as exc:
                results.append({
                    "source": name,
                    "size_bytes": len(data),
                    "status": "parse_failed",
                    "error": str(exc),
                })
    successes = [item for item in results if item.get("header_marker") == PIG_MARKER]
    failures = [item for item in results if item.get("status") == "parse_failed"]
    return {
        "archive": str(archive_path),
        "pig_file_count": len(names),
        "parse_success_count": len(successes),
        "parse_failure_count": len(failures),
        "total_nodes": sum(item["node_count"] for item in successes),
        "total_objects": sum(item["object_count"] for item in successes),
        "total_meshes": sum(item["mesh_count"] for item in successes),
        "total_vertices": sum(item["vertex_count"] for item in successes),
        "total_indices": sum(item["index_count"] for item in successes),
        "compressed_meshes": sum(item["compressed_mesh_count"] for item in successes),
        "raw_meshes": sum(item["raw_mesh_count"] for item in successes),
        "material_names": sorted({
            name for item in successes for name in item["material_names"]
        }),
        "texture_names": sorted({
            name for item in successes for name in item["texture_names"]
        }),
        "models": results,
    }
