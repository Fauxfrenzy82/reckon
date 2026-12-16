# Reckon

**Reckon** is an evidence-first Android application research and reconstruction platform. It discovers legally accessible application packages, preserves provenance, fingerprints artifacts, inspects package structure safely, and orchestrates specialist reverse-engineering tools without pretending that decompilation recovers original source code.

## Principles

- **Authorized acquisition only.** Connectors must respect source terms, copyright, access controls, and rate limits. No DRM, licensing, account, or anti-tamper bypass.
- **Evidence before conclusions.** Every artifact has a SHA-256, source record, timestamps, and analysis status.
- **Safe by default.** APKs are treated as untrusted archives. Initial inspection never executes an APK or extracts arbitrary paths.
- **Honest reconstruction.** JADX/Apktool output is reconstructed/decompiled output, not the original project source.
- **Composable engines.** Discovery, acquisition, static inspection, decompilation, native analysis, and intelligence are separate adapters.

## Current foundation

- Python 3.11 package and CLI.
- FastAPI service with liveness/readiness endpoints.
- APK ZIP structure inspection with archive safety limits.
- SHA-256 artifact fingerprinting and evidence manifest.
- Test suite and GitHub Actions CI.

The first milestone deliberately does **not** download arbitrary APKs or execute them. Discovery connectors and controlled acquisition are added only with source-specific policy checks and provenance.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
recon --help
recon inspect /path/to/authorized.apk --output ./case
pytest
```

Run the API:

```bash
uvicorn reckon.api:app --host 0.0.0.0 --port 8000
```

- `GET /healthz` — process liveness.
- `GET /readyz` — readiness and configured storage state.
- `GET /v1` — API identity and current capabilities.

## Analysis engines (planned adapters)

- [JADX](https://github.com/skylot/jadx): DEX to readable Java/Kotlin-like source.
- [Apktool](https://github.com/iBotPeaches/Apktool): resources and Smali decoding.
- [Ghidra](https://github.com/NationalSecurityAgency/ghidra): native binary analysis.
- [Frida](https://github.com/frida/frida): authorized runtime instrumentation in a controlled test environment.

Each engine will be version-pinned, invoked through an isolated worker, and recorded in an analysis run with tool version, arguments, exit status, and output hashes.

## Repository layout

```
src/reckon/       core package, models, inspection, API and CLI
tests/            deterministic tests; no real APK required
.github/workflows CI
docs/             architecture and safety model
```

## Configuration

Environment variables are optional for local inspection:

| Variable | Purpose |
|---|---|
| `RECKON_DATA_DIR` | Local artifact/case root (default: `./data`) |
| `RECKON_MAX_APK_MB` | Maximum accepted APK size (default: 512) |
| `RECKON_DATABASE_URL` | Reserved for the persistence adapter milestone |

Never commit credentials, APKs, signing keys, or proprietary analysis output.

## Status

This is the initial working foundation, not yet a continuously running discovery network. The next milestones are database-backed case records, policy-aware source connectors, object storage, isolated analysis workers, and a dashboard.
