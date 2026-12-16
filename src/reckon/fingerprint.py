"""Content hashing and basic artifact identification."""

from __future__ import annotations

import hashlib
from pathlib import Path

from .models import ArtifactKind


CHUNK_SIZE = 1024 * 1024


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def identify_kind(path: Path) -> ArtifactKind:
    suffix = path.suffix.lower()
    return {
        ".apk": ArtifactKind.APK,
        ".aab": ArtifactKind.AAB,
        ".xapk": ArtifactKind.XAPK,
        ".apkm": ArtifactKind.APKM,
    }.get(suffix, ArtifactKind.UNKNOWN)
