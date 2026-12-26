#!/usr/bin/env python3
"""Fingerprint extensionless Asphalt Legends asset payloads without executing them."""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import pathlib
import re
import shutil
import tempfile
import zipfile
from typing import Any

from reckon.clara_inspector import ClaraInspectionError, inspect_clara_archive
from reckon.game_data_inspector import GameDataInspectionError, inspect_game_data
from reckon.pig_inspector import PigFormatError, inspect_pig_geometry_archive
from reckon.texture_inspector import TextureFormatError, inspect_pvr

MAGICS = [
    ("ZIP", b"PK\x03\x04"),
    ("GZIP", b"\x1f\x8b"),
    ("ZSTD", b"\x28\xb5\x2f\xfd"),
    ("LZ4_FRAME", b"\x04\x22\x4d\x18"),
    ("LZ4_LEGACY", b"\x02\x21\x4c\x18"),
    ("OGG", b"OggS"),
    ("PVR3", b"PVR\x03"),
    ("ASTC", b"\x13\xab\xa1\x5c"),
    ("KTX1", b"\xabKTX 11\xbb\r\n\x1a\n"),
    ("KTX2", b"\xabKTX 20\xbb\r\n\x1a\n"),
    ("DDS", b"DDS "),
    ("PNG", b"\x89PNG\r\n\x1a\n"),
    ("JPEG", b"\xff\xd8\xff"),
    ("RIFF", b"RIFF"),
    ("FLAC", b"fLaC"),
    ("SQLITE", b"SQLite format 3\x00"),
    ("ELF", b"\x7fELF"),
    ("UNITYFS", b"UnityFS"),
    ("PACK", b"PACK"),
    ("ZLIB_78_01", b"\x78\x01"),
    ("ZLIB_78_9C", b"\x78\x9c"),
    ("ZLIB_78_DA", b"\x78\xda"),
]
HASHED_NAME = re.compile(r"^[0-9A-Fa-f]{16,64}$")
PRINTABLE = re.compile(rb"[\x20-\x7e]{6,}")


def entropy(data: bytes) -> float:
    if not data:
        return 0.0
    counts = collections.Counter(data)
    length = len(data)
    return round(
        -sum((count / length) * math.log2(count / length) for count in counts.values()),
        4,
    )


def signatures_at_offsets(data: bytes, scan_limit: int = 4096) -> list[dict[str, Any]]:
    found = []
    for label, magic in MAGICS:
        offset = data.find(magic, 0, min(len(data), scan_limit))
        if offset >= 0:
            found.append({"format": label, "offset": offset})
    return found


def strings_from_sample(data: bytes, limit: int = 18) -> list[str]:
    values = []
    seen = set()
    for match in PRINTABLE.finditer(data):
        value = match.group(0).decode("ascii", "replace")
        if value not in seen:
            seen.add(value)
            values.append(value[:180])
        if len(values) >= limit:
            break
    return values


def zip_method(value: int) -> str:
    return {
        zipfile.ZIP_STORED: "stored",
        zipfile.ZIP_DEFLATED: "deflated",
        zipfile.ZIP_BZIP2: "bzip2",
        zipfile.ZIP_LZMA: "lzma",
    }.get(value, f"method_{value}")


