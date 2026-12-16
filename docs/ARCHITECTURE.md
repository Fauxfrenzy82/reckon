# Architecture and execution boundaries

## Pipeline

1. **Discover** — source-specific connectors produce candidate records, never anonymous URLs.
2. **Policy gate** — record source terms, license, authorization basis, rate limits, and restrictions.
3. **Acquire** — download only permitted artifacts; enforce size/time limits; retain provenance.
4. **Fingerprint** — SHA-256, package identity, signing certificate digest, version metadata.
5. **Inspect** — safe archive inventory and manifest decoding; no execution.
6. **Analyze** — isolated workers invoke pinned tools such as JADX, Apktool, and Ghidra.
7. **Correlate** — compare versions and applications using evidence-backed fingerprints.
8. **Publish** — API/dashboard expose findings with confidence, source, tool versions, and reproducible logs.

## Trust boundaries

APK/AAB files are untrusted input. Never execute them on the API host. Never extract paths without normalization and resource ceilings. Static analysis workers should run as non-root, without broad network access, with CPU, memory, disk, and wall-clock limits. Runtime instrumentation requires an explicitly authorized test target and isolated emulator.

## Evidence model

A conclusion must link to an artifact hash, acquisition provenance, analysis run, tool version, and output location. Distinguish observed facts, tool-derived interpretations, and hypotheses. A missing value is unknown, not proof of absence.

## Not promised

Obfuscation, compiler transformations, stripped native symbols, unavailable server-side code, and proprietary assets can prevent exact reconstruction. Decompiled output is an approximation of program structure, not recovered original source.
