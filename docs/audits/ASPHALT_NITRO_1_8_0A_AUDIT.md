# Asphalt Nitro 1.8.0a — full static reverse-engineering audit

**Target:** Asphalt Nitro 1.8.0a  
**Package:** \`com.gameloft.android.ANMP.GloftAGHM\`  
**Version code:** \`18001\`  
**APK size:** 83,734,337 bytes (83.73 MB decimal / 79.86 MiB)  
**APK SHA-256:** \`fa49bb458d9991a52e5b05126b925be63dfe21a97e359f9d99212a4405131561\`  
**Embedded game-data SHA-256:** \`6ead89a22ad1a6780d7691c661b5e6c307cfb479605570a519aee22acf1ba83f\`  
**Scope:** Static analysis of the exact APK preserved in the Reckon release. The APK was not executed.

This report extends the earlier [baseline analysis](../ASPHALT_NITRO_BASELINE_ANALYSIS.md). It includes successful decoding of the Clara scene files, PIG model geometry, PVR texture payloads and model exports.

## Executive finding

Asphalt Nitro is not a small game because it contains almost no 3D content. Its archive contains hundreds of models, tens of thousands of scene objects and a substantial car catalogue. Its compactness comes from a coordinated asset-production and runtime strategy:

1. **Substance-based procedural material production** reduces the storage cost of texture content.
2. **GPU-oriented texture formats** and separate alpha planes reduce texture storage and support low-end hardware.
3. **Custom PIG model containers** use normalized integer vertex attributes alongside float data, with level-of-detail variants.
4. **Clara binary scenes and shared libraries** describe tracks as reusable, data-driven scene graphs rather than duplicating complete worlds.
5. **CPU/GPU profiles and device overrides** deliberately reduce effects, traffic, breakables, particles, physics quality and target frame rate on weaker phones.
6. **A proprietary native engine** handles the actual game, rather than a generic Unity or Unreal project layout.

The 1.8.0a APK is now much larger than the original launch-era package. Its 83.73 MB size includes the native game engine, six DEX files, advertising/analytics/social/billing integrations, five ABI directories and the embedded game data. The historical 15 MB figure describes an early release, not this exact APK.

## 1. Verified package identity

The exact APK is preserved as the permanent GitHub release asset:

- [Verified baseline release](https://github.com/Fauxfrenzy82/reckon/releases/tag/baseline-asphalt-nitro-1.8.0a)
- [APK asset](https://github.com/Fauxfrenzy82/reckon/releases/download/baseline-asphalt-nitro-1.8.0a/asphalt-nitro-1.8.0a-18001.apk)

Verification recorded by Reckon:

- Package and version identity confirmed: \`com.gameloft.android.ANMP.GloftAGHM\`, \`1.8.0a\`, code \`18001\`.
- APK SHA-256: \`fa49bb458d9991a52e5b05126b925be63dfe21a97e359f9d99212a4405131561\`.
- MD5: \`afdf384f7f4d7b36dc85ea689c20bc29\`.
- APK signature verification passed.
- Gameloft signer certificate SHA-1: \`ebb8a6588f7289488f8d30d11dc020bc8d4cfb0c\`.
- Certificate SHA-256: \`2173a248e2b11f9760b9167f398b183c92816cf8fc74afd3c64b22eddf50481c\`.

Android package metadata:

- Minimum SDK 21; target SDK 33.
- \`debuggable=false\`.
- Main application class: \`FrameworkApplication\`.
- 89 activities, 19 services, 19 receivers and 11 providers.
- Permissions include Internet/network state, coarse location, external storage, billing, notifications, advertising identifiers, wake lock and Firebase messaging.

These permissions and SDK integrations identify capabilities and dependencies; they do not prove that every remote service is still operational or required for a race.

## 2. Where the 83.73 MB goes

The APK contains 2,436 ZIP entries and expands to 126,896,589 bytes (about 126.90 MB decimal / 121.02 MiB).

The largest components include:

| Component | Stored in APK | Expanded size |
|---|---:|---:|
| \`assets/data01.zip\` | 30.85 MB | 30.85 MB |
| ARM64 \`libasphaltnitro.so\` | 5.98 MB | 14.62 MB |
| ARMv7 \`libasphaltnitro.so\` | 5.25 MB | 11.44 MB |
| Six DEX files combined | 17.92 MB | 45.94 MB |
| Other native libraries, resources and package files | Remaining APK content | — |

The DEX figure above is the combined compressed size of the six DEX entries; their combined expanded size is approximately 45.94 MB. The DEX layer includes large third-party SDKs and application integrations, not just racing logic.

### Embedded game-data archive

The nested \`assets/data01.zip\` is:

- 30,851,145 bytes stored.
- 95,322,137 bytes expanded.
- 1,457 entries.
- Approximately 3.12:1 expansion ratio.

The nested archive is therefore only about 29.42 MiB on disk but expands to about 90.91 MiB. Its content is stored in proprietary and specialized formats, then compressed again by ZIP.

Largest game-data directories by expanded size:

| Directory | Files | Expanded size | ZIP-stored size |
|---|---:|---:|---:|
| \`textures\` | 156 | 34.29 MiB | 6.56 MiB |
| \`models\` | 376 | 20.79 MiB | 10.66 MiB |
| \`levels\` | 8 | 7.22 MiB | 1.00 MiB |
| \`texter_fonts\` | 5 | 7.06 MiB | 3.87 MiB |
| \`textures_neon\` | 232 | 4.77 MiB | 1.35 MiB |
| \`textures_neon_32\` | 232 | 3.73 MiB | 1.27 MiB |
| \`gui\` | 40 | 3.59 MiB | 0.26 MiB |
| \`text\` | 20 | 3.49 MiB | 0.93 MiB |
| \`sounds\` | 72 | 1.20 MiB | 0.92 MiB |
| \`collisions\` | 78 | 1.13 MiB | 0.69 MiB |

The table shows why looking only at uncompressed asset sizes is misleading. For example, the 40 GUI layout files occupy about 3.59 MiB expanded but only 0.26 MiB in the nested ZIP. The shared Clara library is about 3.25 MiB expanded and about 0.18 MiB stored.

### Why the current package is larger than the old marketing figure

Gameloft's launch-era material described Asphalt Nitro as a very small Android game. A 2020 account by Gameloft developer Nikita Krasikov says the team targeted high visual quality below 30 MB and describes an early 15 MB game file. That is historical context, not the size of version 1.8.0a.

The current APK contains a much broader Android packaging layer: 45 native libraries across five ABI directories, six DEX files, a large ad/analytics/social/billing dependency set and the evolved game-data archive. The exact 1.8.0a artifact is 83.73 MB. The store-style 79.86 MB figure is the same byte count expressed in MiB.

## 3. The texture strategy: the most important size discovery

### Substance Designer and Substance Engine

Gameloft's own technical account is unusually direct. Nikita Krasikov, who worked with Gameloft teams, describes using Substance Designer extensively on Asphalt Nitro and other projects to achieve strong visuals in a very small package. He says the team integrated Substance Engine into its proprietary game engine, and reports that Substance Designer reduced texture-pack size by more than 30 times on average, with individual procedural texture files up to 200 times smaller than comparable TGA textures. The article also describes automatic texture scaling and the need to tune graph complexity for low-end two-core ARMv6 devices.

Source: [Reducing Mobile Game Size Through Texture: When Gameloft met Substance](https://magazine.substance3d.com/reducing-mobile-game-size-through-texture-when-gameloft-met-substance/), Nikita Krasikov, 26 August 2020.

The 1.8.0a archive contains 464 \`.sbsbin\` files:

- 232 under \`textures_neon/\`.
- 232 under \`textures_neon_32/\`.
- About 8.49 MiB expanded and 2.62 MiB stored in the nested ZIP.

Their binary signature matches the Substance SBSBIN linked-binary family. This is consistent with the documented Substance pipeline. The exact runtime generation path for every individual asset is not proven by the static file inventory alone.

### GPU texture compression and alpha separation

The archive contains 156 texture payloads in the main \`textures/\` directory. The texture decoder successfully recognized 155 and classified one as unsupported:

| Format | Count |
|---|---:|
| ETC1 RGB | 121 |
| RGBA8888 | 24 |
| RGB888 | 2 |
| Copied image files | 8 |
| Unsupported | 1 |

Twenty-seven separate alpha companion files were identified. ETC1 is an RGB texture format; separate alpha planes let the asset pipeline retain transparency where required without storing every texture as full RGBA.

Observed texture sizes include:

- 68 at 256×256.
- 19 at 512×512.
- 22 at 1024×1024.
- 4 at 2048×2048.

Examples include 2048×2048 ETC1 UI atlases with separate alpha companions, and 1024×1024 RGBA8888 UI atlases. The TGA-like filenames are not a reliable indicator of the underlying GPU payload format; the PVR v3 texture headers provide the actual format information.

The important distinction is that compression is applied at more than one stage: material authoring/packaging, GPU texture representation and outer ZIP compression. The archive's \`.tga\` and alpha files occupy 32.65 MiB expanded combined but about 5.60 MiB stored.

## 4. 3D model and geometry analysis

### PIG model inventory

The PIG parser successfully read all 379 model files:

| Metric | Result |
|---|---:|
| PIG files parsed | 379 / 379 |
| Scene nodes | 3,751 |
| Objects | 1,237 |
| Meshes | 2,713 |
| Vertices | 793,911 |
| Indices | 2,600,418 |
| Unique material names | 287 |
| Texture references | 167 |
| Parse failures | 0 |

All 2,713 mesh geometry buffers in this build are stored as raw buffers in the PIG container; no LZ4-compressed mesh buffers were found. That does not mean the geometry is unoptimized: the vertex streams use compact encodings.

### Vertex representation

The decoded mesh streams show:

- Position: 1,830 normalized int16 streams and 883 float32 streams.
- Normals: 2,652 \`snorm8x4\` streams.
- Primary texture coordinates: 953 normalized int16 streams and 1,063 float32 streams.
- Secondary texture coordinates appear on a smaller subset of meshes.
- Every decoded index was validated against its mesh's vertex range.

Normalized 16-bit positions and UVs reduce storage compared with using 32-bit floats everywhere. Signed normalized 8-bit normals reduce normal storage further. Float positions remain available where required.

The PIG-to-glTF export completed for all 379 models, exporting 2,713 meshes and about 27.69 MB of glTF binary geometry. The exporter matched 53 of 167 texture references by filename; the remaining references need alias/path resolution and should not be interpreted as missing textures.

### Level of detail

64 of the 379 model files contain more than one LOD level. All 55 car-named model assets have LOD 1; 53 also expose LOD 2, 54 expose LOD 3, and one exposes LOD 4. This is direct evidence that the renderer has lower-detail alternatives available for at least part of the model catalogue.

### Vehicle assets

The archive contains 55 car-named PIG assets. The decoded shared library contains:

- 53 \`CarDef\` records.
- 53 \`CarPhysicsDef\` records.
- 54 \`CarChassisDef\` records.
- 525 \`CarVisualDef\` records.
- 64 \`CarFilter\` records.

The 55 car-named PIG files include support assets such as traffic and shadow models; the 53 CarDef records are the stronger count for the defined car catalogue. The 525 CarVisualDef records are visual configurations/variants, not 525 distinct cars.

Typical player-car assets are not single tiny meshes. Examples:

| Model | Vertices | Meshes |
|---|---:|---:|
| Renault DeZir | 16,159 | 23 |
| Jaguar F-Type | 14,466 | 37 |
| Mercedes Biome | 14,853 | 31 |
| Pagani Zonda R | 14,092 | 40 |
| BMW M6 | 13,189 | 31 |

The cars are made from multiple material-separated meshes, with LODs and optimized vertex attributes. This preserves visual detail while allowing less expensive representations at distance.

## 5. Tracks and world construction

### Scene files

The Clara v12 parser decoded all seven \`.bclara\` scene files:

- Alps
- Brazil
- China
- Iceland
- Italy
- Menu
- Nevada

The six racing environments contain 9,815 scene entities; the menu scene contributes another 560, for 10,375 total entities.

The six racing scenes contain 17 \`RaceTrack\` entities in total. They also include typed cameras, paths, respawn points, collisions, collectibles, breakables, traffic paths, triggers, visibility zones, materials and decorative objects.

The scene data is not a flat list of static scenery. It is a structured level graph. Across the six race environments there are 5,131 \`Deco\` entities and 1,153 \`Breakable\` entities, plus separate collision, collectible, path and camera records.

### Shared library

The shared \`levels/libraries.blibclara\` file contains:

- 81 class definitions.
- 243 parameter definitions.
- 17 libraries.
- 2,799 library entities.
- 1,910 Material entities.
- 53 CarDef and 53 CarPhysicsDef entities.

This shared library is important: scenes can refer to reusable models, materials, physics definitions and other resources rather than carrying a full duplicate definition of each asset in every track.

### Clara validation

All seven scene files and the shared BLIBCLARA library decoded successfully. The parser found zero opaque entities and zero parse failures. All eight files re-encoded byte-identically to their source bytes. This is stronger evidence than simply recognizing a file header: the format parser round-tripped the actual game files without changing their bytes.

### Collision assets

The collision directory contains 65 valid XML \`.shapedef\` files and 13 binary \`.coll\` files. The shape definitions contain 149 primitives:

- 73 boxes.
- 68 capsules.
- 5 spheres.
- 3 cylinders.

These are compact collision proxies and world-collision definitions, distinct from the visible render meshes. The evidence supports a layered system in which detailed visual geometry and simpler collision geometry are separate assets.

## 6. Physics and gameplay configuration

The shared global-parameter schema exposes fields for:

- Gravity and planar gravity.
- Nitro starting points, timing, sweet-spot thresholds and extra-tank points.
- Drift entry/exit delays, speed thresholds, angle limits and drift acceleration.
- Jump assistance, ramp angle, jump distance and landing assistance.
- Crash, wreck and respawn timing.
- Collision impulses and breakable-part probabilities.
- Traffic-car spawn, spacing, steering and wreck behavior.

The game also has 53 CarPhysicsDef records and 54 CarChassisDef records. This is evidence of per-car physics configuration layered over shared global driving parameters.

It does not reveal the complete physics implementation. The parameter schema tells us what is configurable, not the exact numerical solver, update order or runtime simulation fidelity. Those require deeper native-code reconstruction and runtime testing.

## 7. Device-specific performance engineering

The embedded game profile configuration includes:

- 5 CPU profiles.
- 15 GPU profiles.
- 12 optimization profiles.
- 8 resolution profiles.
- 56 device-specific override groups.
- 4 memory profiles.
- 3 LOD-generation profiles.
- 2 cache profiles.

CPU profiles explicitly enable or disable quality physics, traffic cars, breakables, car particles and AI car sounds. For example, weaker profiles disable most of these; higher profiles enable more of them.

GPU profiles map named renderer families to graphics options. The inspected configuration contains gameplay frame-rate targets from 17 to 28 FPS and a 30 FPS menu target. These are configured profile targets, not measured runtime frame rates.

The graphics profiles selectively enable or disable:

- Depth of field.
- Motion blur.
- Normal maps.
- Lens flare.
- Two- or four-sample anti-aliasing.

This is one of the clearest reasons Nitro could target a broad range of Android hardware: the game does not insist that every device render the same scene with the same effects and simulation load.

## 8. Engine and Android architecture

The APK does not show a conventional Unity \`assets/bin/Data\` or Unreal \`.pak\` layout. The core game is delivered through \`libasphaltnitro.so\`, proprietary PIG/Clara/GUI asset formats and a native Android bridge. The package scan found no Unity or Unreal engine markers. This, together with Gameloft's own description of integrating Substance Engine into its proprietary engine, supports classifying Nitro as a custom native Gameloft engine.

The ARM64 core library is 14,620,912 bytes expanded; the ARMv7 version is 11,435,512 bytes. The native library links to Android OpenGL ES, EGL, OpenSLES and system libraries.

The APK includes 45 native shared libraries across five ABI directories: ARM, ARM64, ARMv7, x86 and x86_64. The main \`libasphaltnitro.so\` engine binary is present for ARM64 and ARMv7, not in the x86 or x86_64 directories. The other architecture directories contain selected supporting libraries, not a complete duplicate of the game engine.

The Android Java layer loads \`asphaltnitro\` and \`generator\`. The JNI bridge covers native initialization, renderer setup, resize, frame stepping, touch/input, accelerometer/orientation, lifecycle, audio focus, battery and asset access. Ghidra found approximately 32,012 functions in the ARM64 core library; 61 selected JNI/renderer/asset/installer/IAP functions passed targeted decompiler validation. This is a navigable native map, not a complete decompilation of the engine.

### Android SDK and service overhead

The DEX inventory contains six DEX files. JADX recovered 25,572 Java source files on a best-effort basis and reported 1,895 error lines. The largest package groups are third-party SDK namespaces, including Google Ads and Facebook Ads. The manifest and recovered namespace also identify Firebase messaging, AppLovin/Tapjoy advertising integrations, Google Play Billing, Facebook/social integration and Didomi consent callbacks.

These dependencies help explain why the latest APK is not close to the original launch size. They are not all part of the actual racing simulation.

## 9. Audio

All 60 embedded audio files were recognized successfully:

- 40 Musepack SV8 streams.
- 20 Ogg Vorbis streams.
- 50 streams at 32 kHz and 10 at 22.05 kHz.
- 56 mono streams and 4 stereo streams.
- Zero FFprobe errors.

The audio inventory is relatively small compared with models and textures. Most of the audio is mono, and the music tracks are stereo Ogg Vorbis. Audio is not the main size driver.

## 10. Why it looked much bigger than its download size

The visual result is not produced by a single giant high-resolution model or a single unchanging quality setting. It comes from several layers working together:

- A proprietary native renderer and game engine.
- Track-specific scene graphs with shared libraries.
- Many separate meshes and material assignments.
- LOD variants for a portion of the model catalogue.
- ETC1/PVR texture payloads and separate alpha companions.
- Substance-linked procedural material assets.
- Compact normalized vertex and normal encodings.
- Separate simplified collision geometry.
- Device-specific graphics, CPU and memory profiles.
- A controlled arcade-racing format with authored tracks and scene data rather than a seamless open world.

The game is not merely a low-poly toy. Its car models commonly contain tens of meshes and around ten to seventeen thousand vertices each. The savings come from how the assets are authored, represented, reused, compressed and selected for each device.

## 11. Comparison with Modern Sniper 2.8

| Measure | Modern Sniper 2.8 | Asphalt Nitro 1.8.0a |
|---|---:|---:|
| APK size | 11.59 MB | 83.73 MB |
| Approximate ratio | 1× | 7.23× |
| Main game structure | Fixed-position sniper gallery | Arcade racing |
| 3D content | One principal enemy model reused across enemy variants | 379 PIG model assets |
| World design | Small fixed firing scenes | Six race environments plus menu |
| Main visual approach | Photographic scene backgrounds and simple geometry | Detailed car/track meshes, Substance materials and LOD |
| Runtime scope | Constrained camera, authored enemy paths and limited active actors | Vehicle physics, race paths, traffic, breakables and stunt/jump systems |

These are different optimization problems. Modern Sniper reduces the world and interaction scope aggressively. Asphalt Nitro retains a much larger 3D simulation and content catalogue, then reduces the cost of each asset and adapts the rendering workload to the phone.

## 12. What is proven and what remains open

### Directly established by this static audit

- Exact APK identity, checksum and signer verification.
- APK and nested game-data sizes and entry counts.
- 379 PIG files parsed; all 2,713 mesh index buffers validated.
- Vertex attribute encoding counts.
- PVR texture formats and dimensions.
- Clara scene/library decoding and byte-identical round trips.
- 53 car definitions, 53 physics definitions and 54 chassis definitions.
- Six racing environments and their typed scene entities.
- CPU/GPU profile structure and configured frame-rate targets.
- Audio codecs, sample rates and channel counts.
- Native library architecture and JNI bridge inventory.

### Not established without runtime work

- Actual FPS, memory use, battery use or thermal behavior on a phone.
- Whether a particular device selects a specific profile in practice.
- Exact live physics behavior, solver implementation or collision response.
- Whether the game can complete a race with no network connection.
- Whether old online, social, purchase, advertising or authentication services still work.
- Full semantics of the native engine; only selected functions were decompiled.
- Whether every unmatched texture reference is genuinely absent; some may use aliases or indirect resource mapping.

No APK execution, online login, purchase, DRM bypass or protected-service interaction was performed.

## 13. Final conclusion

The original Asphalt Nitro size achievement was primarily an **asset-pipeline achievement**, especially in texture production, not a trick that made a complete 3D racing game fit into a tiny conventional APK.

The strongest evidence is the combination of Gameloft's own account of the Substance workflow and the actual 1.8.0a files: hundreds of Substance-linked binaries, ETC1/PVR textures, separate alpha maps, compact vertex streams, model LODs, reusable Clara libraries and aggressive device profiles.

The current 1.8.0a APK is 83.73 MB because it is a later, expanded Android package with a large native engine, six DEX files, multi-ABI support and third-party SDKs. The old 15 MB claim belongs to the launch-era build. The engineering principles behind that original achievement are still visible in the current archive.

## Evidence artifacts

- [Full static-analysis Actions run](https://github.com/Fauxfrenzy82/reckon/actions/runs/50069930499)
- [Ghidra native-analysis run](https://github.com/Fauxfrenzy82/reckon/actions/runs/50019276937)
- [Verified APK release](https://github.com/Fauxfrenzy82/reckon/releases/tag/baseline-asphalt-nitro-1.8.0a)
- [Gameloft developer's Substance pipeline account](https://magazine.substance3d.com/reducing-mobile-game-size-through-texture-when-gameloft-met-substance/)

