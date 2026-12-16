# Source-driven discovery and acquisition

## First connector: official F-Droid repository

Reckon reads the official F-Droid v1 repository index JAR. The adapter delegates JAR signature
verification to the F-Droid-maintained `fdroidserver.index.get_index_from_jar` implementation
and pins the repository signing-key SHA-256 fingerprint published by F-Droid:

`43238d512c1e5eb2d6569f4a3afbf5523418b82e0a3ed1552770abb9a9c9ccab`.

Only package records in that verified index become acquisition candidates. The downloader then
requires the official HTTPS host and checks the complete APK SHA-256 against the signed index
before atomically moving it into the artifact directory. It never executes the APK.

## Commands

- `recon discover [--query TEXT] [--limit N]` lists package/version candidates from the signed catalogue.
- `recon acquire PACKAGE_ID VERSION_CODE [--output DIR]` downloads one exact candidate and checks its digest.
- `recon inspect FILE.apk` remains available for local authorized test cases.

## Scheduled operation

GitHub Actions runs discovery every six hours and on manual dispatch. Results are uploaded as a
14-day workflow artifact. The workflow is metadata discovery only: it does not download the full
catalogue of APK binaries, execute packages, or automatically reverse engineer everything.

## Trust boundaries

A valid signed index establishes metadata integrity and the expected package hash; it does not
prove that an app is harmless or that every use is licensed. Candidate acquisition is restricted
to the official F-Droid repository. APKs remain untrusted input for later static analysis. Other
sources must be added as separate adapters with their own independently verifiable signing-key,
provenance, licence, redirect and rate-limit policies.

## References

- F-Droid API documentation: https://f-droid.org/docs/All_our_APIs/
- F-Droid security model: https://f-droid.org/docs/Security_Model/
- F-Droid release and signing keys: https://f-droid.org/docs/Release_Channels_and_Signing_Keys/
