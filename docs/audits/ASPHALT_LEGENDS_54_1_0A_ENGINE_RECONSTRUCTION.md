# Asphalt Legends 54.1.0a — engine and dynamics reconstruction

**Target:** Android package `com.gameloft.android.ANMP.GloftA9HM`, version `54.1.0a`, version code `5401000`.

**Method:** Static analysis of the acquired 14-split APKS bundle, ARM64 native library, DEX strings and packaged asset samples. No APK or game code was executed.

## 1. Reconstructed architecture

The available evidence supports the following layered architecture:

1. **Android integration layer** — Android GameActivity/JNI bootstrap, Java-to-native callbacks, Play Asset Delivery integration and shader-prewarming service.
2. **Jet engine core** — native engine code identified by the explicit `JetEngine` marker and embedded source paths for Jet-gpu, Jet-draw, Jet-scene and MetaShaderBuilder.
3. **GPU and rendering layer** — graphics device abstraction, Vulkan backend code, OpenGL ES dependencies, shader/metashader compilation, scene rendering, dynamic lighting, skinning, impostors and post-processing.
4. **Game simulation and scripting layer** — Racer/Race interfaces, dynamic collision and breakable objects, force generators, race-track triggers, police vehicles, cameras, replay and gameplay GUI.
5. **Game-service layer** — career, multiplayer series, party, tournament, split-screen, Gauntlet and other event request interfaces.
6. **Content layer** — install-time asset packs, extensionless hashed resources, model/texture groups, sound/music containers and vehicle-specific sound data.

This is a reconstruction of observed interfaces and subsystems, not a recovery of the original source tree.

## 2. Native engine identity and Android boundary

The ARM64 library is:

- `libAsphalt9.so`
- 343,690,424 bytes
- ELF64 / AArch64 shared object
- SHA-256: `[recorded in engine-reconstruction.json]`

Its dynamic dependencies include `libGLESv2.so`, `libGLESv3.so`, `libEGL.so`, `libOpenSLES.so`, `libandroid.so`, `liblog.so`, `libdl.so`, `libm.so` and `libanzu.so`.

The library exports `GameActivity_onCreate` and `JNI_OnLoad`, alongside extensive JNI bridges. This establishes a native-first game runtime hosted by Android integration code.

The managed Android wrapper adds further architectural detail:

- `CommonActivity` extends Gameloft's `JPal` base and defines the native library name as `Asphalt9`.
- `JPal` itself extends Android GameActivity and implements `Choreographer.FrameCallback`.
- Its `doFrame(frameTimeNanos)` callback schedules the next frame callback and forwards the current timestamp to native `OnDoFrame(nativeContext, frameTimeNanos)`.
- The wrapper exposes `SetFrameRate`, supported-refresh-rate enumeration, maximum refresh-rate queries, surface-created/changed/destroyed callbacks and Android thermal-status monitoring.

This gives a concrete Android-to-native frame-loop boundary. It is a vsync/Choreographer-driven entry point, but static evidence does not reveal whether simulation is fixed-step, variable-step or decoupled from rendering.

- Its explicit application phases are Menu, MenuReload, Loading, Gameplay and GameplayEndRace.
- `PrewarmService` is accompanied by seven sibling service classes. The manifest assigns them eight distinct Android process names (`:prewarmProccess`, `:prewarmProcess1` through `:prewarmProcess7`); `MultiprocessPrewarmerManager` coordinates them through Android Messenger/ServiceConnection IPC.
- The services expose native operations for metashader prewarming, entry-point GPU setup, scheduled/no-entry-point prewarming and flushing cache blobs to disk.
- The prewarm service returns a cache filename ending in `device_vulkan.cache`. Non-retail builds also set a Tracy profiling port marker (8087).
- Service connections report bind/death/disconnect events back to native code.

This is direct Java/DEX evidence of a multiprocess shader-preparation path and a Vulkan-related cache path. It does not prove Vulkan is the selected renderer on every Android device, nor does the source establish the measured performance benefit.

The native library contains an explicit `JetEngine` marker. Embedded build paths identify:

