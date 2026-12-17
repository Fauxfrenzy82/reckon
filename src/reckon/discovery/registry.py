"""Explicit registry of discovery sources and their trust/automation capabilities."""
from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True, slots=True)
class SourceDefinition:
    source_id: str
    name: str
    source_type: str
    trust_tier: int
    discovery_mode: str
    metadata_verification: str
    automatic_acquisition: bool
    notes: str
    base_url: str
    policy_url: str | None = None

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


SOURCES = (
    SourceDefinition(
        "fdroid-official", "F-Droid official repository", "repository", 1,
        "signed-index", "pinned-repository-signature-and-apk-sha256", True,
        "Official signed catalogue; includes current releases.",
        "https://f-droid.org/repo/", "https://f-droid.org/docs/All_our_APIs/",
    ),
    SourceDefinition(
        "fdroid-archive", "F-Droid historical archive", "repository", 1,
        "signed-index", "pinned-repository-signature-and-apk-sha256", True,
        "Historical releases where retained by F-Droid.",
        "https://f-droid.org/archive/", "https://f-droid.org/docs/All_our_APIs/",
    ),
    SourceDefinition(
        "izzyondroid", "IzzyOnDroid", "repository", 1,
        "signed-index", "pinned-repository-signature-and-apk-sha256", True,
        "Developer-signed open-source APK repository with pinned signer checks.",
        "https://apt.izzysoft.de/fdroid/repo/",
        "https://izzyondroid.org/about/security/SigningKeys/",
    ),
    SourceDefinition(
        "github-releases", "GitHub Releases", "developer-release", 2,
        "public-rest-api", "asset-digest-if-published-plus-apk-signature-review", False,
        "Finds APK/APKM/XAPK release assets; unsigned release metadata is not "
        "treated as a trust anchor.",
        "https://api.github.com/",
        "https://docs.github.com/en/rest/releases",
    ),
    SourceDefinition(
        "apkmirror", "APKMirror", "historical-archive", 2,
        "public-page-discovery", "publisher-signature-claims-require-independent-apk-verification",
        False,
        "Public release-page discovery only. Download remains on the publisher page; "
        "no challenge, login or rate-limit bypass.",
        "https://www.apkmirror.com/",
        "https://www.apkmirror.com/faq/",
    ),
    SourceDefinition(
        "apkcombo", "APKCombo", "third-party-archive", 3,
        "public-page-discovery", "source-metadata-only-until-apk-signature-verification",
        False,
        "Candidate discovery only; source metadata is not a trust anchor.",
        "https://apkcombo.com/",
    ),
    SourceDefinition(
        "packrat", "Packrat Google Play acquisition", "official-store-client", 2,
        "local-cli-adapter", "play-delivery-integrity-and-apk-signature-review",
        True,
        "Optional local Google Play acquisition adapter; requires user-supplied account access.",
        "https://github.com/sp00nznet/Packrat",
    ),
)


def list_sources() -> list[dict[str, object]]:
    return [source.as_dict() for source in SOURCES]
