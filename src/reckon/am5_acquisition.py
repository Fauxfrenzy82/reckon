"""Multi-route public archive acquisition for pinned Asphalt Nitro 1.8.0a.

AM5 is attempted first. If its public SharePoint link is unavailable, APK.GOLD's
normal Start Download flow is resolved and its short-lived direct URL is followed.
No access controls are bypassed. Every candidate must match the independently
reported MD5 before it is retained.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse

import requests

AM5_PAGE = "https://am5.com/apk/Asphalt-Nitro/com.gameloft.android.ANMP.GloftAGHM/4073"
AM5_DOWNLOAD_PAGE = "https://am5.com/download/Asphalt-Nitro/com.gameloft.android.ANMP.GloftAGHM/4073/apk/0"
APKGOLD_PAGE = "https://apk.gold/download?file_id=2973728/asphalt-nitro"
PACKAGE_ID = "com.gameloft.android.ANMP.GloftAGHM"
VERSION_NAME = "1.8.0a"
VERSION_CODE = 18001
EXPECTED_MD5 = "afdf384f7f4d7b36dc85ea689c20bc29"
EXPECTED_SIZE = 83_734_337
EXPECTED_SIGNER_SHA1 = "ebb8a6588f7289488f8d30d11dc020bc8d4cfb0c"
MAX_BYTES = 256 * 1024 * 1024
UA = "Mozilla/5.0 (compatible; Reckon-Research/0.6; +https://github.com/Fauxfrenzy82/reckon)"


def _host_allowed(url: str, source: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https":
        return False
    if source == "AM5":
        return host == "sharepoint.com" or host.endswith(".sharepoint.com")
    if source == "APK.GOLD":
        return host == "apkgold-vn.com" or host.endswith(".apkgold-vn.com")
    return False


def _page(session: requests.Session, url: str) -> str:
    response = session.get(url, timeout=(10, 35), headers={"User-Agent": UA})
    response.raise_for_status()
    return html.unescape(response.text)


def _resolve_am5(session: requests.Session) -> str:
    detail = _page(session, AM5_PAGE)
    if PACKAGE_ID not in detail or VERSION_NAME not in detail or "18001" not in detail:
        raise ValueError("AM5 metadata no longer confirms the pinned package/version")
    download_page = _page(session, AM5_DOWNLOAD_PAGE)
    links = re.findall(r"""href=["']([^"']+)["']""", download_page, re.I)
    candidate = next(
        (
            urljoin(AM5_DOWNLOAD_PAGE, link)
            for link in links
            if "microsingle-my.sharepoint.com" in link.lower()
            and "/_layouts/15/download.aspx?share=" in link.lower()
        ),
        None,
    )
    if not candidate or not _host_allowed(candidate, "AM5"):
        raise ValueError("AM5 did not expose its expected public SharePoint download link")
    return candidate


def _resolve_apkgold(session: requests.Session) -> str:
    page = _page(session, APKGOLD_PAGE)
    required = (PACKAGE_ID, VERSION_NAME, EXPECTED_MD5)
    if not all(value.lower() in page.lower() for value in required):
        raise ValueError("APK.GOLD page metadata does not match the pinned Nitro artifact")
    links = re.findall(r"""href=["']([^"']*/go/\?b=[^"']+)["']""", page, re.I)
    if not links:
        raise ValueError("APK.GOLD did not expose its normal Start Download redirect")
    go_url = urljoin(APKGOLD_PAGE, links[0])
    token = parse_qs(urlparse(go_url).query).get("b", [None])[0]
    if not token:
        raise ValueError("APK.GOLD Start Download link has no encoded target")
    padded = token + "=" * (-len(token) % 4)
    try:
        direct_url = base64.urlsafe_b64decode(padded).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("APK.GOLD download target could not be decoded") from exc
    if not _host_allowed(direct_url, "APK.GOLD"):
        raise ValueError("APK.GOLD target is not on its expected HTTPS download host")
    return direct_url