- **Jet-gpu** — GPU device and command-buffer infrastructure, including Vulkan hardware/software command-buffer and compute-command-buffer code.
- **Jet-draw** — rendering, render targets, stream/dynamic/static textures, post-FX and metashader management.
- **Jet-scene** — scene rendering, model GPU data, skinning, dynamic lights, impostors and scene/view support.
- **MetaShaderBuilder** — shader parsing, type/reflection and SPIR-V generation.

The strings identify engine modules and source paths; they do not provide the original source code. The few Unity-named strings found in the same library are limited to GLAds advertising callbacks and a `nativeIsUnityMode` helper; no Unreal engine markers were found. This is consistent with JetEngine being the primary game engine rather than Unity or Unreal.

## 3. Rendering and graphics reconstruction

### Graphics backends

Direct evidence includes Vulkan-related code, SPIR-V 1.6 references, Vulkan software and hardware compute command-buffer paths, and native dependencies on OpenGL ES 2, OpenGL ES 3 and EGL.

**Important distinction:** Vulkan backend code is present, but the acquired static evidence does not establish which backend is selected on a particular device or whether every Vulkan path is active in the shipped runtime.

### Shader architecture

The native binary contains 32 embedded Jet shader-resource paths. The recovered shader names and source-path indicators show:

- metashader generation and specialization;
- shader prewarming and cache/blob persistence;
- GPU skinning variants for position, normal and tangent vertex layouts;
- impostor rendering for solid and transparent geometry;
- impostor color/depth blit passes;
- dynamic-light assignment to froxels;
- cascaded shadow-map support;
- texture mipmap generation;
- temporal anti-aliasing indicators and post-processing.

### Froxel lighting

Embedded compute-shader text exposes a concrete implementation detail:

- froxel light assignment uses compute workgroups of 8 × 8 × 1 threads;
- the shader defines a maximum of 32 lights per froxel;
- light spheres are tested against froxel volumes before assigning light indices;
- multiple storage-buffer and texture/debug variants are present.

This is strong evidence for a clustered/froxel dynamic-lighting subsystem. It is not evidence of the exact runtime light budget on every device.

### Shader prewarming

JNI exports and Java/native bridge names expose a prewarming service with entry-point, scheduled and no-entry-point item paths, GPU-item setup, metashader prewarming and blob-to-disk flushing. This indicates that shader preparation is deliberately moved out of some interactive transitions and that shader data can be persisted. Actual timing and cache-hit rates require runtime profiling.

## 4. Gameplay, vehicle dynamics and physics interfaces

The native string table exposes 661 unique `::scripting::` interface entries, including 467 method-like entries across 48 method namespaces. These are useful names for locating the underlying native functions and understanding the game-design surface.

### Racer

Recovered Racer methods include:

- `GainNitroPoints`, `GetMaxNitroPoints`, `ResetNitroPoints`;
- `ActivateSpeederBoost`, `ActivateSpeederSlowDown`;
- `EnterDriftArea`, `ExitDriftArea`;
- `ForceFlatSpin`;
- `Wreck`, `Respawn`, `RespawnAt`;
- race completion/win state, lap, player identity and local/remote/multiplayer state;
- forced playback nitro-level setters and resetters.

These names establish distinct race-state and nitro/drift control interfaces. They do not reveal the numeric nitro accumulation equation or boost duration.

### Race

The Race interface exposes setup, race start/finish/cancel callbacks, synchronous race lifecycle callbacks, racer enumeration, racer count, race time, game-mode type, A-to-B mode, replay setup/start/recording and SmartDrive-tag controls.

### Dynamic collision and force generation

The DynamicCollision interface exposes:

- linear and angular velocity getters/setters;
- impulse application by force or speed;
- dynamic/kinematic mode switching;
- world/local position and rotation setters.

DynamicBreakable exposes impulse application and dynamic/kinematic state changes. ForceGenerator exposes enable/disable, loop state, position/rotation, strength multiplier and a separate strength multiplier for flat-spin behavior.

This is a meaningful mechanics surface: it shows that the game does not represent every collision object as a static scene prop. Dynamic collision and force-generation systems are available to gameplay scripts.

### Input and handling modes