def write_json(path: pathlib.Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def sha256_zip_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> str:
    digest = hashlib.sha256()
    with archive.open(info) as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--splits", required=True, type=pathlib.Path)
    parser.add_argument("--output", required=True, type=pathlib.Path)
    args = parser.parse_args()

    split_dir = args.splits.resolve(strict=True)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    apk_files = sorted(split_dir.glob("*.apk"))
    if not apk_files:
        raise SystemExit("No split APK files available.")

    groups: dict[str, dict[str, Any]] = {}
    all_samples = []
    pack_details = []
    total_asset_bytes = 0
    total_asset_files = 0

    for apk in apk_files:
        with zipfile.ZipFile(apk) as archive:
            for info in archive.infolist():
                if info.is_dir() or not info.filename.startswith("assets/"):
                    continue
                total_asset_files += 1
                total_asset_bytes += info.file_size
                parts = pathlib.PurePosixPath(info.filename).parts
                group = parts[1] if len(parts) > 1 else "root"
                row = groups.setdefault(
                    group,
                    {
                        "split": apk.name,
                        "file_count": 0,
                        "total_bytes": 0,
                        "extensionless_count": 0,
                        "hashed_filename_count": 0,
                        "compression_methods": collections.Counter(),
                        "magic_counts": collections.Counter(),
                        "entropy_bins": collections.Counter(),
                        "largest_files": [],
                    },
                )
                row["file_count"] += 1
                row["total_bytes"] += info.file_size
                row["compression_methods"][zip_method(info.compress_type)] += 1
                name = pathlib.PurePosixPath(info.filename).name
                if not pathlib.PurePosixPath(name).suffix:
                    row["extensionless_count"] += 1
                if HASHED_NAME.fullmatch(name):
                    row["hashed_filename_count"] += 1

                with archive.open(info) as stream:
                    sample = stream.read(4096)
                detected = signatures_at_offsets(sample)
                if detected:
                    for match in detected:
                        row["magic_counts"][match["format"]] += 1
                else:
                    row["magic_counts"]["unknown_at_sampled_offsets"] += 1
                sample_entropy = entropy(sample)
                if sample_entropy < 5.0:
                    row["entropy_bins"]["low_lt_5"] += 1
                elif sample_entropy < 7.2:
                    row["entropy_bins"]["medium_5_to_7_2"] += 1
                else:
                    row["entropy_bins"]["high_gte_7_2"] += 1

                candidate = {
                    "split": apk.name,
                    "path": info.filename,
                    "bytes": info.file_size,
                    "compressed_bytes": info.compress_size,
                    "zip_method": zip_method(info.compress_type),
                    "magic": detected,
                    "sample_entropy": sample_entropy,
                    "first_32_bytes_hex": sample[:32].hex(),
                }
                row["largest_files"].append(candidate)
                all_samples.append((info.file_size, apk, info, candidate))

                if info.filename.lower().endswith(".pack"):
                    with archive.open(info) as stream:
                        first_megabyte = stream.read(1024 * 1024)
                    pack_detail = {
                        **candidate,
                        "sha256": sha256_zip_member(archive, info),
                        "first_1mb_entropy": entropy(first_megabyte),
                        "first_256_bytes_hex": first_megabyte[:256].hex(),
                        "signatures_in_first_4kb": signatures_at_offsets(
                            first_megabyte[:4096]
                        ),
                        "sample_strings": strings_from_sample(first_megabyte),
                        "interpretation": (
                            "Recognized header signature(s) present."
                            if signatures_at_offsets(first_megabyte[:4096])
                            else (
                                "No recognized standard container or media signature "
                                "in the first 4 KiB; proprietary pack or headerless "
                                "payload remains possible."
                            )
                        ),
                    }
                    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as temp_file:
                        pack_path = pathlib.Path(temp_file.name)
                        with archive.open(info) as source:
                            shutil.copyfileobj(source, temp_file, length=8 * 1024 * 1024)
                    try:
                        with zipfile.ZipFile(pack_path) as inner:
                            inner_infos = [
                                item for item in inner.infolist() if not item.is_dir()
                            ]
                            inner_extensions = collections.Counter()
                            inner_methods = collections.Counter()
                            inner_magic = collections.Counter()
                            inner_entropy = collections.Counter()
                            inner_pvr = []
                            inner_pig_count = 0
                            inner_clara_count = 0
                            inner_total_bytes = 0
                            inner_largest = []
                            for inner_info in inner_infos:
                                inner_total_bytes += inner_info.file_size
                                inner_name = pathlib.PurePosixPath(inner_info.filename).name
                                inner_extensions[
                                    pathlib.PurePosixPath(inner_name).suffix.lower() or "[none]"
                                ] += 1
                                inner_methods[zip_method(inner_info.compress_type)] += 1
                                with inner.open(inner_info) as source:
                                    first_megabyte = source.read(1024 * 1024)
                                inner_sample = first_megabyte[:4096]
                                inner_matches = signatures_at_offsets(inner_sample)
                                sample_dir = output / "so-pack-inner-samples"
                                sample_dir.mkdir(parents=True, exist_ok=True)
                                sample_name = (
                                    pathlib.PurePosixPath(inner_info.filename).name
                                    .replace("/", "_")
                                    .replace("\\", "_")
                                )
                                sample_path = sample_dir / f"{sample_name}.first-1mb.bin"
                                sample_path.write_bytes(first_megabyte)
                                inner_full_hash = sha256_zip_member(inner, inner_info)
                                inner_first_megabyte_signatures = signatures_at_offsets(
                                    first_megabyte, scan_limit=1024 * 1024
                                )
                                if inner_matches:
                                    for match in inner_matches:
                                        inner_magic[match["format"]] += 1
                                else:
                                    inner_magic["unknown"] += 1
                                inner_entropy_value = entropy(inner_sample)
                                if inner_entropy_value < 5.0:
                                    inner_entropy["low_lt_5"] += 1
                                elif inner_entropy_value < 7.2:
                                    inner_entropy["medium_5_to_7_2"] += 1
                                else:
                                    inner_entropy["high_gte_7_2"] += 1
                                suffix = pathlib.PurePosixPath(inner_name).suffix.lower()
                                if suffix == ".pig":
                                    inner_pig_count += 1
                                if suffix in {".bclara", ".blibclara"}:
                                    inner_clara_count += 1
                                if inner_sample.startswith(b"PVR\x03"):
                                    if inner_info.file_size > 256 * 1024 * 1024:
                                        inner_pvr.append({
                                            "path": inner_info.filename,
                                            "status": "skipped_size_limit",
                                            "bytes": inner_info.file_size,
                                        })
                                    else:
                                        try:
                                            with inner.open(inner_info) as source:
                                                texture_data = source.read()
                                            inner_pvr.append({
                                                "path": inner_info.filename,
                                                **inspect_pvr(
                                                    texture_data, inner_info.filename
                                                ),
                                            })
                                        except (TextureFormatError, ValueError) as exc:
                                            inner_pvr.append({
                                                "path": inner_info.filename,
                                                "status": "parse_failed",
                                                "error": str(exc),
                                            })
                                inner_largest.append({
                                    "path": inner_info.filename,
                                    "bytes": inner_info.file_size,
                                    "sha256": inner_full_hash,
                                    "magic": inner_matches,
                                    "sample_entropy": inner_entropy_value,
                                    "first_1mb_entropy": entropy(first_megabyte),
                                    "signatures_first_1mb": inner_first_megabyte_signatures,
                                    "sample_strings": strings_from_sample(
                                        first_megabyte, limit=30
                                    ),
                                    "sample_file": str(
                                        sample_path.relative_to(output)
                                    ),
                                })
                            inner_summary = {
                                "status": "parsed",
                                "entry_count": len(inner_infos),
                                "expanded_bytes": inner_total_bytes,
                                "extension_counts": dict(sorted(inner_extensions.items())),
                                "compression_methods": dict(sorted(inner_methods.items())),
                                "magic_counts": dict(sorted(inner_magic.items())),
                                "entropy_bins": dict(sorted(inner_entropy.items())),
                                "pig_file_count": inner_pig_count,
                                "clara_file_count": inner_clara_count,
                                "pvr_magic_count": len(inner_pvr),
                                "largest_entries": sorted(
                                    inner_largest,
                                    key=lambda item: item["bytes"],
                                    reverse=True,
                                )[:40],
                                "pvr_textures": inner_pvr[:200],
                            }
                        pack_detail["inner_archive"] = inner_summary
                        if inner_infos:
                            try:
                                game_report = inspect_game_data(pack_path)
                                known_inner_extensions = {
                                    ".pig", ".bclara", ".blibclara", ".shapedef",
                                    ".sbsbin", ".mpc", ".ogg", ".pvr",
                                }
                                if not any(
                                    extension in known_inner_extensions
                                    for extension in inner_extensions
                                ):
                                    game_report["engine_assessment"]["interpretation"] = (
                                        "No recognized extension-based payloads were "
                                        "detected inside this pack."
                                    )
                                write_json(
                                    output / "so-pack-game-data-inspection.json",
                                    game_report,
                                )
                                pack_detail["inner_game_data"] = {
                                    "status": "parsed",
                                    "track_count": len(game_report.get("levels", [])),
                                    "vehicle_model_count": game_report.get(
                                        "vehicle_model_count", 0
                                    ),
                                    "report": "so-pack-game-data-inspection.json",
                                }
                            except (
                                GameDataInspectionError,
                                OSError,
                                ValueError,
                                RuntimeError,
                            ) as exc:
                                pack_detail["inner_game_data"] = {
                                    "status": "failed",
                                    "error": str(exc),
                                }
                        if inner_pig_count:
                            try:
                                pig_report = inspect_pig_geometry_archive(pack_path)
                                write_json(
                                    output / "so-pack-pig-geometry.json", pig_report
                                )
                                pack_detail["inner_pig_geometry"] = {
                                    "status": "parsed",
                                    "total_objects": pig_report.get("total_objects"),
                                    "total_meshes": pig_report.get("total_meshes"),
                                    "total_vertices": pig_report.get("total_vertices"),
                                    "total_indices": pig_report.get("total_indices"),
                                    "report": "so-pack-pig-geometry.json",
                                }
                            except (
                                PigFormatError,
                                OSError,
                                ValueError,
                                RuntimeError,
                            ) as exc:
                                pack_detail["inner_pig_geometry"] = {
                                    "status": "failed",
                                    "error": str(exc),
                                }
                        if inner_clara_count:
                            try:
                                clara_report = inspect_clara_archive(pack_path)
                                write_json(
                                    output / "so-pack-clara-inspection.json",
                                    clara_report,
                                )
                                pack_detail["inner_clara"] = {
                                    "status": "parsed",
                                    "entity_count": clara_report.get(
                                        "blibclara", {}
                                    ).get("entity_count"),
                                    "report": "so-pack-clara-inspection.json",
                                }
                            except (
                                ClaraInspectionError,
                                OSError,
                                ValueError,
                                RuntimeError,
                            ) as exc:
                                pack_detail["inner_clara"] = {
                                    "status": "failed",
                                    "error": str(exc),
                                }
                    except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
                        pack_detail["inner_archive"] = {
                            "status": "not_a_readable_zip",
                            "error": str(exc),
                        }
                    finally:
                        pack_path.unlink(missing_ok=True)
                    pack_details.append(pack_detail)

    group_candidates = collections.defaultdict(list)
    for size, apk, info, candidate in all_samples:
        parts = pathlib.PurePosixPath(candidate["path"]).parts
        group = parts[1] if len(parts) > 1 else "root"
        if group not in ("so", "obb"):
            group_candidates[group].append((size, apk, info, candidate))

    asset_group_samples = []
    for group, candidates in sorted(group_candidates.items()):
        sample_dir = output / "asset-group-samples" / group
        sample_dir.mkdir(parents=True, exist_ok=True)
        for _size, apk, info, candidate in sorted(
            candidates, key=lambda item: item[0], reverse=True
        )[:8]:
            with zipfile.ZipFile(apk) as archive:
                with archive.open(info) as stream:
                    sample = stream.read(1024 * 1024)
            digest_name = hashlib.sha256(info.filename.encode("utf-8")).hexdigest()[:16]
            sample_path = sample_dir / f"{digest_name}.first-1mb.bin"
            sample_path.write_bytes(sample)
            asset_group_samples.append({
                **candidate,
                "sample_file": sample_path.relative_to(output).as_posix(),
                "sampled_bytes": len(sample),
                "sample_1mb_entropy": entropy(sample),
                "signatures_first_1mb": signatures_at_offsets(sample, scan_limit=1024 * 1024),
                "sample_strings": strings_from_sample(sample, limit=40),
            })

    for row in groups.values():
        row["compression_methods"] = dict(row["compression_methods"])
        row["magic_counts"] = dict(row["magic_counts"])
        row["entropy_bins"] = dict(row["entropy_bins"])
        row["largest_files"] = sorted(
            row["largest_files"], key=lambda item: item["bytes"], reverse=True
        )[:15]

    sample_report = []
    for _size, apk, info, candidate in sorted(
        all_samples, key=lambda item: item[0], reverse=True
    )[:120]:
        with zipfile.ZipFile(apk) as archive:
            with archive.open(info) as stream:
                sample = stream.read(65536)
        sample_report.append({
            **candidate,
            "sample_64kb_entropy": entropy(sample),
            "sample_strings": strings_from_sample(sample, limit=12),
        })

    result = {
        "status": "completed",
        "non_execution": True,
        "split_count": len(apk_files),
        "asset_file_count": total_asset_files,
        "asset_expanded_bytes": total_asset_bytes,
        "asset_groups": groups,
        "top_120_asset_samples": sample_report,
        "asset_group_sample_count": len(asset_group_samples),
        "asset_group_samples": asset_group_samples,
        "pack_files": pack_details,
        "limitations": [
            (
                "Magic-byte and entropy checks are fingerprints, not proof of "
                "encryption or proprietary format."
            ),
            (
                "Only samples were read for most files; complete decoding requires "
                "a matching format specification or parser."
            ),
            "No runtime behavior was observed."
        ],
    }
    (output / "opaque-asset-pack-audit.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    markdown = [
        "# Asphalt Legends opaque asset payload audit",
        "",
        f"- Split APKs: {len(apk_files)}",
        f"- Asset files: {total_asset_files:,}",
        f"- Expanded asset bytes: {total_asset_bytes:,}",
        "",
        "## Asset groups",
        "",
        "| Group | Files | Bytes | Extensionless | Hashed names |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, row in sorted(groups.items(), key=lambda item: item[1]["total_bytes"], reverse=True):
        markdown.append(
            f"| {name} | {row['file_count']:,} | {row['total_bytes']:,} | "
            f"{row['extensionless_count']:,} | {row['hashed_filename_count']:,} |"
        )
    markdown.extend(["", "## Representative 1 MiB samples by asset group", ""])
    markdown.append(f"- Samples saved: {len(asset_group_samples)}")
    for sample in asset_group_samples:
        markdown.append(
            f"- {sample['split']} | {sample['path']} | {sample['bytes']:,} bytes | "
            f"sample {sample['sample_file']} | signatures {json.dumps(sample['signatures_first_1mb'])}"
        )
        if sample.get("sample_strings"):
            markdown.append("  strings: " + " ; ".join(sample["sample_strings"][:12]))
    markdown.extend(["", "## Pack containers", ""])
    if not pack_details:
        markdown.append("No .pack files were present.")
    for pack in pack_details:
        markdown.extend([
            f"### {pack['path']}",
            f"- Size: {pack['bytes']:,} bytes",
            f"- SHA-256: {pack['sha256']}",
            f"- Sample entropy: {pack['first_1mb_entropy']}",
            f"- Header: {pack['first_256_bytes_hex'][:128]}",
            f"- Signature scan: {json.dumps(pack['signatures_in_first_4kb'])}",
            f"- Interpretation: {pack['interpretation']}",
        ])
        inner = pack.get("inner_archive", {})
        if inner.get("status") == "parsed":
            markdown.extend([
                f"- Inner ZIP entries: {inner['entry_count']:,}",
                f"- Inner expanded bytes: {inner['expanded_bytes']:,}",
                f"- Inner extensions: {json.dumps(inner['extension_counts'], sort_keys=True)}",
                f"- Inner magic signatures: {json.dumps(inner['magic_counts'], sort_keys=True)}",
                (
                    f"- PIG / Clara / PVR candidates: {inner['pig_file_count']} / "
                    f"{inner['clara_file_count']} / {inner['pvr_magic_count']}"
                ),
                "- Inner entry fingerprints:",
            ])
            for entry in inner.get("largest_entries", []):
                markdown.append(
                    f"  - {entry['path']} | {entry['bytes']:,} bytes | "
                    f"SHA-256 {entry['sha256']} | entropy {entry['first_1mb_entropy']} | "
                    f"signatures {json.dumps(entry['signatures_first_1mb'])}"
                )
                if entry.get("sample_strings"):
                    markdown.append(
                        "    strings: " + " ; ".join(entry["sample_strings"][:8])
                    )
            markdown.append("")
        if pack.get("inner_game_data"):
            markdown.append(
                f"- Inner game-data parser: {json.dumps(pack['inner_game_data'], sort_keys=True)}"
            )
        if pack.get("inner_pig_geometry"):
            markdown.append(
                "- Inner PIG geometry parser: "
                + json.dumps(pack["inner_pig_geometry"], sort_keys=True)
            )
        if pack.get("inner_clara"):
            markdown.append(
                f"- Inner Clara parser: {json.dumps(pack['inner_clara'], sort_keys=True)}"
            )
        markdown.append("")
    (output / "opaque-asset-pack-audit.md").write_text(
        "\n".join(markdown) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "asset_file_count": total_asset_files,
        "asset_expanded_bytes": total_asset_bytes,
        "groups": {
            name: {
                "files": row["file_count"],
                "bytes": row["total_bytes"],
                "magic_counts": row["magic_counts"],
                "entropy_bins": row["entropy_bins"],
            }
            for name, row in groups.items()
        },
        "pack_files": [
            {
                "path": item["path"],
                "bytes": item["bytes"],
                "sha256": item["sha256"],
                "first_1mb_entropy": item["first_1mb_entropy"],
                "signatures": item["signatures_in_first_4kb"],
                "sample_strings": item["sample_strings"],
            }
            for item in pack_details
        ],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
