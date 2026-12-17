"""AM5 public archive acquisition for a pinned Asphalt Nitro release.

The provider's public page exposes a normal SharePoint download link. Reckon follows
only HTTPS SharePoint redirects, streams to disk, hashes bytes, and leaves the
artifact unverified until Android package/signature inspection is performed.
"""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import requests

AM5_PAGE = "https://am5.com/apk/Asphalt-Nitro/com.gameloft.android.ANMP.GloftAGHM/4073"
PACKAGE_ID = "com.gameloft.android.ANMP.GloftAGHM"
VERSION_NAME = "1.8.0a"
VERSION_CODE = 18001
MAX_BYTES = 256 * 1024 * 1024
EXPECTED_MD5 = "afdf384f7f4d7b36dc85ea689c20bc29"
ALLOWED_HOST_SUFFIX = ".sharepoint.com"
UA = "Reckon-Research/0.5 (+https://github.com/Fauxfrenzy82/reckon)"


def _is_sharepoint(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (
        host == "sharepoint.com" or host.endswith(ALLOWED_HOST_SUFFIX)
    )


def acquire_asphalt_nitro_am5(output_dir: Path, timeout: int = 120) -> dict[str, object]:
    """Download the public AM5 listing's Nitro 1.8.0a APK without bypassing controls."""
    output_dir.mkdir(parents=True, exist_ok=True)
    page = requests.get(AM5_PAGE, timeout=(10, 30), headers={"User-Agent": UA})
    page.raise_for_status()
    html = page.text
    expected = (
        PACKAGE_ID in html and VERSION_NAME in html and
        re.search(r"18001", html) is not None
    )
    if not expected:
        raise ValueError("AM5 page no longer confirms the pinned Nitro package/version")

    links = re.findall(r"""href=["']([^"']+)["']""", html, re.I)
    download_url = next(
        (requests.compat.urljoin(AM5_PAGE, link) for link in links
         if "sharepoint.com" in link.lower() and "download.aspx" in link.lower()),
        None,
    )
    if not download_url or not _is_sharepoint(download_url):
        raise ValueError("AM5 did not expose an approved public SharePoint download link")

    target = output_dir / "asphalt-nitro-1.8.0a-18001.apk"
    fd, temp_name = tempfile.mkstemp(prefix=".reckon-nitro-", suffix=".part", dir=output_dir)
    digest = hashlib.sha256()
    md5_digest = hashlib.md5(usedforsecurity=False)
    total = 0
    try:
        import os
        with os.fdopen(fd, "wb") as stream:
            with requests.get(
                download_url, stream=True, timeout=(10, timeout), allow_redirects=True,
                headers={"User-Agent": UA},
            ) as response:
                response.raise_for_status()
                if any(not _is_sharepoint(item.url) for item in response.history):
                    raise ValueError("Download redirect chain left approved SharePoint hosts")
                if not _is_sharepoint(response.url):
                    raise ValueError("Download redirected outside approved SharePoint hosts")
                final_download_host = urlparse(response.url).hostname
                declared = response.headers.get("Content-Length")
                if declared and int(declared) > MAX_BYTES:
                    raise ValueError("APK exceeds the 256 MiB safety ceiling")
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > MAX_BYTES:
                        raise ValueError("APK exceeded the 256 MiB safety ceiling")
                    digest.update(chunk)
                    md5_digest.update(chunk)
                    stream.write(chunk)
        if total < 1024 * 1024:
            raise ValueError("Downloaded response is too small to be the expected APK")
        with Path(temp_name).open("rb") as downloaded:
            if downloaded.read(4) != b"PK\\x03\\x04":
                raise ValueError("Downloaded response is not a ZIP-based APK")
        actual_md5 = md5_digest.hexdigest()
        if actual_md5 != EXPECTED_MD5:
            raise ValueError(
                f"Downloaded APK MD5 mismatch: expected {EXPECTED_MD5}, got {actual_md5}"
            )
        os.replace(temp_name, target)
    except Exception:
        Path(temp_name).unlink(missing_ok=True)
        raise

    report = {
        "source": "AM5 public archive",
        "source_page": AM5_PAGE,
        "download_url_host": final_download_host,
        "package_id_expected": PACKAGE_ID,
        "version_name_expected": VERSION_NAME,
        "version_code_expected": VERSION_CODE,
        "path": str(target),
        "size_bytes": total,
        "sha256": digest.hexdigest(),
        "md5": actual_md5,
        "source_md5_verified": True,
        "status": "downloaded_unverified",
        "verification_required": [
            "parse AndroidManifest.xml and confirm package/version",
            "run apksigner verify --print-certs",
            "compare signer certificate with independent Gameloft evidence",
            "inspect whether game data is delivered separately",
        ],
    }
    (output_dir / "acquisition.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
