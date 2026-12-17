"""Static inventory of Android delivery bundles and game-data archives.

Never executes or extracts members. Reports nested APKs, expansion files, native
libraries, DEX bytecode and likely game-engine asset containers.
"""
from __future__ import annotations

import hashlib
import zipfile
from pathlib import PurePosixPath
from typing import Any

MAX_ENTRIES = 250_000
MAX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024 * 1024
MAX_COMPRESSION_RATIO = 250
APK_SUFFIXES = {".apk"}
BUNDLE_SUFFIXES = {".xapk", ".apkm", ".apks", ".zip"}
DATA_SUFFIXES = {".obb"}
ENGINE_SUFFIXES = {".pak", ".bundle", ".assets", ".assetbundle", ".unity3d"}


class BundleInspectionError(ValueError):
    """Raised when a container is malformed or exceeds inspection limits."""


def _safe_name(name: str) -> bool:
    path = PurePosixPath(name)
    return not (path.is_absolute() or ".." in path.parts or "\\" in name)


def inspect_bundle(path: str, *, max_size_bytes: int = 20 * 1024**3) -> dict[str, Any]:
    """Inventory an APK bundle/OBB/asset ZIP without writing or executing members."""
    from pathlib import Path

    source = Path(path).expanduser().resolve(strict=True)
    if not source.is_file():
        raise BundleInspectionError("Input must be a regular file.")
    size = source.stat().st_size
    if size <= 0 or size > max_size_bytes:
        raise BundleInspectionError("File size is outside the configured limit.")
    suffix = source.suffix.lower()
    if suffix not in APK_SUFFIXES | BUNDLE_SUFFIXES | DATA_SUFFIXES:
        raise BundleInspectionError(f"Unsupported container extension: {suffix or '(none)'}")

    try:
        with zipfile.ZipFile(source) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ENTRIES:
                raise BundleInspectionError("Archive contains too many entries.")
            expanded = sum(i.file_size for i in infos)
            if expanded > MAX_UNCOMPRESSED_BYTES:
                raise BundleInspectionError("Archive exceeds expanded-size safety limit.")

            suspicious, apk_members, dex, native, engine, media = [], [], [], [], [], []
            manifests, metadata = [], []
            for info in infos:
                name = info.filename
                if not _safe_name(name):
                    suspicious.append(name)
                    continue
                lower = name.lower()
                member_suffix = PurePosixPath(lower).suffix
                if info.compress_size == 0 and info.file_size:
                    suspicious.append(name)
                elif (
                    info.compress_size
                    and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO
                ):
                    suspicious.append(name)
                if member_suffix == ".apk":
                    apk_members.append(name)
                if lower.endswith(".dex"):
                    dex.append(name)
                if lower.endswith(".so"):
                    native.append(name)
                if member_suffix in ENGINE_SUFFIXES:
                    engine.append(name)
                if member_suffix in {".obb", ".pak", ".bundle", ".assets"}:
                    media.append(name)
                if PurePosixPath(lower).name == "androidmanifest.xml":
                    manifests.append(name)
                if PurePosixPath(lower).name in {"manifest.json", "toc.pb", "metadata.json"}:
                    metadata.append(name)

            # Read only small JSON metadata files; never extract archive members.
            bundle_metadata = {}
            for name in metadata:
                info = archive.getinfo(name)
                if info.file_size <= 1_000_000 and name.lower().endswith(".json"):
                    try:
                        import json
                        bundle_metadata[name] = json.loads(archive.read(name).decode("utf-8"))
                    except (UnicodeDecodeError, ValueError, OSError):
                        bundle_metadata[name] = {"parse_error": True}

            digest = hashlib.sha256()
            with source.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)

            return {
                "file_name": source.name,
                "container_type": suffix.lstrip("."),
                "size_bytes": size,
                "sha256": digest.hexdigest(),
                "zip_valid": True,
                "entry_count": len(infos),
                "expanded_bytes": expanded,
                "apk_members": sorted(apk_members),
                "dex_members": sorted(dex),
                "native_libraries": sorted(native),
                "engine_asset_candidates": sorted(engine),
                "large_game_data_candidates": sorted(media),
                "android_manifest_members": sorted(manifests),
                "metadata": bundle_metadata,
                "suspicious_entries": sorted(set(suspicious)),
                "extraction_performed": False,
                "execution_performed": False,
                "notes": [
                    "Inventory only: nested APKs and assets were not extracted.",
                    "File extensions are leads, not proof of a particular game engine.",
                ],
            }
    except zipfile.BadZipFile as exc:
        raise BundleInspectionError("File is not a valid ZIP container.") from exc
