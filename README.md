# Reckon

**Reckon** is an evidence-first Android application discovery and reverse-engineering research platform.

## Current capabilities

- Local APK fingerprinting and safe ZIP-container inspection (`recon inspect`).
- Official F-Droid main-catalogue discovery using signed repository metadata.
- Historical F-Droid archive discovery using independently verified signed metadata.
- IzzyOnDroid discovery using its independently pinned repository signing key.
- Public GitHub release discovery for APK/APKM/XAPK/APKS assets and repository search.
- APKMirror public release-page discovery (metadata only; download stays on the site).
- Exact-version APK acquisition from the official F-Droid HTTPS host.
- Pinned F-Droid index signer verification and APK SHA-256 verification before accepting a download.
- Scheduled GitHub Actions discovery every six hours; the workflow acquires the latest version of one configured package and retains outputs as artifacts for 14 days.
- FastAPI liveness/readiness endpoints.

## Install

Python 3.11+ is required. The optional `discovery` extra installs F-Droid-maintained `fdroidserver` to verify repository index signatures. The API service does not install this heavy discovery-only dependency.

```bash
python -m pip install -e ".[dev,discovery]"
recon --help
```

## Discover

```bash
recon discover --limit 5000
recon discover --query firefox --limit 100
recon hunt "Asphalt Nitro"
recon sources
recon sources
recon search-github "asphalt nitro android"
recon discover-github owner repository
recon discover-archive "Asphalt Nitro"
```

Discovery includes the current and historical F-Droid catalogues plus IzzyOnDroid, each verified against its own pinned repository signing key.

## Acquire an exact version

Use a package ID and version code returned by discovery:

```bash
recon acquire org.mozilla.firefox 123456 --output ./artifacts
```

Or acquire the highest indexed version:

```bash
recon acquire-latest org.mozilla.firefox --output ./artifacts
```

Acquisition refuses unverified metadata, non-HTTPS or non-F-Droid hosts, oversized downloads,
redirects, and SHA-256 mismatches. APKs are not executed.

## Existing local inspection

```bash
recon inspect ./authorized-app.apk --output ./case
```

## Automation

GitHub Actions performs discovery every six hours and on manual dispatch. The scheduled job
acquires the latest version of one configured package (currently the F-Droid client), not every
APK in the catalogue. Discovery JSON and the acquired APK are uploaded as a workflow artifact.

## Honest scope

Reckon can autonomously discover and acquire from F-Droid's current and historical catalogues.
It is not yet a general-purpose internet crawler and does not yet integrate APKMirror, Play Store
account access, arbitrary developer websites, Neon persistence, JADX/Apktool/Ghidra, or automatic
reconstruction. New sources must be separate adapters with independently verifiable trust,
licensing, redirect and rate-limit policies.

See [docs/DISCOVERY.md](docs/DISCOVERY.md) for details.