def _download(
    session: requests.Session,
    url: str,
    source: str,
    target: Path,
    timeout: int,
) -> dict[str, object]:
    fd, temp_name = tempfile.mkstemp(prefix=".reckon-nitro-", suffix=".part", dir=target.parent)
    sha256 = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    total = 0
    try:
        with os.fdopen(fd, "wb") as stream:
            with session.get(
                url,
                stream=True,
                timeout=(10, timeout),
                allow_redirects=True,
                headers={
                    "User-Agent": UA,
                    "Referer": APKGOLD_PAGE if source == "APK.GOLD" else AM5_DOWNLOAD_PAGE,
                },
            ) as response:
                response.raise_for_status()
                chain = [item.url for item in response.history] + [response.url]
                if any(not _host_allowed(item, source) for item in chain):
                    raise ValueError(f"{source} redirect chain left its approved download host")
                declared = response.headers.get("Content-Length")
                if declared and int(declared) > MAX_BYTES:
                    raise ValueError("APK exceeds the 256 MiB safety ceiling")
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > MAX_BYTES:
                        raise ValueError("APK exceeded the 256 MiB safety ceiling")
                    sha256.update(chunk)
                    md5.update(chunk)
                    stream.write(chunk)
        if total != EXPECTED_SIZE:
            raise ValueError(f"APK size mismatch: expected {EXPECTED_SIZE}, received {total}")
        with Path(temp_name).open("rb") as stream:
            if stream.read(4) != b"PK\x03\x04":
                raise ValueError("Downloaded response is not a ZIP-based APK")
        actual_md5 = md5.hexdigest()
        if actual_md5 != EXPECTED_MD5:
            raise ValueError(f"APK MD5 mismatch: expected {EXPECTED_MD5}, received {actual_md5}")
        os.replace(temp_name, target)
        return {
            "source": source,
            "download_url_host": urlparse(response.url).hostname,
            "path": str(target),
            "size_bytes": total,
            "md5": actual_md5,
            "sha256": sha256.hexdigest(),
            "source_md5_verified": True,
        }
    except Exception:
        Path(temp_name).unlink(missing_ok=True)
        raise


def acquire_asphalt_nitro_am5(output_dir: Path, timeout: int = 120) -> dict[str, object]:
    """Acquire the pinned 1.8.0a APK through public archive flows with strict hash checks."""
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / "asphalt-nitro-1.8.0a-18001.apk"
    failures: dict[str, str] = {}
    with requests.Session() as session:
        session.headers.update({"User-Agent": UA})
        for source, resolver in (("AM5", _resolve_am5), ("APK.GOLD", _resolve_apkgold)):
            try:
                url = resolver(session)
                acquired = _download(session, url, source, target, timeout)
                report: dict[str, object] = {
                    **acquired,
                    "source_page": AM5_PAGE if source == "AM5" else APKGOLD_PAGE,
                    "package_id_expected": PACKAGE_ID,
                    "version_name_expected": VERSION_NAME,
                    "version_code_expected": VERSION_CODE,
                    "reported_signer_sha1": EXPECTED_SIGNER_SHA1,
                    "status": "downloaded_hash_verified_signature_pending",
                    "signature_verified": False,
                    "source_failures": failures,
                    "verification_required": [
                        "parse AndroidManifest.xml and confirm package/version",
                        "run apksigner verify --print-certs",
                        "compare signer certificate SHA-1 with the reported Gameloft certificate",
                        "inspect whether game data is delivered separately",
                    ],
                }
                (output_dir / "acquisition.json").write_text(
                    json.dumps(report, indent=2), encoding="utf-8"
                )
                return report
            except Exception as exc:
                failures[source] = f"{type(exc).__name__}: {exc}"
    raise RuntimeError(
        "All public acquisition routes failed: "
        + "; ".join(f"{source}: {error}" for source, error in failures.items())
    )
