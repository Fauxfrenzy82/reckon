"""Public APK source adapters for metadata discovery and safe Packrat acquisition.

APKCombo and APKMirror are treated as untrusted archive metadata. Packrat is an
optional external CLI adapter; it never stores credentials in Reckon.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

import requests

UA = "Reckon-Research/0.5 (+https://github.com/Fauxfrenzy82/reckon)"
APKCOMBO_BASE = "https://apkcombo.com"


@dataclass(frozen=True, slots=True)
class RemoteCandidate:
    source_id: str
    package_id: str
    title: str
    page_url: str
    version: str | None = None
    version_code: int | None = None
    reported_size: str | None = None
    reported_sha256: str | None = None
    publisher: str | None = None
    trust: str = "third_party_metadata_unverified"

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def discover_apkcombo(package_id: str, slug: str | None = None) -> list[RemoteCandidate]:
    """Read the exact-package APKCombo page; never use a similarly named app."""
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", package_id):
        raise ValueError("Invalid Android package ID")
    path = f"/{slug or package_id.rsplit('.', 1)[-1].lower()}/{package_id}/"
    url = APKCOMBO_BASE + path
    response = requests.get(url, timeout=(10, 25), headers={"User-Agent": UA})
    if response.status_code in {403, 429, 503}:
        raise RuntimeError(f"APKCombo declined automated access (HTTP {response.status_code})")
    response.raise_for_status()
    html = response.text
    final_url = getattr(response, "url", url)
    if not final_url.startswith(APKCOMBO_BASE + "/"):
        raise ValueError("APKCombo redirected outside its public site")
    # Extract only metadata visible on the exact package page.
    page_package = re.search(r'"(?:packageName|package_name|appId)"\s*:\s*"([^"]+)"', html)
    if page_package and page_package.group(1) != package_id:
        raise ValueError("APKCombo page package ID does not match requested package")
    if not page_package and package_id not in html:
        raise ValueError("APKCombo page does not independently expose the requested package ID")
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    title = re.sub(r"\s+", " ", title_match.group(1)).strip() if title_match else package_id
    version_match = re.search(r'"versionName"\s*:\s*"([^"]+)"', html)
    sha_match = re.search(r'"sha256"\s*:\s*"([a-fA-F0-9]{64})"', html)
    return [RemoteCandidate(
        "apkcombo", package_id, title, url,
        version=version_match.group(1) if version_match else None,
        reported_sha256=sha_match.group(1).lower() if sha_match else None,
        trust="third_party_metadata_unverified",
    )]


def acquire_packrat(
    package_id: str, output_dir: Path, packrat: str = "packrat",
    timeout: int = 1800,
) -> dict[str, object]:
    """Run Packrat's documented free-app download command into an isolated archive."""
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", package_id):
        raise ValueError("Invalid Android package ID")
    executable = shutil.which(packrat)
    if not executable:
        raise RuntimeError("Packrat CLI not installed; install the reviewed Packrat project first")
    output_dir.mkdir(parents=True, exist_ok=True)
    cmd = [executable, "get", package_id, "--archive", str(output_dir)]
    completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    if completed.returncode:
        detail = (completed.stderr or completed.stdout)[-2000:]
        raise RuntimeError(f"Packrat failed ({completed.returncode}): {detail}")
    package_root = output_dir / "apps" / package_id
    files = sorted(
        p for p in package_root.rglob("*")
        if p.is_file() and p.suffix.lower() in {".apk", ".xapk", ".apkm", ".apks", ".obb"}
    ) if package_root.exists() else []
    if not files:
        raise RuntimeError("Packrat completed but no package artifacts were found")
    artifacts = []
    for path in files:
        hasher = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                hasher.update(chunk)
        artifacts.append({
            "path": str(path),
            "size": path.stat().st_size,
            "sha256": hasher.hexdigest(),
        })
    report = {
        "source": "packrat",
        "package_id": package_id,
        "status": "downloaded_unverified",
        "artifacts": artifacts,
        "stdout_tail": completed.stdout[-2000:],
    }
    (output_dir / "packrat-acquisition.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    return report
