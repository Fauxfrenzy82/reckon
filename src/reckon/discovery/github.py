"""Public GitHub Releases discovery; metadata only, never an implicit trust anchor."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import re

import requests

API = "https://api.github.com"
APK_SUFFIXES = (".apk", ".apkm", ".xapk", ".apks")


@dataclass(frozen=True, slots=True)
class GitHubReleaseAsset:
    source_id: str
    repository: str
    package_hint: str
    release_tag: str
    release_url: str
    asset_name: str
    asset_url: str
    size_bytes: int
    sha256: str | None
    published_at: str | None
    prerelease: bool

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def discover_repository(
    owner: str, repository: str, limit: int = 100
) -> list[GitHubReleaseAsset]:
    """List APK-like assets from public releases in one known developer repository."""
    valid_component = r"[A-Za-z0-9_.-]+"
    if not re.fullmatch(valid_component, owner) or not re.fullmatch(
        valid_component, repository
    ):
        raise ValueError("GitHub owner and repository must be plain path components")
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    url = f"{API}/repos/{owner}/{repository}/releases?per_page={limit}"
    response = requests.get(
        url, timeout=(10, 30), headers={"Accept": "application/vnd.github+json",
        "User-Agent": "Reckon-Discovery/0.4"},
    )
    response.raise_for_status()
    results: list[GitHubReleaseAsset] = []
    for release in response.json():
        for asset in release.get("assets", []):
            name = str(asset.get("name", ""))
            if not name.lower().endswith(APK_SUFFIXES):
                continue
            digest = asset.get("digest")
            sha256 = None
            if isinstance(digest, str) and digest.startswith("sha256:"):
                sha256 = digest.removeprefix("sha256:")
            results.append(GitHubReleaseAsset(
                source_id="github-releases",
                repository=f"{owner}/{repository}",
                package_hint=f"{owner}/{repository}",
                release_tag=str(release.get("tag_name", "")),
                release_url=str(release.get("html_url", "")),
                asset_name=name,
                asset_url=str(asset.get("browser_download_url", "")),
                size_bytes=int(asset.get("size", 0)),
                sha256=sha256,
                published_at=release.get("published_at"),
                prerelease=bool(release.get("prerelease", False)),
            ))
    return results


def search_repositories(query: str, limit: int = 20) -> list[dict[str, str]]:
    """Find candidate Android source repositories; results require human/automated validation."""
    if not query.strip() or not 1 <= limit <= 100:
        raise ValueError("query must be non-empty and limit must be 1..100")
    response = requests.get(
        f"{API}/search/repositories",
        params={"q": f"{query} android in:name,description,readme", "per_page": limit},
        timeout=(10, 30),
        headers={"Accept": "application/vnd.github+json", "User-Agent": "Reckon-Discovery/0.4"},
    )
    response.raise_for_status()
    return [
        {
            "repository": item["full_name"],
            "url": item["html_url"],
            "description": item.get("description") or "",
        }
        for item in response.json().get("items", [])
    ]
