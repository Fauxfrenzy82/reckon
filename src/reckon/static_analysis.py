"""Evidence-preserving static inventory for APK files.

This module reads archive metadata only. It never executes app code and never
extracts archive members. Decompiled output is handled by separately sandboxed tools.
"""
from __future__ import annotations

import hashlib
import json
import struct
import zipfile
from collections import defaultdict
from pathlib import Path, PurePosixPath
from typing import Any

MAX_ENTRIES = 300_000
MAX_EXPANDED_BYTES = 8 * 1024**3
MAX_COMPRESSION_RATIO = 300
DEX_MAGIC = b"dex\n"
ELF_MAGIC = b"\x7fELF"

ENGINE_MARKERS = {
    "unity": ("/assets/bin/data/", ".assets", ".bundle", ".unity3d"),
    "unreal": (".pak", ".ucas", ".utoc", "global shader cache"),
    "cocos": (".cocos", "cocos2d", "libcocos2d"),
    "generic_native": ("/lib/", ".so"),
}


class StaticAnalysisError(ValueError):
    """Raised when an APK cannot be safely inventoried."""


def _elf_arch(data: bytes) -> str:
    if len(data) < 20 or data[:4] != ELF_MAGIC:
        return "unknown"
    endian = "<" if data[5] == 1 else ">" if data[5] == 2 else None
    if endian is None:
        return "unknown"
    machine = struct.unpack(f"{endian}H", data[18:20])[0]
    return {
        3: "x86",
        40: "arm",
        62: "x86_64",
        183: "arm64-v8a",
        243: "riscv",
    }.get(machine, f"elf-machine-{machine}")


