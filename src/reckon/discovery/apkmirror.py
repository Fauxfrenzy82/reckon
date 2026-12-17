"""Conservative APKMirror public catalogue discovery (listing metadata only)."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlparse

import requests

BASE = "https://www.apkmirror.com/"
ALLOWED_HOST = "www.apkmirror.com"


@dataclass(frozen=True, slots=True)
class ArchiveListing:
    source_id: str
    title: str
    listing_url: str
    discovery_query: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href:
            self.links.append((self._href, " ".join(" ".join(self._text).split())))
            self._href = None
            self._text = []


def discover(query: str, limit: int = 30) -> list[ArchiveListing]:
    """Find public release-page URLs. Does not follow download interstitials or fetch APK files."""
    if not query.strip() or not 1 <= limit <= 100:
        raise ValueError("query must be non-empty and limit must be 1..100")
    search_url = urljoin(
        BASE,
        f"?post_type=app_release&searchtype=apk&s={quote(query.strip())}",
    )
    response = requests.get(
        search_url, timeout=(10, 25), allow_redirects=False,
        headers={"User-Agent": "Reckon-Discovery/0.4 (+https://github.com/Fauxfrenzy82/reckon)"},
    )
    if response.status_code in {403, 429, 503}:
        raise RuntimeError(
            f"APKMirror declined automated catalogue access (HTTP {response.status_code}); "
            "use the listing URL manually."
        )
    response.raise_for_status()
    parser = _Links()
    parser.feed(response.text)
    found: dict[str, ArchiveListing] = {}
    for href, title in parser.links:
        absolute = urljoin(BASE, href)
        parsed = urlparse(absolute)
        if parsed.scheme != "https" or parsed.hostname != ALLOWED_HOST:
            continue
        if "/apk/" not in parsed.path or not title:
            continue
        found.setdefault(absolute, ArchiveListing("apkmirror", title, absolute, query))
        if len(found) >= limit:
            break
    return list(found.values())
