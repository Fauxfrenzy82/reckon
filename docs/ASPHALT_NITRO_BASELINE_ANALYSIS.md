# Asphalt Nitro 1.8.0a — baseline reverse-engineering findings

**Evidence baseline:** com.gameloft.android.ANMP.GloftAGHM · version 1.8.0a · code 18001

**APK SHA-256:** fa49bb458d9991a52e5b05126b925be63dfe21a97e359f9d99212a4405131561

**Scope:** static analysis of the acquired APK and its embedded data archive. The game has not been executed.

## 1. Android package structure

- Minimum Android SDK: 21.
- Target SDK: 33.
- Application class: com.gameloft.android.ANMP.GloftAGHM.FrameworkApplication.
- Main launcher: com.gameloft.android.ANMP.GloftAGHM.MainActivity.
- debuggable=false.
- Three embedded SDK/client configuration values were redacted from the shareable manifest report; the analysis archive does not publish their raw values.
- Manifest inventory: 89 activities, 19 services, 19 broadcast receivers and 11 content providers.
- Permissions include Internet/network state, coarse location, legacy external storage, wake lock, billing, notifications, advertising identifiers and Firebase messaging.

The package includes Google Play Billing 6.0.1, Google Play Games metadata, Facebook integration, Firebase messaging, AppLovin/Tapjoy advertising callbacks, and Didomi consent callbacks. These are integrations identified from package metadata and native exports, not proof that their remote services remain operational.

## 2. APK composition

The APK contains 2,436 ZIP entries and expands to approximately 126.9 MB.

- Six DEX files: classes.dex through classes5.dex, plus assets/audience_network.dex.
- All six DEX headers report version 035.
- 45 native shared libraries are present across ARM64, ARMv7, ARM, x86 and x86_64 directories.
- The main game library libasphaltnitro.so is present for ARM64 and ARMv7. It is not present in the x86 or x86_64 library directories.
- ARM64 libasphaltnitro.so is 14,620,912 bytes; ARMv7 is 11,435,512 bytes.
- The APK also contains libgenerator.so, libquack.so and libquickjs.so.

The main native library links to Android OpenGL ES (libGLESv2.so), EGL, OpenSLES, Android system libraries, zlib, libc++ and libc. This is consistent with a native-rendered game; it is not enough by itself to identify the proprietary engine.

## 3. Embedded game data

The APK embeds assets/data01.zip:

- Size: 30,851,145 bytes.
- SHA-256: 6ead89a22ad1a6780d7691c661b5e6c307cfb479605570a519aee22acf1ba83f.
- Entries: 1,457.
- Expanded size: 95,322,137 bytes.

This is not a generic Unity assets/bin/Data or Unreal .pak layout. It uses game-specific formats and directories. The current evidence supports describing it as a custom Gameloft asset pipeline; a precise engine lineage still requires code-level corroboration.

### Asset inventory

| Asset family | Observed count | Initial interpretation |
|---|---:|---|
| .pig | 379 | Model/geometry asset family |
| .sbsbin | 464 | Texture/material pipeline candidates |
| .tga | 121 | Texture images |
| .tga__alpha | 27 | Separate alpha texture planes |
| .bclara | 7 | Level/scene data |
| .blibclara | 1 | Shared level/scene library |
| .bgin | 40 | GUI layout/screen data |
| .shapedef | 65 | Collision/shape definitions |
| .coll | 13 | Collision data |
| .anim | 15 | Animation data |
| .ogg | 20 | Audio |
| .mpc | 40 | Proprietary/uncategorized audio candidates pending format inspection |

The seven .bclara files are Alps, Brazil, China, Iceland, Italy, menu and Nevada. There are 376 model files under models/, including 55 files whose names begin car_. The file names provide a direct starting index for the vehicle asset catalogue.

### Device and graphics profiles

