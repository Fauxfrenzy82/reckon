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
import zipfile
from typing import Any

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


def signatures_at_offsets(data: bytes) -> list[dict[str, Any]]:
    found = []
    for label, magic in MAGICS:
        offset = data.find(magic, 0, min(len(data), 4096))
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
                    pack_details.append({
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
            "",
        ])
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
