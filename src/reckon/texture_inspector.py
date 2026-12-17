"""PVR texture inspection and conversion for embedded Gameloft game data."""

from __future__ import annotations

import binascii
import hashlib
import json
import struct
import zipfile
import zlib
from pathlib import Path
from typing import Any

PVR_MAGIC = 0x03525650
PVR_HEADER_SIZE = 52
MAX_TEXTURE_DIMENSION = 8192
MAX_TEXTURE_BYTES = 256 * 1024 * 1024


class TextureFormatError(ValueError):
    """Raised when a texture container is malformed or unsupported."""


def inspect_pvr(data: bytes, source: str = "<memory>") -> dict[str, Any]:
    if len(data) < PVR_HEADER_SIZE:
        raise TextureFormatError(f"{source}: truncated PVR v3 header")
    magic, flags, pixel_format = struct.unpack_from("<IIQ", data, 0)
    if magic != PVR_MAGIC:
        raise TextureFormatError(f"{source}: PVR v3 magic not found")
    (
        color_space, channel_type, height, width, depth, surfaces, faces,
        mip_count, metadata_size,
    ) = struct.unpack_from("<9I", data, 16)
    if not 1 <= width <= MAX_TEXTURE_DIMENSION or not 1 <= height <= MAX_TEXTURE_DIMENSION:
        raise TextureFormatError(f"{source}: invalid dimensions {width}x{height}")
    if depth != 1 or surfaces != 1 or faces != 1 or mip_count < 1:
        raise TextureFormatError(
            f"{source}: unsupported volume/cube/array texture "
            f"(depth={depth}, surfaces={surfaces}, faces={faces}, mips={mip_count})"
        )
    payload_offset = PVR_HEADER_SIZE + metadata_size
    if payload_offset > len(data):
        raise TextureFormatError(f"{source}: metadata extends beyond file")
    payload = data[payload_offset:]
    if len(payload) > MAX_TEXTURE_BYTES:
        raise TextureFormatError(f"{source}: texture payload exceeds size limit")

    format_bytes = pixel_format.to_bytes(8, "little")
    channel_names = format_bytes[:4]
    channel_bits = list(format_bytes[4:])
    if pixel_format == 6:
        pixel_format_name = "ETC1_RGB"
        expected = max(8, ((width + 3) // 4) * ((height + 3) // 4) * 8)
    elif channel_names == b"rgba" and channel_bits == [8, 8, 8, 8]:
        pixel_format_name = "RGBA8888"
        expected = width * height * 4
    elif channel_names == b"rgb\x00" and channel_bits == [8, 8, 8, 0]:
        pixel_format_name = "RGB888"
        expected = width * height * 3
    else:
        pixel_format_name = "UNKNOWN"
        expected = None
    if expected is not None and len(payload) != expected:
        raise TextureFormatError(
            f"{source}: payload length {len(payload)} does not match "
            f"{pixel_format_name} expected length {expected}"
        )
    return {
        "source": source,
        "container": "PVR v3",
        "size_bytes": len(data),
        "flags": flags,
        "pixel_format": pixel_format_name,
        "pixel_format_raw": f"0x{pixel_format:016x}",
        "channel_names": channel_names.decode("ascii", errors="replace").rstrip("\x00"),
        "channel_bits": channel_bits,
        "color_space": color_space,
        "channel_type": channel_type,
        "width": width,
        "height": height,
        "depth": depth,
        "surfaces": surfaces,
        "faces": faces,
        "mip_count": mip_count,
        "metadata_bytes": metadata_size,
        "payload_offset": payload_offset,
        "payload_bytes": len(payload),
        "payload_sha256": hashlib.sha256(payload).hexdigest(),
        "supported": expected is not None and mip_count == 1,
    }


def _pvr_rgba(data: bytes, source: str) -> tuple[dict[str, Any], bytes]:
    info = inspect_pvr(data, source)
    if not info["supported"]:
        raise TextureFormatError(f"{source}: unsupported PVR format {info['pixel_format']}")
    payload = data[info["payload_offset"]:]
    width, height = info["width"], info["height"]
    if info["pixel_format"] == "ETC1_RGB":
        try:
            import texture2ddecoder
        except ImportError as exc:
            raise TextureFormatError(
                "ETC1 conversion requires optional dependency texture2ddecoder"
            ) from exc
        bgra = texture2ddecoder.decode_etc1(payload, width, height)
        if len(bgra) != width * height * 4:
            raise TextureFormatError(f"{source}: ETC1 decoder returned an invalid byte count")
        rgba = bytearray(len(bgra))
        for offset in range(0, len(bgra), 4):
            rgba[offset:offset + 4] = bytes((
                bgra[offset + 2], bgra[offset + 1], bgra[offset], 255
            ))
        return info, bytes(rgba)
    if info["pixel_format"] == "RGBA8888":
        return info, payload
    if info["pixel_format"] == "RGB888":
        rgba = bytearray(width * height * 4)
        source_offset = 0
        target_offset = 0
        for _ in range(width * height):
            rgba[target_offset:target_offset + 4] = (
                payload[source_offset:source_offset + 3] + b"\xff"
            )
            source_offset += 3
            target_offset += 4
        return info, bytes(rgba)
    raise TextureFormatError(f"{source}: unsupported PVR pixel format")


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    body = kind + payload
    checksum = binascii.crc32(body) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + body + struct.pack(">I", checksum)


def write_png(path: Path, width: int, height: int, rgba: bytes) -> None:
    if len(rgba) != width * height * 4:
        raise TextureFormatError("RGBA byte count does not match image dimensions")
    rows = bytearray()
    stride = width * 4
    for y in range(height):
        rows.append(0)
        rows.extend(rgba[y * stride:(y + 1) * stride])
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    encoded = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(bytes(rows), level=9))
        + _png_chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded)