gameprofiles/gameprofiles.json contains:
- 5 CPU profiles.
- 15 GPU profiles.
- 12 optimization profiles.
- 8 resolution profiles.
- 56 device-specific override groups.
- 4 memory profiles, 3 LOD-generation profiles and 2 cache profiles.

GPU profiles map named renderer families to graphics options and gameplay frame-rate caps. Observed gameplay caps range from 17 to 28 FPS, with 30 FPS menu caps. CPU profiles explicitly toggle quality physics, traffic cars, breakables, particles and AI car sounds. This is valuable evidence for reconstructing the game's device-tier and performance-selection logic.

misc/GameOptions.json contains a second, structured set of defaults, selections, overrides and priority groups. It should be parsed as a configuration schema rather than treated as opaque binary data.

## 3A. Initial asset-format fingerprints

Representative members were inspected directly from the nested ZIP without extraction. These are observed prefixes, not yet complete format specifications:

| Format | Observed prefix | First interpretation |
|---|---|---|
| .bclara | AA 1A 0C 00 | Gameloft Clara binary scene/level container |
| .blibclara | AA 1A 0C 00 | Gameloft Clara binary library container |
| .bgin | AA 1A 0C 00 | Unknown GUI binary sharing the Clara prefix; relationship unverified |
| .sbsbin | B1 53 53 42 | Adobe Substance SBSBIN linked material package; the runtime identifies it with SubstanceLoader |
| .pig | 64 00 00 00 | 32-bit little-endian value 100; likely a version/type field, not proven magic |
| .coll | 64 00 00 00 | Same initial 32-bit value in sampled collision files |
| .anim | 1E 00 00 00 | 32-bit little-endian value 30 in sampled animation files |
| .mpc | 4D 50 43 4B 53 48 | Musepack SV8 audio stream; MPCKSH is its recognized signature |
| .shapedef | 3C 64 65 66 3E | Parsed XML collision-shape definition beginning with <def> |
| .ogg | 4F 67 67 53 | Standard Ogg container marker |

The first concrete decoder targets are the shared AA 1A 0C 00 Clara container family, .pig model records, .coll collision geometry and .anim animation data. .sbsbin can be treated as an Adobe Substance linked binary, and .mpc as standard Musepack SV8 audio rather than invented game-specific formats. The current inspector records sample prefixes and full member SHA-256 hashes so format changes can be compared across releases.

### Clara scene and library decoding

The vendored Clara v12 parser successfully decoded the actual Nitro archive, not just synthetic fixtures:
- `levels/libraries.blibclara`: 3,408,757 bytes; 81 class definitions, 243 parameter definitions, 17 libraries and 2,799 library entities.
- Seven `.bclara` files semantically decoded: Alps (893 entities), Brazil (1,463), China (1,614), Iceland (1,479), Italy (1,772), Menu (560) and Nevada (2,594).
- Total: 10,375 level entities, zero opaque entities, zero parse failures.
- All seven scene files and the BLIBCLARA library file re-encoded byte-identically to their original bytes.

The 17 libraries expose the game's data model: globals, materials, physics materials, car visuals, car chassis, car physics definitions, car definitions, car filters, cameras, FX, collectibles and obstacles. The 81 classes include Car, CarDef, CarVisualDef, CarPhysicsDef, CarChassisDef, RaceTrack, RacePoint, CameraFollow, Collision, Breakable, Collectible, TrafficCar, RaceObstacle, Checkpoint, Trigger and related scene entities. The library contains 53 CarDef records, 53 CarPhysicsDef records, 54 CarChassisDef records, 525 CarVisualDef variants, 1,910 Material records, 64 CarFilter records and 24 BreakableDef records.

The scene entity distribution is also decoded. Every track is heavily populated with Deco records; Alps has 326, Brazil 729, China 877, Iceland 614, Italy 805 and Nevada 1,315. Breakables, collisions, collectibles, paths, markers, cameras and respawn points are separately typed entities. This means the track layout can now be analyzed as structured scene data rather than opaque binary blobs.

