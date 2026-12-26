# Reckon

**Reckon** is an evidence-first Android application discovery, acquisition and reverse-engineering research platform.

## Implemented

- Local APK fingerprinting, safe APK static inventory (`recon analyze-apk`), structured game-data inspection (`recon inspect-game-data`) and non-executing ZIP-container inspection (`recon inspect`).
- Signed-index discovery across F-Droid main, F-Droid archive and IzzyOnDroid.
- Exact-version acquisition from those signed repositories, with pinned index signer and SHA-256 verification.
- Public GitHub release metadata, APKMirror and APKCombo exact-package metadata discovery; optional Packrat CLI acquisition adapter.
- Source registry that distinguishes discovery capability from acquisition capability.
- FastAPI liveness/readiness endpoints.
- GitHub Actions CI for lint and tests.
- Manual-only discovery workflow. Automatic discovery is intentionally paused.

## Install

Python 3.11+ is required. The optional `discovery` extra installs F-Droid-maintained `fdroidserver` to verify repository index signatures.

```bash
python -m pip install -e ".[dev,discovery]"
recon --help
```

## Discover and research

```bash
recon discover --limit 5000
recon discover --query firefox --limit 100
recon hunt "Asphalt Nitro"
recon sources
recon search-github "android application"
recon discover-github OWNER REPOSITORY
recon discover-archive "Asphalt Nitro"
recon discover-remote com.gameloft.android.ANMP.GloftAGHM --apkcombo-slug asphalt-nitro
recon acquire-asphalt-nitro --output ./artifacts/asphalt-nitro-1.8.0a
recon acquire-packrat com.gameloft.android.ANMP.GloftAGHM --output ./artifacts/packrat
```

Discovery results are leads unless their metadata comes from a verified signed catalogue. GitHub release metadata and APKMirror listing pages are not treated as cryptographic trust anchors.

## Acquire from a signed repository

```bash
recon acquire org.example.app VERSION_CODE --output ./artifacts
recon acquire-latest org.example.app --output ./artifacts
```

The signed-repository `acquire` commands still support only pinned F-Droid/IzzyOnDroid candidates. The separate `acquire-packrat` adapter invokes an installed Packrat CLI for free Google Play packages and marks all resulting files `downloaded_unverified` pending Reckon's own package and signer validation. It refuses unverified metadata, non-HTTPS or unapproved hosts, redirects, oversized files and SHA-256 mismatches. It does not acquire arbitrary third-party APKs or access Google Play accounts. For commercial games, the intended primary route is remote acquisition using a public package provider or a reviewed Google Play downloader adapter; see [remote acquisition workflows](docs/ACQUISITION_WORKFLOWS.md). Device extraction remains an optional fallback, not a prerequisite.

## Inspect an authorized local APK

```bash
recon inspect ./authorized-app.apk --output ./case
recon inspect-bundle ./game.xapk --output ./case
recon acquire-device com.example.game --output ./artifacts/device
```

Inspection hashes and inventories the APK container without executing it. `inspect-bundle` inventories XAPK/APKM/APKS/OBB/ZIP containers without extracting members. `acquire-device` pulls installed APK splits and accessible shared OBB files from an authorized, ADB-connected Android device; it does not access private app data. This is optional and not required for remote acquisition. `analyze-apk` inventories DEX headers, native ELF architectures, asset/engine hints, archive composition and large files without executing or extracting the APK. `inspect-game-data` inventories track files, vehicle models, custom asset formats, graphics profiles and CPU/GPU device tiers inside an embedded game-data ZIP without extracting its members. It also fingerprints representative binary headers, parses XML collision shape definitions, and uses a vendored MIT-licensed Clara v12 codec to inspect BCLARA/BLIBCLARA containers with byte-identical round-trip checks, and inventories PIG model hierarchies, LODs, meshes, materials and texture references. The Asphalt benchmark workflow additionally uses Android `apkanalyzer` and pinned JADX 1.5.7 to produce a reviewable static-analysis dossier. JADX output is best-effort reconstructed Java, not original source; native-library analysis and runtime instrumentation remain separate stages.

## Asphalt benchmark

The three Asphalt targets are recorded in `catalog/asphalt_targets.json`. The delisted Asphalt Nitro 1.8.0a baseline (version code 18001; package `com.gameloft.android.ANMP.GloftAGHM`) has been acquired into Reckon and independently verified. The APK is 83,734,337 bytes; MD5 `afdf384f7f4d7b36dc85ea689c20bc29`; SHA-256 `fa49bb458d9991a52e5b05126b925be63dfe21a97e359f9d99212a4405131561`. Android build-tools confirmed the package/version, and `apksigner verify` passed with Gameloft signer SHA-1 `ebb8a6588f7289488f8d30d11dc020bc8d4cfb0c` and certificate SHA-256 `2173a248e2b11f9760b9167f398b183c92816cf8fc74afd3c64b22eddf50481c`. The binary and `verification.json` are preserved as a permanent GitHub Release asset: https://github.com/Fauxfrenzy82/reckon/releases/tag/baseline-asphalt-nitro-1.8.0a. The `recon acquire-asphalt-nitro` workflow uses the AM5 public download route with a pinned APK.GOLD fallback and rejects size/hash mismatches.

Asphalt Legends 54.1.0a has now been acquired as a 14-split APKS bundle and passed the first static inventory/signature-consistency pass. The bundle is 4,004,442,842 bytes, contains 21 ARM64 native libraries and 11 DEX files, and includes 41,472 asset files (3,838,579,119 expanded bytes). The base APK SHA-256 matches the pinned value and all 14 splits share one signing-certificate fingerprint. The bundle MD5 does not match the third-party listing's reported MD5, and the publisher certificate has not yet been independently anchored; these caveats remain explicit in the catalogue. See [the Asphalt Legends engine and dynamics reconstruction](docs/audits/ASPHALT_LEGENDS_54_1_0A_ENGINE_RECONSTRUCTION.md).

## Automation and persistence

The discovery workflow is manual-only (`workflow_dispatch`). It is not scheduled and does not automatically scan Asphalt. CI still runs on pushes and pull requests. The API readiness endpoint only reports whether `RECKON_DATABASE_URL` is configured; Neon persistence is not implemented merely because the environment variable exists.

## Trust and safety boundaries

- Never execute an APK during ingestion or static inspection.
- Treat public archive listings and source-reported checksums as leads, not proof.
- Verify APK signatures with Android's `apksigner verify --print-certs` and compare signer fingerprints against an independently trusted publisher record before declaring publisher identity.
- Do not bypass login, anti-bot challenges, DRM, licensing, payments, anti-cheat or protected download controls.
- Preserve split APK/XAPK/APKM/APKS structure; do not silently flatten bundles into one APK.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/DISCOVERY.md](docs/DISCOVERY.md).


## Asphalt Nitro static analysis

The dedicated `Analyze Asphalt Nitro baseline` workflow downloads the immutable verified release asset, checks its SHA-256 before analysis, inventories the APK with Reckon, extracts Android package metadata with the official SDK `apkanalyzer`, and decompiles DEX with pinned JADX 1.5.7. It uploads a 90-day analysis dossier as a workflow artifact. The workflow does not execute the game. See [Android command-line tools](https://developer.android.com/tools) and [JADX releases](https://github.com/skylot/jadx/releases).


The Nitro benchmark also performs targeted ARM64 native-library analysis with `readelf`, exported-symbol inventory and string indicators. A separate Ghidra headless workflow imports only the pinned ARM64 core engine library for function inventory and decompiler validation. These passes are static and never execute the game.


The first-pass Nitro findings, including the embedded asset archive, native bridge, CPU/GPU profiles and format hypotheses, are recorded in [docs/ASPHALT_NITRO_BASELINE_ANALYSIS.md](docs/ASPHALT_NITRO_BASELINE_ANALYSIS.md). The current static evidence is catalogued in `catalog/asphalt_targets.json`; JADX and Ghidra analysis jobs are tracked separately so their completion is not conflated with the initial inventory.

The completed [Asphalt Nitro 1.8.0a full audit](docs/audits/ASPHALT_NITRO_1_8_0A_AUDIT.md) extends that baseline with decoded PIG geometry, PVR texture formats, Substance-linked asset evidence, LOD inventory, validated Clara scene round-trips and a package-size breakdown. It remains static analysis; the game was not executed.


The Clara v12 codec is attributed in `src/reckon/vendor/clara/README.md`. Its format marker/version match the observed Nitro BCLARA files; actual archive compatibility is validated by the `inspect-clara` workflow report rather than assumed from the header alone.


## Modern Sniper benchmark

Modern Sniper 2.8 (package `com.xs.armysniper`) is registered in `catalog/modern_sniper_target.json`. Its dedicated `Analyze Modern Sniper` workflow acquires the pinned APKPure release by SHA-256, verifies package identity and APK signing integrity, then runs Reckon's static APK inventory, Android manifest/DEX inspection, native ELF/export/string inventory, JADX reconstruction and an evidence-led mechanics report. The generated dossier is uploaded as the `modern-sniper-2.8-static-audit` Actions artifact for 90 days.

The report separates observed code/asset indicators from hypotheses. Static analysis does not prove runtime behaviour, actual offline operation, frame rate or memory use; no APK code is executed. The source listing's signer fingerprint is recorded as a lead and must be compared with an independently authenticated publisher certificate before making a publisher-identity claim.

Run from GitHub Actions: `Analyze Modern Sniper` → `Run workflow`. Results: [Modern Sniper audit workflow](https://github.com/Fauxfrenzy82/reckon/actions/workflows/analyze-modern-sniper.yml).


### Modern Sniper 2.8 audit report

The completed static reverse-engineering report is in [docs/audits/MODERN_SNIPER_2_8_AUDIT.md](docs/audits/MODERN_SNIPER_2_8_AUDIT.md). The workflow artifact also includes the full decompilation, native-library evidence, asset inventory and machine-readable mechanics indicators.