def analyze_apk(path: str | Path) -> dict[str, Any]:
    """Inventory one APK and return a deterministic JSON-serializable report."""
    source = Path(path).expanduser().resolve(strict=True)
    if not source.is_file() or source.suffix.lower() != ".apk":
        raise StaticAnalysisError("Input must be an existing .apk file.")
    size = source.stat().st_size
    if size <= 0:
        raise StaticAnalysisError("APK is empty.")

    try:
        archive = zipfile.ZipFile(source)
    except (OSError, zipfile.BadZipFile) as exc:
        raise StaticAnalysisError("APK is not a readable ZIP archive.") from exc

    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise StaticAnalysisError("APK contains too many archive entries.")
        expanded = sum(item.file_size for item in infos)
        if expanded > MAX_EXPANDED_BYTES:
            raise StaticAnalysisError("APK expanded size exceeds the safety ceiling.")

        by_extension: dict[str, dict[str, int]] = defaultdict(
            lambda: {"count": 0, "compressed_bytes": 0, "expanded_bytes": 0}
        )
        dex_files, native_files, engine_candidates = [], [], []
        suspicious, top_files = [], []
        dex_versions, native_architectures = {}, set()
        total_compressed = 0

        for info in infos:
            name = info.filename
            normalized = PurePosixPath(name)
            if normalized.is_absolute() or ".." in normalized.parts or "\\" in name:
                suspicious.append({"name": name, "reason": "unsafe_archive_path"})
                continue

            lower = name.lower()
            ext = normalized.suffix.lower() or "[no-extension]"
            record = by_extension[ext]
            record["count"] += 1
            record["compressed_bytes"] += info.compress_size
            record["expanded_bytes"] += info.file_size
            total_compressed += info.compress_size

            if info.compress_size == 0 and info.file_size:
                suspicious.append({"name": name, "reason": "zero_compressed_size"})
            elif info.compress_size and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO:
                suspicious.append({"name": name, "reason": "extreme_compression_ratio"})

            if lower.endswith(".dex"):
                dex_files.append(name)
                if info.file_size >= 8:
                    with archive.open(name) as member:
                        header = member.read(8)
                    if header[:4] == DEX_MAGIC:
                        dex_versions[name] = header[4:7].decode("ascii", "replace")
                    else:
                        suspicious.append({"name": name, "reason": "invalid_dex_magic"})
            if lower.endswith(".so"):
                native_files.append(name)
                if info.file_size >= 20:
                    with archive.open(name) as member:
                        arch = _elf_arch(member.read(20))
                    native_architectures.add(arch)
                    if arch == "unknown":
                        suspicious.append({"name": name, "reason": "unrecognized_elf_header"})
            if (
                lower.startswith("assets/")
                or any(marker in lower for marker in (".pak", ".bundle", ".unity3d", ".assets"))
            ):
                engine_candidates.append(name)
            if info.file_size >= 1024 * 1024:
                top_files.append({
                    "name": name,
                    "compressed_bytes": info.compress_size,
                    "expanded_bytes": info.file_size,
                })

        nested_archives = []
        for info in infos:
            if not info.filename.lower().endswith(".zip") or info.file_size > 128 * 1024 * 1024:
                continue
            try:
                with archive.open(info) as nested_stream:
                    with zipfile.ZipFile(nested_stream) as nested:
                        nested_infos = nested.infolist()
                        nested_expanded = sum(item.file_size for item in nested_infos)
                        if (
                            len(nested_infos) > 100_000
                            or nested_expanded > 2 * 1024**3
                        ):
                            nested_archives.append({
                                "name": info.filename,
                                "valid_zip": True,
                                "entry_count": len(nested_infos),
                                "expanded_bytes": nested_expanded,
                                "inspection_limited": True,
                            })
                            continue
                        nested_extensions: dict[str, int] = defaultdict(int)
                        nested_largest = []
                        for item in nested_infos:
                            ext = PurePosixPath(item.filename).suffix.lower() or "[no-extension]"
                            nested_extensions[ext] += 1
                            if item.file_size >= 256 * 1024:
                                nested_largest.append({
                                    "name": item.filename,
                                    "expanded_bytes": item.file_size,
                                })
                        nested_archives.append({
                            "name": info.filename,
                            "valid_zip": True,
                            "entry_count": len(nested_infos),
                            "expanded_bytes": nested_expanded,
                            "extension_counts": dict(sorted(nested_extensions.items())),
                            "largest_entries": sorted(
                                nested_largest,
                                key=lambda item: item["expanded_bytes"],
                                reverse=True,
                            )[:50],
                            "member_names": [
                                item.filename for item in nested_infos[:5000]
                            ],
                            "inspection_limited": False,
                        })
            except (OSError, zipfile.BadZipFile, RuntimeError):
                nested_archives.append({
                    "name": info.filename,
                    "valid_zip": False,
                    "inspection_limited": True,
                })

        names = [item.filename.lower() for item in infos]
        engines = []
        if any(
            "/assets/bin/data/" in name or name.startswith("assets/bin/data/")
            for name in names
        ):
            engines.append("unity_candidate")
        if any(name.endswith((".pak", ".ucas", ".utoc")) for name in names):
            engines.append("unreal_candidate")
        if any("cocos2d" in name or "libcocos" in name for name in names):
            engines.append("cocos_candidate")
        if native_files and not engines:
            engines.append("native_engine_or_sdk_candidate")

        digest = hashlib.sha256()
        with source.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)

        return {
            "schema_version": 1,
            "analysis_type": "static_apk_inventory",
            "file_name": source.name,
            "size_bytes": size,
            "sha256": digest.hexdigest(),
            "zip_valid": True,
            "entry_count": len(infos),
            "expanded_bytes": expanded,
            "compression_ratio": round(expanded / max(total_compressed, 1), 3),
            "extension_summary": dict(sorted(by_extension.items())),
            "dex_files": sorted(dex_files),
            "dex_versions": dict(sorted(dex_versions.items())),
            "native_libraries": sorted(native_files),
            "native_architectures": sorted(native_architectures),
            "engine_hints": engines,
            "nested_archives": nested_archives,
            "engine_asset_candidates": sorted(engine_candidates)[:5000],
            "largest_entries": sorted(
                top_files, key=lambda item: item["expanded_bytes"], reverse=True
            )[:100],
            "suspicious_entries": suspicious[:1000],
            "extraction_performed": False,
            "execution_performed": False,
            "limitations": [
                "Engine hints are heuristic and require code/resource corroboration.",
                "This inventory does not decode AndroidManifest.xml or decompile DEX.",
                "Absence of an OBB does not rule out remote or separately delivered game data.",
            ],
        }


def write_report(apk: str | Path, output: str | Path) -> dict[str, Any]:
    report = analyze_apk(apk)
    destination = Path(output)
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / f"{report['sha256']}.static-analysis.json"
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    report["report_path"] = str(target)
    return report