def export_texture_archive(archive_path: Path, output_dir: Path) -> dict[str, Any]:
    """Decode PVR/ETC1 and raw RGB(A) textures; preserve other image files."""
    if not archive_path.is_file():
        raise TextureFormatError(f"game-data archive does not exist: {archive_path}")
    output_dir.mkdir(parents=True, exist_ok=True)
    texture_dir = output_dir / "textures"
    texture_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    rgba_by_source: dict[str, tuple[dict[str, Any], bytes]] = {}
    source_names: set[str] = set()

    with zipfile.ZipFile(archive_path) as archive:
        names = sorted(
            info.filename for info in archive.infolist()
            if not info.is_dir() and info.filename.lower().startswith("textures/")
        )
        source_names.update(names)
        alpha_names = [name for name in names if name.lower().endswith(".tga__alpha")]
        base_names = [
            name for name in names
            if name.lower().endswith((".tga", ".jpg", ".jpeg", ".png"))
        ]

        for name in base_names:
            raw = archive.read(name)
            suffix = Path(name).suffix.lower()
            item: dict[str, Any] = {
                "source": name,
                "source_bytes": len(raw),
                "source_sha256": hashlib.sha256(raw).hexdigest(),
            }
            if suffix in {".jpg", ".jpeg", ".png"}:
                target = texture_dir / Path(name).name
                target.write_bytes(raw)
                item.update({
                    "status": "copied",
                    "output": f"textures/{target.name}",
                    "output_bytes": len(raw),
                })
                results.append(item)
                continue
            try:
                info, rgba = _pvr_rgba(raw, name)
            except TextureFormatError as exc:
                item.update({"status": "unsupported", "error": str(exc)})
                results.append(item)
                continue
            rgba_by_source[name] = (info, rgba)
            target = texture_dir / f"{Path(name).stem}.png"
            write_png(target, info["width"], info["height"], rgba)
            item.update({
                "status": "decoded",
                "container": info["container"],
                "pixel_format": info["pixel_format"],
                "width": info["width"],
                "height": info["height"],
                "mip_count": info["mip_count"],
                "output": f"textures/{target.name}",
                "output_bytes": target.stat().st_size,
            })
            results.append(item)

        by_source = {item["source"]: item for item in results}
        for alpha_name in alpha_names:
            raw = archive.read(alpha_name)
            base_name = alpha_name[:-7]
            alpha_result: dict[str, Any] = {
                "source": alpha_name,
                "source_bytes": len(raw),
                "source_sha256": hashlib.sha256(raw).hexdigest(),
            }
            try:
                alpha_info, alpha_rgba = _pvr_rgba(raw, alpha_name)
            except TextureFormatError as exc:
                alpha_result.update({"status": "unsupported", "error": str(exc)})
                results.append(alpha_result)
                continue
            base = rgba_by_source.get(base_name)
            same_dimensions = (
                base is not None
                and base[0]["width"] == alpha_info["width"]
                and base[0]["height"] == alpha_info["height"]
            )
            if base and same_dimensions:
                base_rgba = bytearray(base[1])
                alpha_values = []
                grayscale = True
                for offset in range(0, len(alpha_rgba), 4):
                    red, green, blue = alpha_rgba[offset:offset + 3]
                    if max(red, green, blue) - min(red, green, blue) > 3:
                        grayscale = False
                    alpha_values.append(red)
                if grayscale:
                    for pixel, alpha in enumerate(alpha_values):
                        base_rgba[pixel * 4 + 3] = alpha
                    base_path = texture_dir / f"{Path(base_name).stem}.png"
                    write_png(
                        base_path, alpha_info["width"], alpha_info["height"],
                        bytes(base_rgba),
                    )
                    base_item = by_source.get(base_name)
                    if base_item:
                        base_item["alpha_companion"] = alpha_name
                        base_item["alpha_merge"] = "grayscale ETC1 red channel"
                        base_item["output_bytes"] = base_path.stat().st_size
                    alpha_result["status"] = "merged_into_base"
                else:
                    alpha_result["status"] = "decoded_separate_non_grayscale"
            else:
                alpha_result["status"] = "decoded_separate_no_matching_base"
            alpha_target = texture_dir / f"{Path(base_name).stem}__alpha.png"
            write_png(
                alpha_target, alpha_info["width"], alpha_info["height"], alpha_rgba
            )
            alpha_result.update({
                "pixel_format": alpha_info["pixel_format"],
                "width": alpha_info["width"],
                "height": alpha_info["height"],
                "output": f"textures/{alpha_target.name}",
                "output_bytes": alpha_target.stat().st_size,
            })
            results.append(alpha_result)

    decoded_statuses = {
        "decoded", "merged_into_base", "decoded_separate_non_grayscale",
        "decoded_separate_no_matching_base",
    }
    decoded = [item for item in results if item["status"] in decoded_statuses]
    formats: dict[str, int] = {}
    for item in results:
        key = item.get("pixel_format", item["status"])
        formats[key] = formats.get(key, 0) + 1
    manifest = {
        "archive": str(archive_path),
        "texture_member_count": len(source_names),
        "result_count": len(results),
        "decoded_or_copied_count": len(decoded) + sum(
            1 for item in results if item["status"] == "copied"
        ),
        "unsupported_count": sum(1 for item in results if item["status"] == "unsupported"),
        "format_counts": dict(sorted(formats.items())),
        "alpha_companion_count": len(alpha_names),
        "files": results,
    }
    (output_dir / "texture-inventory.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest
