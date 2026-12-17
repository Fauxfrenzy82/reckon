"""Verified acquisition of APKs referenced by a signed source catalogue."""
from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import requests

from .discovery.fdroid import PackageCandidate

MAX_APK_BYTES = 2 * 1024 * 1024 * 1024
ALLOWED_HOSTS = {"f-droid.org", "apt.izzysoft.de"}


def acquire(candidate: PackageCandidate, output_dir: Path) -> dict[str, object]:
    if not candidate.metadata_signature_verified:
        raise ValueError("Refusing candidate without verified signed catalogue metadata")
    parsed = urlparse(candidate.apk_url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise ValueError("Download URL is outside the trusted F-Droid/IzzyOnDroid HTTPS hosts")
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"{candidate.package_id}_{candidate.version_code}.apk"
    fd, temp_name = tempfile.mkstemp(prefix=".reckon-", suffix=".part", dir=output_dir)
    digest = hashlib.sha256()
    total = 0
    try:
        with os.fdopen(fd, "wb") as stream, requests.get(
            candidate.apk_url, stream=True, timeout=(10, 60), allow_redirects=False,
            headers={"User-Agent": "Reckon/0.2"},
        ) as response:
            response.raise_for_status()
            declared = response.headers.get("Content-Length")
            if declared and int(declared) > MAX_APK_BYTES:
                raise ValueError("APK exceeds the 2 GiB size ceiling")
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > MAX_APK_BYTES:
                    raise ValueError("APK exceeded the 2 GiB size ceiling")
                digest.update(chunk)
                stream.write(chunk)
        actual = digest.hexdigest()
        if actual != candidate.sha256:
            raise ValueError("APK SHA-256 differs from the signed F-Droid index")
        os.replace(temp_name, target)
        return {
            "path": str(target), "sha256": actual, "size_bytes": total,
            "package_id": candidate.package_id, "version_code": candidate.version_code,
            "source": candidate.source_id, "metadata_signature_verified": True,
            "artifact_hash_verified": True,
        }
    except Exception:
        Path(temp_name).unlink(missing_ok=True)
        raise
