"""Read-only parser and geometry decoder for Gameloft PIG model containers.

It validates hierarchy, vertex streams, indices and optional LZ4 buffers; it
never executes model payloads.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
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



def decode_mesh_buffer(
    data: bytes, vertex_count: int, index_count: int, fvf_code: int,
) -> dict[str, Any]:
    """Decode PIG positions, normals, UVs and uint16 indices with strict bounds."""
    if vertex_count < 0 or index_count < 0 or len(data) > MAX_BUFFER_BYTES:
        raise PigFormatError("invalid geometry counts or buffer size")
    cursor = 0
    decoded: dict[str, Any] = {}
    encodings: dict[str, str] = {}
    opaque: dict[str, int] = {}

    def align(label: str) -> None:
        nonlocal cursor
        if cursor + 2 > len(data):
            raise PigFormatError(f"{label}: missing alignment prefix")
        padding = struct.unpack_from("<h", data, cursor)[0]
        cursor += 2
        if padding < 0 or cursor + padding > len(data):
            raise PigFormatError(f"{label}: invalid alignment padding {padding}")
        cursor += padding

    def decode_vec(label: str, components: int, packed_components: int) -> None:
        nonlocal cursor
        align(label)
        stride = packed_components * 2
        expected = 16 - ((vertex_count * stride) % 16) - 2
        probe = cursor + vertex_count * stride
        packed = probe + 2 <= len(data) and struct.unpack_from("<h", data, probe)[0] == expected
        if packed:
            values = struct.unpack_from(
                "<" + "h" * (vertex_count * packed_components), data, cursor
            )
            cursor += vertex_count * stride
            encodings[label] = "int16_normalized"
            if label == "POSITION":
                decoded[label] = [
                    [values[i * 4] / 32767.0, values[i * 4 + 1] / 32767.0,
                     values[i * 4 + 2] / 32767.0] for i in range(vertex_count)
                ]
            else:
                decoded[label] = [
                    [values[i * 2] / 32767.0, 1.0 - values[i * 2 + 1] / 32767.0]
                    for i in range(vertex_count)
                ]
        else:
            values = struct.unpack_from("<" + "f" * (vertex_count * components), data, cursor)
            cursor += vertex_count * components * 4
            encodings[label] = "float32"
            if label == "POSITION":
                decoded[label] = [
                    list(values[i * 3:i * 3 + 3]) for i in range(vertex_count)
                ]
            else:
                decoded[label] = [
                    [values[i * 2], 1.0 - values[i * 2 + 1]] for i in range(vertex_count)
                ]
        if cursor > len(data):
            raise PigFormatError(f"{label}: stream exceeds geometry buffer")

    def skip_stream(label: str, stride: int) -> None:
        nonlocal cursor
        align(label)
        size = vertex_count * stride
        if cursor + size > len(data):
            raise PigFormatError(f"{label}: stream exceeds geometry buffer")
        cursor += size
        opaque[label] = stride

    if fvf_code & 1:
        decode_vec("POSITION", 3, 4)
    if fvf_code & 2:
        align("NORMAL")
        size = vertex_count * 4
        if cursor + size > len(data):
            raise PigFormatError("NORMAL: stream exceeds geometry buffer")
        values = struct.unpack_from("<" + "b" * size, data, cursor)
        cursor += size
        decoded["NORMAL"] = [
            [values[i * 4] / 127.0, values[i * 4 + 1] / 127.0,
             values[i * 4 + 2] / 127.0] for i in range(vertex_count)
        ]
        encodings["NORMAL"] = "snorm8x4"
    for flag in (4, 8, 16, 32, 64):
        if fvf_code & flag:
            skip_stream(f"FVF_{flag}", 4)
    if fvf_code & 128:
        decode_vec("TEXCOORD_0", 2, 2)
    if fvf_code & 256:
        decode_vec("TEXCOORD_1", 2, 2)
    if fvf_code & 512:
        align("FVF_512")
        expected = 16 - ((vertex_count * 4) % 16) - 2
        probe = cursor + vertex_count * 4
        four_byte = (
            probe + 2 <= len(data)
            and struct.unpack_from("<h", data, probe)[0] == expected
        )
        stride = 4 if four_byte else 8
        size = vertex_count * stride
        if cursor + size > len(data):
            raise PigFormatError("FVF_512: stream exceeds geometry buffer")
        cursor += size
        opaque["FVF_512"] = stride
    if fvf_code & 1024:
        skip_stream("FVF_1024", 8)

    index_offset = len(data) - index_count * 2
    if index_offset < cursor:
        raise PigFormatError("index buffer overlaps vertex streams")
    indices = struct.unpack_from("<" + "H" * index_count, data, index_offset)
    if indices and max(indices) >= vertex_count:
        raise PigFormatError(f"index {max(indices)} exceeds vertex count {vertex_count}")
    positions = decoded.get("POSITION")
    if positions:
        if not all(math.isfinite(value) for point in positions for value in point):
            raise PigFormatError("POSITION contains non-finite values")
        decoded["POSITION_MIN"] = [min(point[a] for point in positions) for a in range(3)]
        decoded["POSITION_MAX"] = [max(point[a] for point in positions) for a in range(3)]
    decoded["INDICES"] = list(indices)
    decoded["encoding"] = encodings
    decoded["opaque_streams"] = opaque
    decoded["vertex_stream_bytes"] = cursor
    decoded["index_offset"] = index_offset
    decoded["alignment_gap_bytes"] = index_offset - cursor
    decoded["opaque_tail"] = data[cursor:index_offset]
    return decoded


def inspect_pig(
    data: bytes, source_name: str = "<memory>", *, include_geometry: bool = False,
) -> dict[str, Any]:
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
                    geometry_buffer = None
                    if include_geometry:
                        compressed_payload = reader.read(compressed_size)
                        try:
                            import lz4.block
                        except ImportError as exc:
                            raise PigFormatError(
                                "LZ4 geometry requires optional dependency lz4"
                            ) from exc
                        try:
                            geometry_buffer = lz4.block.decompress(
                                compressed_payload, uncompressed_size=uncompressed_size
                            )
                        except Exception as exc:
                            raise PigFormatError(f"invalid LZ4 geometry: {exc}") from exc
                    else:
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
                    geometry_buffer = reader.read(buffer_size) if include_geometry else None
                    if not include_geometry:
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

                mesh_record = {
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
                }
                if include_geometry:
                    if geometry_buffer is None:
                        raise PigFormatError(f"{source_name}: geometry buffer missing")
                    mesh_record["decoded_geometry"] = decode_mesh_buffer(
                        geometry_buffer, vertex_count, index_count, fvf_code
                    )
                meshes.append(mesh_record)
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


def inspect_pig_archive(
    archive_path: Path, *, include_geometry: bool = False,
) -> dict[str, Any]:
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



def inspect_pig_geometry_archive(archive_path: Path) -> dict[str, Any]:
    """Decode and validate every mesh stream in an embedded PIG archive."""
    report = inspect_pig_archive(archive_path, include_geometry=True)
    encoding_counts: dict[str, int] = {}
    opaque_stream_counts: dict[str, int] = {}
    alignment_gaps: dict[str, int] = {}
    decoded_meshes = 0
    invalid_meshes = 0
    for model in report["models"]:
        if model.get("status") != "parsed":
            continue
        for obj in model["objects"]:
            for lod in obj["lods"]:
                for mesh in lod["meshes"]:
                    decoded = mesh.pop("decoded_geometry", None)
                    if decoded is None:
                        invalid_meshes += 1
                        mesh["geometry_decode"] = {"status": "missing"}
                        continue
                    decoded_meshes += 1
                    for name, encoding in decoded["encoding"].items():
                        key = f"{name}:{encoding}"
                        encoding_counts[key] = encoding_counts.get(key, 0) + 1
                    for name, stride in decoded["opaque_streams"].items():
                        key = f"{name}:{stride}bytes_per_vertex"
                        opaque_stream_counts[key] = opaque_stream_counts.get(key, 0) + 1
                    opaque_tail = decoded.pop("opaque_tail", b"")
                    gap = str(decoded["alignment_gap_bytes"])
                    alignment_gaps[gap] = alignment_gaps.get(gap, 0) + 1
                    mesh["geometry_decode"] = {
                        "status": "decoded",
                        "encoding": decoded["encoding"],
                        "opaque_streams": decoded["opaque_streams"],
                        "position_min": decoded.get("POSITION_MIN"),
                        "position_max": decoded.get("POSITION_MAX"),
                        "vertex_stream_bytes": decoded["vertex_stream_bytes"],
                        "index_offset": decoded["index_offset"],
                        "alignment_gap_bytes": decoded["alignment_gap_bytes"],
                        "indices_validated": True,
                        "opaque_tail_bytes": len(opaque_tail),
                        "opaque_tail_sha256": hashlib.sha256(opaque_tail).hexdigest(),
                        "opaque_tail_classification": (
                            "unclassified_vertex_data_candidate"
                            if len(opaque_tail) > 16 else "alignment_or_padding"
                        ),
                    }
    report["geometry_decode"] = {
        "status": (
            "complete"
            if not report["parse_failure_count"] and not invalid_meshes
            else "partial"
        ),
        "decoded_meshes": decoded_meshes,
        "invalid_meshes": invalid_meshes,
        "encoding_counts": dict(sorted(encoding_counts.items())),
        "opaque_stream_counts": dict(sorted(opaque_stream_counts.items())),
        "alignment_gap_counts": dict(sorted(alignment_gaps.items(), key=lambda item: int(item[0]))),
        "index_validation": "all decoded indices are within their mesh vertex ranges",
    }
    return report



def export_pig_archive(archive_path: Path, output_dir: Path) -> dict[str, Any]:
    """Export every PIG model and each available LOD as glTF 2.0.

    Geometry is exported as float32 positions/normals/UVs and uint16 indices.
    Source PIG node and mesh transforms are preserved. Source texture names and
    unclassified vertex-tail bytes remain attached as glTF extras/bufferViews.
    """
    report = inspect_pig_archive(archive_path, include_geometry=True)
    from .texture_inspector import export_texture_archive

    texture_report = export_texture_archive(archive_path, output_dir)
    texture_lookup: dict[str, str] = {}
    ambiguous_texture_stems: set[str] = set()
    for texture in texture_report["files"]:
        if not texture.get("output") or texture["source"].lower().endswith(".tga__alpha"):
            continue
        stem = Path(texture["source"]).stem.casefold()
        if stem in texture_lookup:
            ambiguous_texture_stems.add(stem)
        else:
            texture_lookup[stem] = texture["output"]
    for stem in ambiguous_texture_stems:
        texture_lookup.pop(stem, None)
    all_texture_refs = {
        name for model in report["models"] if model.get("status") == "parsed"
        for name in model["texture_names"]
    }
    matched_texture_refs = {
        name for name in all_texture_refs if Path(name).stem.casefold() in texture_lookup
    }
    model_dir = output_dir / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    exported = []
    failures = []

    for model in report["models"]:
        if model.get("status") != "parsed":
            failures.append({
                "source": model.get("source"),
                "error": model.get("error", "PIG parse failed"),
            })
            continue
        source = model["source"]
        stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", Path(source).stem)
        binary = bytearray()
        buffer_views: list[dict[str, Any]] = []
        accessors: list[dict[str, Any]] = []
        gltf_meshes: list[dict[str, Any]] = []
        materials: list[dict[str, Any]] = []
        images: list[dict[str, Any]] = []
        texture_assets: list[dict[str, Any]] = []
        image_indices: dict[str, int] = {}
        texture_indices: dict[str, int] = {}
        material_indices: dict[tuple[str, tuple[str, ...]], int] = {}
        scenes: list[dict[str, Any]] = []
        gltf_nodes: list[dict[str, Any]] = []
        lod_values = sorted({
            lod["lod"]
            for obj in model["objects"]
            for lod in obj["lods"]
        })

        def add_accessor(
            values: list[Any],
            components: int,
            component_type: int,
            type_name: str,
            target: int,
            *,
            include_bounds: bool = False,
        ) -> int:
            while len(binary) % 4:
                binary.append(0)
            offset = len(binary)
            flat = [value for row in values for value in row] if components > 1 else values
            if component_type == 5126:
                payload = struct.pack("<" + "f" * len(flat), *flat)
            elif component_type == 5123:
                payload = struct.pack("<" + "H" * len(flat), *flat)
            else:
                raise PigFormatError(f"unsupported glTF component type {component_type}")
            binary.extend(payload)
            view: dict[str, Any] = {
                "buffer": 0,
                "byteOffset": offset,
                "byteLength": len(payload),
                "target": target,
            }
            view_index = len(buffer_views)
            buffer_views.append(view)
            accessor: dict[str, Any] = {
                "bufferView": view_index,
                "componentType": component_type,
                "count": len(values),
                "type": type_name,
            }
            if include_bounds and values:
                accessor["min"] = [
                    min(row[axis] for row in values) for axis in range(components)
                ]
                accessor["max"] = [
                    max(row[axis] for row in values) for axis in range(components)
                ]
            accessor_index = len(accessors)
            accessors.append(accessor)
            return accessor_index

        def texture_index(filename: str) -> int | None:
            output = texture_lookup.get(Path(filename).stem.casefold())
            if not output:
                return None
            if output not in texture_indices:
                image_index = len(images)
                images.append({
                    "name": Path(output).stem,
                    "uri": f"../{output}",
                })
                texture_indices[output] = len(texture_assets)
                texture_assets.append({"source": image_index})
            return texture_indices[output]

        def material_index(name: str, texture_names: list[str]) -> int:
            key = (name, tuple(texture_names))
            if key in material_indices:
                return material_indices[key]
            slots = []
            for slot, filename in enumerate(texture_names):
                if not filename:
                    continue
                matched = texture_index(filename)
                slots.append({
                    "slot": slot,
                    "filename": filename,
                    "semantic": (
                        "diffuse" if slot == 0 else
                        "normal" if slot == 2 else "unknown"
                    ),
                    "exported": matched is not None,
                })
            pbr: dict[str, Any] = {
                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                "metallicFactor": 0.0,
                "roughnessFactor": 1.0,
            }
            if texture_names:
                diffuse = texture_index(texture_names[0]) if texture_names[0] else None
                if diffuse is not None:
                    pbr["baseColorTexture"] = {"index": diffuse}
            material: dict[str, Any] = {
                "name": name or "unnamed",
                "doubleSided": True,
                "pbrMetallicRoughness": pbr,
                "extras": {"source_texture_slots": slots},
            }
            if len(texture_names) > 2 and texture_names[2]:
                normal = texture_index(texture_names[2])
                if normal is not None:
                    material["normalTexture"] = {"index": normal}
            index = len(materials)
            material_indices[key] = index
            materials.append(material)
            return index

        for lod_number in lod_values:
            node_map: list[int] = []
            scene_nodes: list[dict[str, Any]] = []
            roots: list[int] = []
            for node in model["nodes"]:
                entry: dict[str, Any] = {
                    "name": node["name"] or "unnamed",
                    "translation": node["position"],
                    "rotation": node["rotation"],
                    "scale": node["scale"],
                    "extras": {
                        "source_flags": node["flags"],
                        "source_parent_id": node["parent_id"],
                        "unknown_float": node["unknown_float"],
                        "unknown_short": node["unknown_short"],
                    },
                }
                node_map.append(len(scene_nodes))
                scene_nodes.append(entry)
            for index, node in enumerate(model["nodes"]):
                parent = node["parent_id"]
                if parent == -1:
                    roots.append(node_map[index])
                elif 0 <= parent < len(node_map):
                    scene_nodes[node_map[parent]].setdefault("children", []).append(
                        node_map[index]
                    )
                else:
                    raise PigFormatError(f"{source}: invalid PIG parent node {parent}")

            lod_mesh_count = 0
            for object_index, obj in enumerate(model["objects"]):
                selected_lod = next(
                    (item for item in obj["lods"] if item["lod"] == lod_number), None
                )
                if selected_lod is None:
                    continue
                parent_id = obj["node_id"]
                if not 0 <= parent_id < len(node_map):
                    raise PigFormatError(f"{source}: invalid object node id {parent_id}")
                for mesh_index, mesh in enumerate(selected_lod["meshes"]):
                    decoded = mesh.get("decoded_geometry")
                    if not decoded or "POSITION" not in decoded:
                        raise PigFormatError(
                            f"{source}: mesh {object_index}/{mesh_index} has no positions"
                        )
                    attributes = {
                        "POSITION": add_accessor(
                            decoded["POSITION"], 3, 5126, "VEC3", 34962,
                            include_bounds=True,
                        )
                    }
                    if "NORMAL" in decoded:
                        attributes["NORMAL"] = add_accessor(
                            decoded["NORMAL"], 3, 5126, "VEC3", 34962
                        )
                    if "TEXCOORD_0" in decoded:
                        attributes["TEXCOORD_0"] = add_accessor(
                            decoded["TEXCOORD_0"], 2, 5126, "VEC2", 34962
                        )
                    if "TEXCOORD_1" in decoded:
                        attributes["TEXCOORD_1"] = add_accessor(
                            decoded["TEXCOORD_1"], 2, 5126, "VEC2", 34962
                        )
                    index_accessor = add_accessor(
                        decoded["INDICES"], 1, 5123, "SCALAR", 34963
                    )
                    tail = decoded.get("opaque_tail", b"")
                    tail_view = None
                    if tail:
                        while len(binary) % 4:
                            binary.append(0)
                        tail_view = len(buffer_views)
                        buffer_views.append({
                            "buffer": 0,
                            "byteOffset": len(binary),
                            "byteLength": len(tail),
                        })
                        binary.extend(tail)
                    tex_slots = [
                        {"slot": i, "filename": name}
                        for i, name in enumerate(mesh["textures"]) if name
                    ]
                    primitive_extras = {
                        "source_fvf_code": mesh["fvf_code"],
                        "source_lod": lod_number,
                        "source_pivot": mesh["pivot"],
                        "source_material": mesh["material"],
                        "source_texture_slots": tex_slots,
                        "opaque_streams": decoded["opaque_streams"],
                        "alignment_gap_bytes": decoded["alignment_gap_bytes"],
                    }
                    if tail_view is not None:
                        primitive_extras["opaque_tail_buffer_view"] = tail_view
                        primitive_extras["opaque_tail_sha256"] = hashlib.sha256(
                            tail
                        ).hexdigest()
                    mesh_id = len(gltf_meshes)
                    gltf_meshes.append({
                        "name": f"{mesh['material'] or 'mesh'}_lod{lod_number}_{mesh_index}",
                        "primitives": [{
                            "attributes": attributes,
                            "indices": index_accessor,
                            "material": material_index(
                                mesh["material"], mesh["textures"]
                            ),
                            "mode": 4,
                            "extras": primitive_extras,
                        }],
                    })
                    mesh_node: dict[str, Any] = {
                        "name": (
                            f"{model['nodes'][parent_id]['name']}_"
                            f"{mesh['material'] or 'mesh'}_lod{lod_number}_{mesh_index}"
                        ),
                        "mesh": mesh_id,
                    }
                    transform = mesh.get("transform")
                    if transform:
                        mesh_node["translation"] = transform["position"]
                        mesh_node["scale"] = transform["scale"]
                    child_id = len(scene_nodes)
                    scene_nodes.append(mesh_node)
                    scene_nodes[node_map[parent_id]].setdefault("children", []).append(
                        child_id
                    )
                    lod_mesh_count += 1

            scene_offset = len(gltf_nodes)
            for node in scene_nodes:
                if "children" in node:
                    node["children"] = [child + scene_offset for child in node["children"]]
            gltf_nodes.extend(scene_nodes)
            scene_roots = [index + scene_offset for index in roots]
            scenes.append({
                "name": f"LOD {lod_number}",
                "nodes": scene_roots,
                "extras": {"source_lod": lod_number, "mesh_count": lod_mesh_count},
            })

        bin_name = f"{stem}.bin"
        gltf = {
            "asset": {
                "version": "2.0",
                "generator": "Reckon PIG exporter",
                "extras": {
                    "source": source,
                    "source_format": "Gameloft PIG",
                    "available_lods": lod_values,
                    "texture_conversion": (
                        "not yet converted; source filenames retained "
                        "in material extras"
                    ),
                },
            },
            "scene": 0,
            "scenes": scenes,
            "nodes": gltf_nodes,
            "meshes": gltf_meshes,
            "materials": materials,
            "images": images,
            "textures": texture_assets,
            "buffers": [{"uri": bin_name, "byteLength": len(binary)}],
            "bufferViews": buffer_views,
            "accessors": accessors,
        }
        (model_dir / bin_name).write_bytes(binary)
        (model_dir / f"{stem}.gltf").write_text(
            json.dumps(gltf, separators=(",", ":")) + "\n", encoding="utf-8"
        )
        exported.append({
            "source": source,
            "gltf": f"models/{stem}.gltf",
            "binary": f"models/{bin_name}",
            "lods": lod_values,
            "mesh_count": len(gltf_meshes),
            "material_count": len(materials),
            "binary_bytes": len(binary),
        })

    manifest = {
        "source_archive": str(archive_path),
        "source_model_count": report["pig_file_count"],
        "exported_model_count": len(exported),
        "failed_model_count": len(failures),
        "exported_mesh_count": sum(item["mesh_count"] for item in exported),
        "exported_binary_bytes": sum(item["binary_bytes"] for item in exported),
        "texture_reference_count": len(all_texture_refs),
        "matched_texture_reference_count": len(matched_texture_refs),
        "unmatched_texture_references": sorted(all_texture_refs - matched_texture_refs),
        "texture_export": {
            "texture_member_count": texture_report["texture_member_count"],
            "unsupported_count": texture_report["unsupported_count"],
            "format_counts": texture_report["format_counts"],
        },
        "models": exported,
        "failures": failures,
        "limitations": [
            "PIG node and mesh transforms are preserved.",
            (
                "Each available LOD is exported as a separate glTF scene; "
                "LOD 1 is the default scene."
            ),
            (
                "Recognized PVR textures are converted to PNG and diffuse/normal "
                "slots are attached when filenames match."
            ),
            "Unmatched source texture references remain in material extras and the manifest.",
            (
                "Unknown per-vertex tail bytes are preserved in untyped "
                "bufferViews for further analysis."
            ),
            (
                "Source triangle index order is preserved without guessing "
                "engine winding conventions."
            ),
        ],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "export-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest
