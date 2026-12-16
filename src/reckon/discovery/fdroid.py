"""Official F-Droid catalogue discovery with signed-index verification."""
from __future__ import annotations

import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from fdroidserver import common as fdroid_common
from fdroidserver import index as fdroid_index

REPO_URL = "https://f-droid.org/repo/"
# F-Droid publishes this SHA-256 as the official repository/index signing key.
FDROID_REPO_KEY_SHA256 = "43238d512c1e5eb2d6569f4a3afbf5523418b82e0a3ed1552770abb9a9c9ccab"
MAX_INDEX_BYTES = 100 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class PackageCandidate:
    package_id: str
    name: str
    version_name: str
    version_code: int
    apk_name: str
    apk_url: str
    sha256: str
    source_id: str = "fdroid-official"
    source_url: str = REPO_URL
    metadata_signature_verified: bool = True

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def _download_index(session: requests.Session) -> Path:
    response = session.get(urljoin(REPO_URL, "index-v1.jar"), timeout=(10, 45), stream=True)
    response.raise_for_status()
    temp = tempfile.NamedTemporaryFile(prefix="reckon-fdroid-", suffix=".jar", delete=False)
    size = 0
    try:
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if not chunk:
                continue
            size += len(chunk)
            if size > MAX_INDEX_BYTES:
                raise ValueError("F-Droid index exceeds 100 MiB limit")
            temp.write(chunk)
        temp.close()
        return Path(temp.name)
    except Exception:
        temp.close()
        Path(temp.name).unlink(missing_ok=True)
        raise


def discover(query: str | None = None, limit: int = 200) -> list[PackageCandidate]:
    """Read the official catalogue after verifying its pinned legacy JAR signature."""
    if limit < 1 or limit > 5000:
        raise ValueError("limit must be between 1 and 5000")
    with requests.Session() as session:
        session.headers.update(
            {"User-Agent": "Reckon/0.2 (+https://github.com/Fauxfrenzy82/reckon)"}
        )
        archive = _download_index(session)
    try:
        # fdroidserver's verifier expects its command configuration to be initialized.
        fdroid_common.read_config()
        if not fdroid_common.set_command_in_config("jarsigner"):
            raise RuntimeError("Java jarsigner is required to verify the F-Droid index")
        # F-Droid index-v1 uses a legacy SHA-1 JAR signature. The dedicated verifier
        # permits that algorithm while still checking the signature and pinned key.
        index_data, _public_key, signer_fingerprint = fdroid_index.get_index_from_jar(
            str(archive),
            fingerprint=FDROID_REPO_KEY_SHA256,
            allow_deprecated=True,
        )
    finally:
        archive.unlink(missing_ok=True)

    normalized_fingerprint = "".join(
        char for char in str(signer_fingerprint).lower() if char in "0123456789abcdef"
    )
    if normalized_fingerprint != FDROID_REPO_KEY_SHA256:
        raise ValueError("F-Droid index signer fingerprint did not match the pinned key")

    apps = {app.get("packageName"): app for app in index_data.get("apps", [])}
    packages = index_data.get("packages", {})
    found: list[PackageCandidate] = []
    needle = (query or "").casefold()
    for package_id, versions in packages.items():
        app = apps.get(package_id, {})
        name = str(app.get("name", package_id))
        if needle and needle not in f"{package_id} {name}".casefold():
            continue
        for item in versions:
            apk_name = str(item.get("apkName", ""))
            digest = str(item.get("hash", "")).lower()
            if not apk_name or "/" in apk_name or "\\" in apk_name:
                continue
            if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
                continue
            apk_url = urljoin(REPO_URL, apk_name)
            parsed = urlparse(apk_url)
            if parsed.scheme != "https" or parsed.hostname != "f-droid.org":
                continue
            found.append(
                PackageCandidate(
                    package_id=package_id,
                    name=name,
                    version_name=str(item.get("versionName", "")),
                    version_code=int(item.get("versionCode", 0)),
                    apk_name=apk_name,
                    apk_url=apk_url,
                    sha256=digest,
                )
            )
    found.sort(key=lambda candidate: (candidate.package_id, -candidate.version_code))
    return found[:limit]
