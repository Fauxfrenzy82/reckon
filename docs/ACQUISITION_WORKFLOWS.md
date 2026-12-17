# Remote acquisition workflows

Reckon's default acquisition path for large commercial games must not require the user to install the game on a phone. Use a remote runner with persistent artifact storage, then analyze the downloaded package in the same environment.

## Workflow A — APKCombo package acquisition (first external-source pilot)

APKCombo exposes a public downloader that accepts a Play Store URL or package ID and can produce APK, XAPK and OBB-bearing packages. Its public page describes device configuration (ABI, Android version, DPI and language), SHA-256 display, and a short-lived generated download URL.

Target package IDs:
- Asphalt Legends Unite: `com.gameloft.android.ANMP.GloftA9HM`
- Asphalt 8: `com.gameloft.android.ANMP.GloftA8HM`
- Asphalt Nitro: verify exact package ID from its current listing before acquisition.

Implementation approach:
1. Discover the app/version page by exact package ID; store page URL, version, reported size, source timestamp and source-provided SHA-256.
2. Obtain a normal public download URL through the provider's published flow. Do not defeat CAPTCHA, login, anti-bot, DRM, paywall or access controls.
3. Download from the remote worker, not the user's phone. Follow only bounded HTTPS redirects to an explicit host allowlist; enforce a configurable byte ceiling, timeout, content-length checks and streaming SHA-256.
4. Save the original package unchanged plus a provenance JSON record.
5. Run the bundle inventory, then verify every embedded APK package name, version and signing certificate. Compare signer fingerprints across splits and versions; a matching signature proves package consistency, not that the source is trustworthy.
6. Mark the result `downloaded_unverified` until package identity, signer and hashes are checked. Never call an APK complete if the archive lacks required splits or game assets.

The generated link is temporary, so discovery and download must happen in one worker job. The user-facing workflow should accept a package ID and target profile; it should not ask the user to download or upload the file.

## Workflow B — Packrat / Google Play command-line acquisition

Packrat is a third-party, open-source command-line project inspired by Raccoon. Its documented commands search Play, inspect an app by package ID and download latest or specified versions, including split APKs. This is a promising remote-runner adapter for free Play apps, but it depends on a reverse-engineered Play protocol and anonymous access is best-effort. Pin a reviewed release/commit, isolate the process, capture tool version and complete logs, and treat protocol breakage as an expected failure mode. Do not embed a personal Google account or credentials in CI.

Example upstream workflow (not yet integrated into Reckon):
```bash
packrat init
packrat info com.gameloft.android.ANMP.GloftA9HM
packrat get com.gameloft.android.ANMP.GloftA9HM
```

## Workflow C — APKMirror / other public archives

Use archive listing pages for version discovery, but only acquire when the provider exposes a normal, public binary download flow. APKM/XAPK/APKS are ZIP containers that may contain a base APK, config splits and OBB files. Do not treat a listing page or a 3.7 GB displayed size as a binary artifact. Do not automate around anti-bot gates or protected flows.

## Workflow D — Google Play Asset Delivery and large game data

A base APK or split APK set may not contain the full game. Play Asset Delivery can provide install-time, fast-follow or on-demand asset packs outside the APK set. For Asphalt, report APK code and game data separately:
- APK base/splits
- OBB files, if present
- asset packs / expansion data, if publicly and lawfully obtainable
- downloaded-on-demand runtime content (unknown unless observed through an authorized test environment)

Do not infer that the whole game was acquired from the APK file size reported by an aggregator.

## Current Reckon status

- Implemented: signed F-Droid/IzzyOnDroid acquisition, public GitHub release metadata discovery, APKMirror listing discovery, local bundle inventory, ADB device acquisition.
- Not yet implemented: APKCombo download adapter, Packrat adapter, remote artifact worker/storage, APK signer verification, JADX/Apktool/Ghidra analysis pipeline.
- Therefore, no Asphalt binary should currently be reported as acquired by Reckon.