The binary contains control labels for SmartDrive, TouchDrive, tap-to-steer, tilt-to-steer, manual controls, gamepad modes and steering-wheel modes. It also contains action labels for drift, left/right drift, nitro, perfect nitro, shockwave, flat spin, acceleration, braking and steering.

Relevant parameter-like strings include:

- `powerTrainThrottle`
- `powerTrainBrake`
- `inputThrottle`
- `steeringSensitivity`
- `driftTorqueWornMultiplier`
- `driftMu`
- `gripFallOffStart`
- `gripFallOffEnd`
- `steeringWheelPhysicsAngle_rad`
- `useCarVisualBrake`

Additional embedded build-path strings expose a separate `A9-gameplay-logic` layer, including:

- `PhysicsContext.cpp`
- `Cars/CarLogicComponent.cpp`
- `AI/AiDirectorBase.cpp` and `AI/AiDirectorTimeBased.cpp`
- `Multiplayer/Client/LocalCarPhysicsComponentProxy.cpp`
- `Multiplayer/Client/RemoteCarPhysicsComponentProxy.cpp`

The native binary also exposes adjacent game-specific layers:

- **A9-business-logic** — examples include `ServerDBDataFactory.cpp`, `UserStateSerialization.cpp`, `MultiplayerSeriesHelpers.cpp`, `VaultHelpers.cpp` and onboarding/social/calendar helpers.
- **A9-gameplay-server** — includes `Protocol/IssueRequestHelpers.cpp`.
- **A9-gameplay-common** — includes the multiplayer transport protocol header `A9.protocol.ServerController.h`.

This gives a stronger high-level decomposition: JetEngine handles generic rendering/scene infrastructure; A9-gameplay-logic handles the live simulation and AI; A9-business-logic handles game/account/progression state; A9-gameplay-server and gameplay-common expose the protocol/service boundary. The build-path strings do not reveal complete source files or prove server authority for every state variable.

Typed data-interface names include `ICarPhysicsDefData`, `ICarPreWorstPhysicsDefData`, `ICarHandlingTemplateData`, `ICarChassisDefData`, `ICarLogicDefData`, `ICarBehaviorDefData`, `ICarVisualDefData`, `ICarSoundDefData`, `ICarSkidTrailsDefData`, `ICarBackTrailsDefData` and `ICarCustomAnimationsDefData`, alongside traffic/police/camera/speeder car definitions. Track and replay interfaces are also present. This suggests a modular vehicle schema separating physics/handling from logic, behavior, visuals, sound and effects; the exact serialized schema still needs decoding.

Additional field-name evidence includes `tireWearParams`, `energyRegenerationPerSecondWhenDrifting`, `minEnergyPerPickup`, `optAngularVelocity`, `flatSpinDirection`, `optNitroLevel`, `isReversing`, `rammingPhase`, `maxEnergy`, `victimsUnderspeedCountdown`, `victimsMinSpeed`, `aggression`, `effectRadius`, `keepUpDuration`, `accumulated_time_s`, `isInvulnerableToHumanRacersDueToLag` and `slipstreamIntensity`. Racer role labels distinguish LocalPlayer, LocalAI, RemotePlayer and RemoteAI. Game-mode labels include Classic, TimeAttack, Chase, MoneyRun, Takedown, Collector, Drift, Endurance and Fighter.

The names `driftMu`, `gripFallOffStart` and `gripFallOffEnd` are consistent with explicit grip/drift tuning parameters, while `tireWearParams` indicates a tire-wear configuration surface. These are parameter names only: their units, values, update order and exact mathematical semantics are not established by the string table alone.

### Script-facing engine API surface

The 467 method-like entries are distributed across 48 scripting namespaces. The largest recovered groups are:

| Namespace | Method-like entries |
|---|---:|
| PostFX | 82 |
| Race | 27 |
| Racer | 27 |
| Garage | 21 |
| Movie | 19 |
| ForceGenerator | 14 |
| CameraWithTarget | 13 |
| DynamicCollision | 13 |
| GameplayGUI | 13 |
| PoliceVehicle | 13 |
| View | 13 |
| ParticleSystem | 12 |
| Tutorial | 11 |
| Sound | 10 |
| DynamicBreakable | 9 |
| Replay | 9 |

This exposes more than the core vehicle model: the scripting layer has substantial post-processing, camera, garage, cinematic/movie, particle, UI, tutorial, police, replay and sound interfaces. It is a broad gameplay integration surface on top of the native engine.

The PostFX interface explicitly exposes controls for bloom, bokeh, depth of field, color grading, film grain, god rays, rain drops, screen-space reflections, shockwave effects and tone mapping/eye adaptation. The replay interface exposes replay-camera selection, camera layers and playback-speed controls. The Movie interface supports play/pause/stop, seeking, looping and time-ratio control. The Garage interface exposes custom car animations and moving-part animation controls. These are callable script interfaces, not merely shader-name guesses.

These names are search anchors for the native-function pass. They do not establish parameter values or the exact mathematical meaning of each field.

### What is not yet reconstructed

The current static evidence does not yet recover:

- the actual vehicle rigid-body integration scheme;
- tyre slip-angle and grip curves;
- lateral/longitudinal force equations;
- mass, centre-of-mass and inertia tables;
- suspension spring/damper coefficients;
- aerodynamic drag/downforce coefficients;
- drift steering and grip interpolation;
- nitro charge, consumption and boost curves;
- collision solver settings or contact material coefficients.

Those require Ghidra decompilation of relevant native functions, decoding of the vehicle configuration payloads and, ideally, authorized runtime measurements.

## 5. Audio and vehicle sound systems

The `so.apk` split contains `assets/so.pack`, a 442,530,694-byte ZIP container. Its inner archive contains 78 extensionless entries and approximately 442.5 MB expanded data. The first-pass scan found GZIP and ZLIB signatures in some payloads.

### Voxarch music archive — directory decoded

One inner entry begins with the Gameloft `Voxarch1` signature. Its version-1 header, name-offset table and file records were decoded from the preserved first-megabyte sample, without needing to extract the full music payload. The resulting directory contains:

| Entry type | Files | Total payload bytes |
|---|---:|---:|
| `.mpc` | 98 | 193,334,409 |
| `.vxn` | 48 | 160,037,642 |
| `.voxdata` | 1 | 40,082 |
| **Total** | **147** | **353,412,133** |

The containing Voxarch entry is 353,427,053 bytes; the remaining bytes are its directory/header and other container structures. Reckon now records each embedded filename, payload size and offset.

The `.vxn` files are not ordinary flat audio files. The VGMStream VXN parser documents the Gameloft structure as a chunked container with `Afmt`, `Segm` and `Data` chunks, plus optional playlist/transition metadata (`Plst`, `Stat`, `Trsn`, `Grps`, `Gprs`). Each segment has an offset, size and sample count. For Asphalt 9, that parser identifies codec `0x0800` as Musepack. This supports a segmented/loopable music system with playlist transitions rather than a single fixed soundtrack stream.

Format references: [Voxarch directory parser](https://github.com/anderlli0053/quickbms_scripts/blob/4b1dc12d721a98fcb284de98d91d651795c6daad/2/voxarch.bms) · [VGMStream Gameloft VXN parser](https://github.com/vgmstream/vgmstream/blob/cd98dc3337de202a7bf641a3e6e718546f1ecb99/src/meta/vxn.c).

### Voxpack audio configuration

The embedded `music.voxdata` file begins with `Voxpack1`. Its readable schema and configuration strings expose a proprietary Gameloft audio configuration layer. Recovered groups include:

- `CAR_MAIN`, `CAR_NPC`, `ENGINE_MAIN`, `ENGINE_NPC`, `CAR_ENGINE_VXVS` and `CAR_CHASSIS`;
- `MUSIC`, `CINEMATIC`, `EPIC`, `AMBIENCE`, `Passby`, `IMPACT`, `TIRE`, `DRIFT`, `SKIDS`, `BRAKE`, `SURFACES` and `TRANSITION`;
- gameplay/UI categories for nitro, pickups, respawn, impact, multiplayer transitions and HUD.

The schema includes sound/wave/bank/pack links, priority and voice-stealing policies, loops and playlists, random selection/probability, cooldowns, 2D/3D modes, actor-relative positioning, reference/max distance, rolloff, volume and pitch variation, fade-in/fade-out, random offsets, delay, reverb-related snapshots, enhanced-3D controls and per-bus volume sliders. Buses include master, aux1–aux5, SFX, engine and music.

This is direct evidence of a structured sound system with spatialized audio, layered engine groups, playback prioritization and adaptive music configuration. The file also contains `Asphalt_9`, `iPhone`, and `VoxCreatorStamp` metadata, including a 2026-11-20 stamp with tool version 0.1.4.6368. This records the embedded audio-authoring metadata; it does not establish the exact export pipeline used for every sound asset. The full Voxpack binary schema and all object records are not yet decoded.

### Vehicle engine soundbanks

The `Vxvs` samples have now been partially decoded beyond their headers. Across 29 sampled soundbank prefixes:

- 29 distinct vehicle-name prefixes and 248 distinct engine-sound labels were recovered;
- 538 complete embedded RIFF/WAVE segments were parsed, with 9 additional RIFF segments truncated only by the 1 MiB sample boundary;
- all 538 complete segments are mono and 4-bit ADPCM;
- format tag 17 (IMA ADPCM): 357 segments;
- format tag 2 (Microsoft ADPCM): 181 segments;
- sample rates: 432 segments at 32 kHz and 106 at 44.1 kHz;
- block alignment: 1024 or 2048 bytes.

The Vxvs structure exposes `Segm`, `Cfgs`, `Conf`, `Cfgx` and `Data` markers. The segment table is now decoded for all 29 sampled prefixes: 27 use version 0.1.0 with 36-byte records, and two use version 0.0.4 with 32-byte records. Together they contain 586 segment records. Every sampled bank defines three configuration sets: `normal`, `NPC` and `Turbo`. The segment records carry IDs, type codes, sample rates, data-relative offsets, RIFF sizes, sample counts and gain values.

Across those segment records, 442 use 32 kHz and 144 use 44.1 kHz. Their summed sample-count duration is 1,461.572 seconds (24 minutes 21.6 seconds) if every indexed segment is counted once; this is an inventory total, not the soundtrack's runtime duration. The segment table records type codes 2 and 3. Cross-referencing segment offsets against the embedded WAVE headers shows code 2 strongly correlates with IMA ADPCM and code 3 with Microsoft ADPCM, but there are exceptions in the sampled records; the field should therefore remain a segment-type indicator rather than being treated as a definitive codec enum.

Individual WAVE segments contain `fmt`, `fact`, `voxa` and `data` chunks. In the preserved 1 MiB sample prefixes, 538 complete RIFF/WAVE chunks were parsed and nine additional chunks were cut off by the sample boundary. The 538 complete chunks are all mono, 4-bit ADPCM: 357 IMA ADPCM and 181 Microsoft ADPCM. Their sample rates are 432 at 32 kHz and 106 at 44.1 kHz; block alignment is 1,024 or 2,048 bytes.

The embedded labels include idle, on-load, off-load, startup, clutch, gear-change effects, turbo dump, turbo hiss and turbo whine, plus envelope names. The three configuration records align with three Conf blocks: the normal/NPC blocks expose startup, clutch, idle and on/off-load samples, while the Turbo block additionally exposes turbo dump, hiss and whine layers. This is strong evidence for per-vehicle, state-layered engine audio with separate normal/NPC/turbo configurations rather than one generic engine loop. The exact transition rules, RPM/throttle mapping and envelope curves still need decoding.

The native scripting surface exposes a Sound subsystem with 2D/3D playback, fading, stop-all, audio snapshots and reverb activation/deactivation. A `VehicleEffectDef` data interface is present. This ties the soundbank/configuration layer to gameplay scripts, although the exact engine RPM/throttle-to-audio mapping is not yet recovered.

## 6. Content delivery and asset layout

The acquired bundle contains 14 APK splits:

- one base application APK;
- ARM64 and density configuration splits;
- eleven asset-pack splits: `gin`, `lm`, `main`, `mdc`, `mde`, `obb`, `prb`, `sk`, `so`, `tex` and `tex_lowres`.

The asset-pack manifests contain install-time delivery markers. Native exports include Play Asset Delivery manager functions for requesting pack information/downloads, querying download state, obtaining pack locations and requesting removal.

The initial inventory found 41,472 packaged asset files and 3,838,579,119 expanded asset bytes. Large groups include:

| Group | Files | Expanded bytes |
|---|---:|---:|
| tex | 8,759 | 874,485,741 |
| sk | 23 | 492,284,071 |
| mdc | 394 | 453,137,231 |
| mde | 14,021 | 441,451,931 |
| so.pack | 1 | 442,530,694 |
| gin | 2,467 | 404,624,360 |
| lm | 1,079 | 317,772,116 |
| main | 2,777 | 229,059,299 |
| prb | 1,107 | 166,325,027 |
| tex_lowres | 10,728 | 6,301,693 |

Most asset names are extensionless and hash-like. That explains why the first known-extension PIG/Clara/PVR parsers returned no useful model or track inventory: the asset-selection logic has not yet decoded the hashed group formats. It does not mean that the game contains no models, tracks or textures.

## 7. Game services and networking

The native library includes Asio, TLS and WebSocket++ indicators, along with GameAPI JNI bridges. A serialized request-name registry contains 396 distinct service request names.

The largest identifiable event families are:

| Request family | Names |
|---|---:|
| Gauntlet | 32 |
| Roguelike | 21 |
| Championship | 20 |
| Party | 18 |
| MultiplayerSeries | 14 |
| Tournament | 8 |
| Club | 6 |
| Season | 6 |
| Maintenance | 5 |
| Onboarding | 4 |
| Career | 3 |

The registry also exposes car purchases, upgrades, Evo Tuning parts, blueprint conversion, rewards, vaults, sponsorships, black-market operations, clubs, progression, offers and event currencies. The Roguelike family includes mission lifecycle, race start/finish, health recovery, revives, alert levels, perk generation/rerolls, tech purchases and minesweeper-tile operations. This is a substantial server-backed game-services surface, not merely a multiplayer matchmaking client.

These names show the breadth of the service integration layer. They do not establish whether a particular gameplay variable is server-authoritative, the exact network message schema, anti-cheat checks or latency compensation. Those questions require function-level analysis and authorized runtime observation.

## 8. Reconstruction status and next technical passes

| Area | Current evidence | Remaining gap |
|---|---|---|
| Engine identity | JetEngine and module build paths identified | Recover module boundaries and native call graph |
| Rendering | Backend indicators and shader resources identified | Function-level pipeline and device selection |
| Vehicle dynamics | Racer, Race, collision and force APIs identified | Equations, parameters and vehicle records |
| Audio | Voxarch index, VXN/Musepack structure, Voxpack schema and Vxvs ADPCM segments partially decoded | Complete Voxpack object graph and Vxvs configuration/trigger curves |
| Content delivery | 14 splits and install-time asset packs inventoried | Decode extensionless pack formats |
| Networking | Service/request names and transport indicators identified | Message schemas and authority model |
| Native pseudocode | Ghidra pipeline exists | Previous run's exporter had API compile errors; corrected exporter is being rerun |
| Managed code | Best-effort JADX output and class index produced | JADX exited with errors; reconstruction is incomplete |

### Integrity and tooling caveats

The acquired bundle MD5 did not match the third-party listing's claimed MD5, although the pinned base APK SHA-256 matched. The split APKs shared one signing-certificate fingerprint. A matching certificate across splits establishes bundle consistency, not independent proof of publisher identity.

JADX produced a partial reconstruction and exited with code 3, reporting 913 errors. Ghidra's first attempt did not produce function pseudocode because the exporter used an outdated task-monitor method and analysis timed out. The task-monitor API has been corrected and a new Ghidra workflow has been started; its output must be inspected before claiming native-function reconstruction is complete.

**Current conclusion:** The native engine can now be identified as Gameloft's JetEngine stack, with concrete rendering, scripting, collision, force-generation, race-service and asset-delivery interfaces mapped. The next limiting factor is no longer acquisition; it is decoding hashed asset payloads and completing native function-level analysis to recover actual physics equations and parameter tables.
