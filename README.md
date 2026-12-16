# Reckon

**Reckon** is an evidence-first Android application discovery and reverse-engineering research platform.

## Current capabilities

- Local APK fingerprinting and safe ZIP-container inspection (`recon inspect`).
- Official F-Droid catalogue discovery from its signed repository index (`recon discover`).
- Exact-version APK acquisition from the official F-Droid HTTPS repository (`recon acquire`).
- Pinned F-Droid index signer verification and APK SHA-256 verification before accepting a download.
- Scheduled discovery through GitHub Actions every six hours; JSON results are retained as workflow artifacts for 14 days.
- FastAPI liveness/readiness endpoints.

## Install

Python 3.11+ is required. The F-Droid-maintained `fdroidserver` library verifies the repository index signature.

```bash
python -m pip install -e ".[dev]"
recon --help
```

## Discover

```bash
recon discover --limit 5000
recon discover --query firefox --limit 100
```

## Acquire an exact version

Use a package ID and version code returned by discovery:

```bash
recon acquire org.mozilla.firefox 123456 --output ./artifacts
```

Acquisition refuses unverified metadata, non-HTTPS or non-F-Droid hosts, oversized downloads,
and SHA-256 mismatches. APKs are not executed.

## Existing local inspection

```bash
recon inspect ./authorized-app.apk --output ./case
```

## Automation

GitHub Actions performs metadata discovery every six hours and on manual dispatch. The JSON
catalogue result is uploaded as a workflow artifact for 14 days. The scheduled job does not
download every APK or run reverse engineering.

## Honest scope

This milestone makes discovery and controlled acquisition source-driven. It does not yet provide
broad internet crawling, APKMirror scraping, Neon-backed catalogue persistence, continuous
unattended APK downloads, JADX/Apktool/Ghidra integration, or automatic reconstruction. Each
additional source must have its own independently verifiable trust, licensing, redirect and
rate-limit policy.

See [docs/DISCOVERY.md](docs/DISCOVERY.md) for the trust model and implementation details.
