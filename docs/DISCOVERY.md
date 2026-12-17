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

## Additional discovery sources

### IzzyOnDroid

Reckon reads the F-Droid-compatible repository index from `https://apt.izzysoft.de/fdroid/repo/` and pins its published signing-key fingerprint `3bf0d6abfeae2f401707b6d966be743bf0eee49c2561b9ba39073711f628937a`. APK SHA-256 values are checked against that signed index. The acquisition host allowlist includes `apt.izzysoft.de`.

### GitHub Releases

The public GitHub REST API can enumerate release assets from a known developer repository and search for candidate Android source repositories. APK-like assets are catalogued, including release tag, source repository, file size, published date and any SHA-256 digest supplied by GitHub. Public release metadata is not itself a signed trust anchor; assets are not automatically acquired by this connector. Publisher identity, APK signing certificate and a trusted digest must be established before promoting an asset to verified acquisition.

### APKMirror

The connector searches public APKMirror release pages and returns candidate listing URLs. It is deliberately metadata-only. APKMirror may rate-limit or block automated access; Reckon stops on 403/429/503 and never attempts to defeat Cloudflare, authentication, interstitials or download controls. A listing page is a lead, not proof of authenticity. APKMirror states that it checks signatures and preserves developer signing identities for previously published apps, but Reckon must independently inspect the acquired APK and compare its certificate with trusted evidence.

### Source registry

`recon sources` reports each connector, trust tier, discovery mechanism, verification method and whether automated acquisition is enabled. New connectors should implement this registry contract rather than being embedded in the CLI.

## Commands

- `recon discover [--query TEXT] [--limit N]` lists package/version candidates from F-Droid main/archive and IzzyOnDroid.
- `recon hunt QUERY` performs a bounded cross-source sweep across signed repositories, GitHub source repositories/releases, and APKMirror public listing pages, preserving failures per source.
- `recon sources` lists registered source capabilities and trust policies.
- `recon acquire PACKAGE_ID VERSION_CODE [--output DIR]` downloads one exact candidate and checks its digest.
- `recon acquire-latest PACKAGE_ID [--output DIR]` selects the highest indexed version code for a package.
- `recon inspect FILE.apk` remains available for local authorized test cases.

## Scheduled operation (paused)

The six-hour schedule and push-triggered discovery are disabled. The workflow is manual-only
(`workflow_dispatch`). The Asphalt benchmark targets and their evidence leads are recorded in
`catalog/asphalt_targets.json`. This pause prevents repeated Asphalt scans while preserving the
ability to run a deliberately requested discovery job. APK candidates in the manifest are not
considered acquired or verified until their bytes and signing certificates are checked locally.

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
