"""Safe, non-executing inspection of Android package containers."""

from __future__ import annotations

import uuid
import zipfile
from pathlib import Path, PurePosixPath

from .fingerprint import identify_kind, sha256_file
from .models import ArtifactRecord, InspectionReport, Provenance

MAX_ENTRIES = 100_000
MAX_UNCOMPRESSED_BYTES = 4 * 1024 * 1024 * 1024
MAX_COMPRESSION_RATIO = 250


class InspectionError(ValueError):
    """Raised when an artifact is not a supported, safe ZIP container."""


def inspect_apk(path: Path, provenance: Provenance, max_size_bytes: int) -> InspectionReport:
    path = path.expanduser().resolve(strict=True)
    if not path.is_file():
        raise InspectionError("Input must be a regular file.")
    size = path.stat().st_size
    if size <= 0 or size > max_size_bytes:
        raise InspectionError(f"Artifact size {size} bytes is outside the allowed range.")
    if identify_kind(path).value != "apk":
        raise InspectionError("This inspector currently accepts .apk files only.")

    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ENTRIES:
                raise InspectionError("Archive contains too many entries.")
            total = sum(info.file_size for info in infos)
            if total > MAX_UNCOMPRESSED_BYTES:
                raise InspectionError("Archive expands beyond the configured safety ceiling.")

            names = [info.filename for info in infos]
            suspicious: list[str] = []
            for info in infos:
                member = PurePosixPath(info.filename)
                if member.is_absolute() or ".." in member.parts or "\\" in info.filename:
                    suspicious.append(info.filename)
                if info.compress_size == 0 and info.file_size > 0:
                    suspicious.append(info.filename)
                elif (
                    info.compress_size
                    and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO
                ):
                    suspicious.append(info.filename)

            dex_files = sorted(
                name for name in names
                if name == "classes.dex" or (
                    name.startswith("classes") and name.endswith(".dex")
                )
            )
            native = sorted(
                name for name in names
                if name.startswith("lib/") and name.endswith(".so")
            )
            has_manifest = "AndroidManifest.xml" in names
            if not has_manifest:
                raise InspectionError(
                    "ZIP is missing AndroidManifest.xml; not recognized as an APK."
                )
            if suspicious:
                notes = [
                    "Potentially unsafe archive entries detected; do not extract automatically."
                ]
            else:
                notes = ["Static container inspection only; no APK code was executed."]
            record = ArtifactRecord(
                artifact_id=str(uuid.uuid4()),
                file_name=path.name,
                path=path,
                kind=identify_kind(path),
                size_bytes=size,
                sha256=sha256_file(path),
                provenance=provenance,
            )
            return InspectionReport(
                artifact=record,
                zip_valid=True,
                entries_count=len(infos),
                total_uncompressed_bytes=total,
                has_android_manifest=has_manifest,
                has_dex=bool(dex_files),
                dex_files=dex_files,
                native_libraries=native,
                resource_file_count=sum(
                    1 for name in names if name.startswith("res/") or name == "resources.arsc"
                ),
                suspicious_entries=sorted(set(suspicious)),
                notes=notes,
            )
    except zipfile.BadZipFile as exc:
        raise InspectionError("File is not a valid ZIP-based APK container.") from exc