### Vehicle model-to-collision cross-reference

A normalized filename matcher compares the 55 vehicle model assets with the 65 collision definition files. It currently finds 45 high-confidence filename candidates, 6 medium candidates, 2 low candidates and 2 models without a candidate (car_shadow.pig and car_mitsubishi_lancer_evox_opt.pig in this pass). These are candidate relationships only; the report deliberately keeps verified_mapping=false until dimensions, model geometry and collision data are checked together. This cross-reference is now generated by the game-data inspector and can seed a proper vehicle asset catalogue.

The 65 vehicle/world .shapedef files are valid XML and contain 149 collision primitives: 73 boxes, 68 capsules, 5 spheres and 3 cylinders. Vehicle definitions expose dimensions, positions, rotations and scales directly. This is a fully parseable first asset family and should become the reference implementation for the format-aware extraction layer.

### PIG model container

The .pig files use a record hierarchy with marker 100, UTF-8 length-prefixed names, a node transform table, object/LOD/mesh records, FVF attribute flags, material/texture references and either raw or LZ4-compressed geometry buffers. This layout is independently cross-checked against the public [PIG2FBX PIGmodel.cs reference](https://github.com/RaduMC/PIG2FBX/blob/master/PIG2FBX/PIGmodel.cs). That repository has no explicit license file, so no source code was copied; Reckon's bounded Python metadata reader is an independent implementation. It inventories hierarchy and buffer sizes but deliberately does not yet decode vertex payloads.

### PIG model inventory

The independent PIG reader successfully parsed all 379 `.pig` files in the archive:
- 3,751 scene nodes, 1,237 objects and 2,713 meshes.
- 793,911 vertices and 2,600,418 indices described by the mesh metadata.
- 287 unique material names and 167 texture references.
- All 2,713 geometry buffers are stored raw in this build; no compressed mesh buffers were encountered.
- Zero parse failures.

The heaviest model assets include the Finland, Nevada, China, Brazil and Italy road meshes; the vehicle models expose per-mesh material and texture references. Most files end with a four-byte zero footer. `camera_mainmenu.pig` is an outlier with a 115-byte trailing block containing the strings Camera_MainMenu and Camera_MainMenu-camera; this is retained as unclassified auxiliary camera metadata rather than discarded.

The current PIG reader inventories the full hierarchy and buffer metadata but does not yet decode vertex attributes into a renderable mesh. The next implementation stage is to decode position, normal, color and UV streams and export a standard interchange format.

### Audio format verification

All 60 embedded audio files were successfully parsed with FFprobe:
- 40 .mpc files are Musepack SV8 (codec musepack8).
- 20 .ogg files are Vorbis.
- 50 streams are 32 kHz and 10 are 22.05 kHz.
- 56 are mono and 4 are stereo.
- No probe errors occurred.

The audio pipeline does not need a custom decoder for these assets: FFmpeg/FFprobe already recognizes both codecs. The analysis workflow now produces per-file codec, sample-rate, channel and layout metadata.

## 4. Native bridge and subsystem map

The ARM64 core library exposes JNI entry points for:

- GL2JNILib: initialization, renderer selection, resize, frame step, touch, accelerometer, orientation and lifecycle callbacks.
- PackageUtils.JNIBridge: native initialization, activity lifecycle, input, audio focus, battery, connection type and asset access.
- GameAPI and Facebook social callbacks.
- IAP/federation operations, including CRM URL/feed, datacenter, access token and user credential accessors.
- Game installer and GDRM policy functions.
- In-game browser and reward callbacks.
- Ads provider callbacks and Didomi consent events.

This provides a useful bridge map between the Android Java/Kotlin layer and the native game engine. It also identifies the first native functions to inspect in Ghidra: JNI_OnLoad, GL2JNILib_init, GL2JNILib_step, GL2JNILib_setPaths, NativeInit, installer/GDRM functions and the IAP/CRM bridge.
The exported-symbol breakdown is concrete: 15 GL2JNILib methods, 18 PackageUtils JNIBridge methods, 11 IAP Links methods, 8 IAP callback methods, 7 GDRMPolicy methods, 3 GameInstaller methods and 6 GameAPI methods. The installer exports include getPublicKey, initNative and nativeStart; the GDRMPolicy exports include initNativeAP, processServer and nativeAllow. These names indicate a distinct installer/DRM subsystem that should be mapped as a dependency, not bypassed or assumed to be optional.

### Java application-layer map

The JADX structural inventory recovered 195 classes in the com.gameloft namespace. It identifies the principal application classes MainActivity, FrameworkApplication and PackageUtils.JNIBridge. Java explicitly loads two native libraries: asphaltnitro and generator.

The JNI bridge class declares 19 native methods for initialization, pause/resume, touch, keyboard, surface changes, audio focus, battery, network connection, location and Wi-Fi scan events. The IAP Links class declares 11 native accessors for CRM URL/feed, access token, anonymous/user credentials, client ID, datacenter and federation state. IAP callbacks and GameAPI social callbacks form additional bridges.

The DEX defined-class table and full referenced-class tree both confirm that GameInstaller and GDRMPolicy are absent from all APK DEX files, despite their exported JNI names in the native library. JADX surfaced IReferrerReceiver in the installer package. The strongest current interpretation is that these are stale/legacy native exports, not an active Java installer or DRM path in this APK. Keep them catalogued as orphaned native symbols until runtime evidence proves otherwise.

The DEX call map also confirms that MainActivity.onCreate loads a native library, and its private S() lifecycle method calls JNIBridge.NativeSetActivityContainer followed by JNIBridge.NativeInit. This is the first concrete Java-to-native startup sequence identified from bytecode rather than inferred from symbol names.

### Ghidra first native pass

Ghidra 12.2 headless analysis completed on the ARM64 core library:

- 32,014 functions discovered.
- 63 selected bridge/installer/IAP/asset-related functions passed decompiler validation.
- 153 JNI-named exported functions were present in the ELF dynamic symbol inventory.
- Analysis completed successfully in approximately 172 seconds.

The first pass reported 424 unresolved external symbols because Android platform and vendor shared-library definitions were not configured in the Ghidra project. There were also isolated p-code/decompiler warnings and no DWARF debug information. The function inventory is therefore useful for navigation and call-graph construction, but not yet a fully typed native reconstruction. The next Ghidra improvement is to supply the matching Android NDK/API library stubs and refine signatures for the JNI bridge.
A third Ghidra pass expanded the targeted set to 61 JNI, installer, DRM, IAP, renderer and internal helper functions; all 61 decompiled successfully. Direct call relationships were exported for 41 functions. The latest function inventory contains 32,012 discovered functions. The call inventory now shows:
- JNI_OnLoad calls internal initialization routines FUN_0058f954 and FUN_00597b2c.
- PackageUtils JNIBridge NativeInit calls FUN_00591f84.
- GL2JNILib init calls FUN_00289d18 and FUN_0060f2c0; setPaths calls FUN_005878ac, FUN_0060eed0 and FUN_0060f450.
- GDRMPolicy processServer calls FUN_00285800; nativeAllow calls FUN_00285800, FUN_00285a10 and malloc.
- IAP CRM/token/credential getters route through shared internal functions.

These FUN_ addresses are Ghidra auto-names, not semantic identifications. They are now the next targeted decompilation set, allowing the analysis to move inward from exported JNI wrappers without guessing what the internal routines do.

The DRM helper chain is now visible at one level deeper: FUN_00285800 calls FUN_0028558c and sprintf; FUN_00285a10 calls FUN_00285800; GDRMPolicy.processServer calls FUN_00285800; and GDRMPolicy.nativeAllow calls both helpers plus malloc. This identifies the internal call path to study, but the helper semantics remain unassigned until their decompiled behavior is reviewed.

The Android native startup path is now more concrete: JNIBridge.NativeInit calls FUN_00591f84, which fans out to FUN_00588dbc (Android ALooper and ASensorManager setup), FUN_005913a4 (engine initialization) and FUN_00591ed8 (Android AAssetManager_fromJava asset access). JNI_OnLoad enters FUN_0058f954 and FUN_00597b2c. The renderer path is separately exposed: GL2JNILib.init calls FUN_0060f2c0 and GL2JNILib.setPaths calls FUN_0060f450, while resize reaches FUN_0060f5fc. This separates sensor/input initialization, Android asset access, renderer initialization and path setup into distinct subsystems.


### Network host candidates

Static strings in the ARM64 core library include these hostnames:

- game-static.gameloft.com
- gllive.gameloft.com
- 201205igp.gameloft.com
- play.google.com

These are static host candidates only. They are not evidence of current DNS resolution, successful API calls, server availability or current game-service compatibility.

### Java/DEX reconstruction

JADX 1.5.7 completed its pass and produced 25,572 Java source files from the APK. It reported 1,895 error lines, so the output is a partial reconstruction rather than a clean source recovery. The largest recovered package groups are third-party SDKs (Google Ads, Facebook Ads, Didomi, Tapjoy and measurement/mediation libraries). The analysis workflow now keeps source output ephemeral and preserves structural inventories only; the next pass narrows the inventory to the Gameloft application namespace and native bridge declarations.

### Format identification references

- Gameloft Clara/Binary Clara: [FileInfo BCLARA](https://fileinfo.com/extension/bclara) and [FileInfo BLIBCLARA](https://fileinfo.com/extension/blibclara) describe these as proprietary Clara scene/library outputs.
- Substance SBSBIN: [Adobe Substance Player documentation](https://helpx.adobe.com/substance-3d-player/desktop/user-interface/the-user-interface.html) lists legacy SBSBIN/SBSASM support; a public Gameloft initialization log also records the runtime's SubstanceLoader loading .sbsbin materials.
- Musepack SV8: [Mutagen's format specification](https://mutagen-specs.readthedocs.io/_/downloads/en/latest/pdf/) and the [Marcel MIME magic registry](https://github.com/rails/marcel/blob/main/lib/marcel/mime_type/definitions.rb) identify MPCKSH as the Musepack audio signature.

These references identify file families, not the exact version or full internal layout used by Asphalt Nitro. Version-specific decoding still needs binary validation.

## 5. Immediate research priorities

1. **Decode the custom asset formats.** Start with .bclara, .blibclara, .pig, .sbsbin and .bgin; establish magic bytes, version fields, endianness, compression, indexes and cross-references before writing converters.
2. **Map scene and vehicle relationships.** Correlate level files, collision definitions, model names, animations, shaders and GUI resources.
3. **Map the Java-to-native bridge.** Use JADX class inventory alongside the JNI exports to identify initialization order, asset path setup and native lifecycle.
4. **Analyze the core engine.** Ghidra headless analysis targets ARM64 libasphaltnitro.so. The function inventory and selected decompiler checks should guide targeted inspection rather than attempting to decompile every instruction blindly.
5. **Separate offline game logic from online dependencies.** Identify which services are optional, which are required for startup/progression, and which are obsolete. Do not assume old endpoints or authentication flows still work.
6. **Build a format-aware extraction layer.** Preserve original files and hashes, support read-only parsing first, and add conversion only after format validation and round-trip tests.

## 6. Evidence limitations

- DEX decompilation is a best-effort reconstruction, not original source.
- Engine-format names are hypotheses until their binary structures are validated.
- The APK does not prove that all game content is embedded; no absence-of-OBB conclusion should be drawn from this APK alone.
- Static strings do not establish live service behavior.
- No runtime execution, online login, purchase, DRM bypass or anti-cheat interaction was performed.
