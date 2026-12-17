"""Official F-Droid main and archive catalogue discovery with signed-index verification."""
from __future__ import annotations

import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

REPOSITORIES = {
    "fdroid-official": {
        "url": "https://f-droid.org/repo/",
        "fingerprint": "43238d512c1e5eb2d6569f4a3afbf5523418b82e0a3ed1552770abb9a9c9ccab",
    },
    "fdroid-archive": {
        "url": "https://f-droid.org/archive/",
        "fingerprint": "43238d512c1e5eb2d6569f4a3afbf5523418b82e0a3ed1552770abb9a9c9ccab",
    },
    "izzyondroid": {
        "url": "https://apt.izzysoft.de/fdroid/repo/",
        "fingerprint": "3bf0d6abfeae2f401707b6d966be743bf0eee49c2561b9ba39073711f628937a",
    },
}
MAX_INDEX_BYTES = 256 * 1024 * 1024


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
    source_url: str = REPOSITORIES["fdroid-official"]["url"]
    metadata_signature_verified: bool = True

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def _download_index(session: requests.Session, repo_url: str) -> Path:
    response = session.get(
        urljoin(repo_url, "index-v1.jar"), timeout=(10, 45), stream=True
    )
    response.raise_for_status()
    temp = tempfile.NamedTemporaryFile(
        prefix="reckon-fdroid-", suffix=".jar", delete=False
    )
    size = 0
    try:
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if not chunk:
                continue
            size += len(chunk)
            if size > MAX_INDEX_BYTES:
                raise ValueError("F-Droid index exceeds 256 MiB limit")
            temp.write(chunk)
        temp.close()
        return Path(temp.name)
    except Exception:
        temp.close()
        Path(temp.name).unlink(missing_ok=True)
        raise
    finally:
        response.close()


def _read_verified_index(archive: Path, expected_fingerprint: str) -> dict:
    try:
        try:
            from fdroidserver import common as fdroid_common
            from fdroidserver import index as fdroid_index
        except ImportError as exc:
            raise RuntimeError(
                "F-Droid discovery requires the optional dependency; "
                "install reckon-apk-lab[discovery]"
            ) from exc
        fdroid_common.read_config()
        if not fdroid_common.set_command_in_config("jarsigner"):
            raise RuntimeError("Java jarsigner is required to verify the F-Droid index")
        index_data, _public_key, signer_fingerprint = fdroid_index.get_index_from_jar(
            str(archive),
            fingerprint=expected_fingerprint,
            allow_deprecated=True,
        )
    finally:
        archive.unlink(missing_ok=True)

    normalized = "".join(
        char for char in str(signer_fingerprint).lower()
        if char in "0123456789abcdef"
    )
    if normalized != expected_fingerprint:
        raise ValueError("F-Droid index signer fingerprint did not match the pinned key")
    return index_data


def _candidates_from_index(
    index_data: dict, source_id: str, repo_url: str, query: str
) -> list[PackageCandidate]:
    apps = {app.get("packageName"): app for app in index_data.get("apps", [])}
    found: list[PackageCandidate] = []
    for package_id, versions in index_data.get("packages", {}).items():
        app = apps.get(package_id, {})
        name = str(app.get("name", package_id))
        if query and query not in f"{package_id} {name}".casefold():
            continue
        for item in versions:
            apk_name = str(item.get("apkName", ""))
            digest = str(item.get("hash", "")).lower()
            if not apk_name or "/" in apk_name or "\\" in apk_name:
                continue
            if len(digest) != 64 or any(
                char not in "0123456789abcdef" for char in digest
            ):
                continue
            apk_url = urljoin(repo_url, apk_name)
            parsed = urlparse(apk_url)
            if parsed.scheme != "https" or parsed.hostname not in {
                "f-droid.org", "apt.izzysoft.de"
            }:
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
                    source_id=source_id,
                    source_url=repo_url,
                )
            )
    return found


def discover(
    query: str | None = None,
    limit: int = 200,
    include_archive: bool = True,
    include_izzy: bool = True,
    source_errors: dict[str, str] | None = None,
) -> list[PackageCandidate]:
    """Discover versions from independently pinned F-Droid and IzzyOnDroid signed indexes."""
    if limit < 1 or limit > 250000:
        raise ValueError("limit must be between 1 and 250000")
    needle = (query or "").casefold()
    errors = source_errors if source_errors is not None else {}
    source_items = list(REPOSITORIES.items())
    if not include_archive:
        source_items = [item for item in source_items if item[0] == "fdroid-official"]
    if not include_izzy:
        source_items = [item for item in source_items if item[0] != "izzyondroid"]

    all_candidates: list[PackageCandidate] = []
    successful_sources = 0
    with requests.Session() as session:
        session.headers.update(
            {"User-Agent": "Reckon/0.3 (+https://github.com/Fauxfrenzy82/reckon)"}
        )
        for source_id, source_config in source_items:
            repo_url = source_config["url"]
            try:
                archive = _download_index(session, repo_url)
                index_data = _read_verified_index(
                    archive, source_config["fingerprint"]
                )
                successful_sources += 1
                all_candidates.extend(
                    _candidates_from_index(index_data, source_id, repo_url, needle)
                )
            except Exception as exc:
                errors[source_id] = f"{type(exc).__name__}: {exc}"
                continue

    if not all_candidates and successful_sources == 0 and errors:
        details = "; ".join(
            f"{source}: {error}" for source, error in errors.items()
        )
        raise RuntimeError(f"All signed catalogue sources failed: {details}")

    # Main-repository candidates win ties; archived builds remain available as older versions.
    all_candidates.sort(
        key=lambda candidate: (
            candidate.package_id,
            -candidate.version_code,
            0 if candidate.source_id == "fdroid-official" else 1,
        )
    )
    deduplicated: dict[tuple[str, int, str], PackageCandidate] = {}
    for candidate in all_candidates:
        key = (candidate.package_id, candidate.version_code, candidate.sha256)
        deduplicated.setdefault(key, candidate)
    return list(deduplicated.values())[:limit]
