# Source-driven discovery and acquisition

## Connectors currently enabled

### Official F-Droid repository

Reckon reads the official F-Droid v1 repository index JAR. The adapter delegates JAR signature
verification to F-Droid-maintained `fdroidserver.index.get_index_from_jar` and pins the published
repository signing-key SHA-256 fingerprint:

`43238d512c1e5eb2d6569f4a3afbf5523418b82e0a3ed1552770abb9a9c9ccab`.

### F-Droid historical archive

The same verification process is applied independently to F-Droid's archive index. This exposes
older package versions where F-Droid retains them. Each candidate retains its source identifier
and exact repository URL, so an archived artifact is never mislabelled as a current release.

## Commands

- `recon discover [--query TEXT] [--limit N]` lists package/version candidates from the signed main and archive catalogues.
- `recon acquire PACKAGE_ID VERSION_CODE [--output DIR]` downloads one exact candidate and checks its digest.
- `recon acquire-latest PACKAGE_ID [--output DIR]` selects the highest indexed version code for a package.
- `recon inspect FILE.apk` remains available for local authorized test cases.

## Scheduled operation

GitHub Actions runs discovery every six hours and on manual dispatch. The scheduled job acquires
the latest version of its configured package (currently the F-Droid client) and uploads the
catalogue output and APK as a 14-day workflow artifact. It does not download every APK in the
catalogue or run reverse engineering.

## Trust boundaries

A valid signed index establishes metadata integrity and the expected package hash; it does not
prove that an app is harmless or that every use is licensed. Acquisition is restricted to HTTPS
on the official F-Droid host. APKs remain untrusted input for later static analysis. Redirects are
not followed automatically. Other sources require independent signer/provenance, licence,
redirect and rate-limit policies.

## Not yet supported

There is no general web crawler, APKMirror integration, Google Play account integration,
arbitrary developer-site scraper, persistent Neon catalogue, or automatic JADX/Apktool/Ghidra
pipeline yet. Those require separate adapters and policy checks; protected pages, authentication
and anti-bot controls must not be bypassed.

## References

- F-Droid APIs: https://f-droid.org/docs/All_our_APIs/
- F-Droid security model: https://f-droid.org/docs/Security_Model/
- F-Droid signing keys: https://f-droid.org/docs/Release_Channels_and_Signing_Keys/
- APKMirror FAQ and verification policy: https://www.apkmirror.com/faq/
- ReVanced Manager downloader architecture: https://dev.revanced.app/announcements?id=20-release-of-revanced-manager-v2
