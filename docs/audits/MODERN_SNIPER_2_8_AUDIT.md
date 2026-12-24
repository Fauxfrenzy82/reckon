# Modern Sniper 2.8 — Technical and Mechanics Audit

**Target:** Modern Sniper  
**Package:** com.xs.armysniper  
**Version:** 2.8 (versionCode 20)  
**APK SHA-256:** 552b13912937b95e939520a61ccfa9dc6afef512a9a7ee8d7ee90ae4c1531a2a  
**APK size:** 11,588,297 bytes  
**Analysis date:** 2026-12-24  
**Method:** Static APK inventory, manifest/signature inspection, DEX reconstruction with JADX, native ELF/export/string inspection, asset-format inspection and direct review of game-specific classes.

> This is a static reverse-engineering audit. The APK was not executed in an emulator or on a device. Runtime performance, real-world offline behaviour, device compatibility and the suspected collision defect below still require controlled runtime tests.

## Executive finding

Modern Sniper is not a small open-world 3D game. It is a carefully constrained, offline-first **sniper-gallery game** built with **LibGDX**. Its apparent realism comes from combining a small number of photorealistic background textures mapped onto very low-polygon 3D scene meshes, one reusable animated human model with multiple texture variants, a limited set of foreground props, authored enemy paths, and a 2D interface layered over a controlled 3D camera.

The APK contains the campaign data, scene assets, models, textures, sound and game logic locally. It does not need to download its world before play. Ads, analytics-related services and purchases are separate online-facing features.

The main technical discovery is the asset economy: six scene environments, one principal rigged enemy model, seven weapon definitions, 70 campaign progression records, a small set of reusable prop models and compact level-placement files produce a much larger apparent game than the raw asset count suggests.

## 1. Artifact identity and package structure

| Measure | Observed result |
|---|---:|
| APK file size | 11,588,297 bytes |
| ZIP entries | 449 |
| Expanded ZIP content | 18,176,436 bytes |
| Overall compression ratio | 1.579 |
| DEX files | 2 |
| DEX version | 035 |
| Native libraries | 2 |
| Native ABI | arm64-v8a only |
| Embedded OGG files | 38 |
| JPEG files | 52 |
| PNG files | 124 |
| OBJ models | 13 |
| G3DJ models | 9 |
| G3DB models | 1 |
| Level data files | 79 |
| Nested archives / OBB-like payloads | None detected |

The largest individual APK entry is classes.dex: 6,839,436 expanded bytes and 2,758,764 compressed bytes. The two DEX files together account for 7,468,788 expanded bytes. The two native libraries are libgdx.so and libMatrix4SSE.so.

The APK signature verifies under the Android signing verifier for v1, v2 and v3 schemes. The signer certificate subject is CN=FruitsMobile. Its SHA-1 fingerprint matches the fingerprint recorded by the acquisition listing. A Google Play source-stamp record is present. This establishes signature integrity for the acquired artifact, but does not independently authenticate the publisher relationship between the store brand and certificate subject.

### Manifest and compatibility

- Package: com.xs.armysniper
- Version: 2.8, versionCode 20
- Minimum Android SDK: 14
- Target SDK: 35
- Declared OpenGL ES minimum: 1.1
- Native binaries packaged: arm64-v8a only
- installLocation: prefer external
- Android backup: enabled

The manifest requests Internet, network-state, Wi-Fi-state, Google Play Billing, advertising ID, wake lock and foreground-service permissions. It does not request camera, microphone, location or contacts permissions.

**Compatibility caveat:** although the manifest declares a very low minimum Android API, this exact APK contains native binaries only for arm64-v8a. A 32-bit-only device cannot load those native libraries. The minimum SDK declaration should therefore not be interpreted as universal support for every Android 4.0-era device.

## 2. Engine and rendering architecture

### 2.1 Engine identification

The game uses the LibGDX Java framework and its Android native runtime. Evidence includes:

- com.badlogic.gdx game, screen, input, asset and graphics classes.
- ModelBatch, ModelInstance, AnimationController, SpriteBatch and Stage.
- G3dModelLoader with JsonReader and UBJsonReader.
- ObjLoader for OBJ assets.
- libgdx.so in the APK.

This is not a Unity or Unreal project. The application implements its own game-specific scene, enemy, camera, collision and mission systems on top of LibGDX.

The main play screen renders the 3D world first, then updates and draws the 2D Scene2D stage. The interface uses a logical 800 × 480 viewport and is scaled to the device.

### 2.2 The background realism technique

The six scene environments are the most important explanation for the game's visual quality per megabyte.

The APK contains 1024 × 1024 JPEG environment images, including paired left/right images for some scenes. These images are mapped onto small G3DJ meshes. Inspection of the nine G3DJ scene files found mesh components with approximately 95–252 vertices and 27–82 triangles each. The inspected background meshes use position and texture-coordinate attributes; they do not carry the full normal/lighting data expected of a detailed physically lit environment mesh.

This is a photographic or painted-texture environment strategy: the visual complexity is predominantly in the image, while the geometry provides perspective, depth placement and collision context.

The player does not freely traverse a large city. The camera occupies a designed firing position and can rotate within controlled limits. That allows the artist to choose exactly what the player sees and avoid building unseen streets, interiors, distant buildings or continuously simulated traffic.

The scene system is therefore closer to a set of textured 3D dioramas than an open-world city.

### 2.3 Characters and asset reuse

Enemy.java declares 16 enemy types:

- Four common variants.
- Twelve boss variants.

The code loads the shared enemy01.g3db model and changes material textures for the different enemy types. Boss variants use alternative head, body, arm and leg textures. Optional accessories include bags, hats and helmets.

This means the game does not need 16 separate full character meshes. A shared rigged model, a set of texture atlases and material substitutions create visual variety at a fraction of the storage cost.

The game code references animation clips for walking, running, holding, attention, taking cover, attacking in four directions, hurt movement and several death/fall animations. Enemy body-part hitboxes are attached to named skeleton bones.

### 2.4 Lighting, shadows and effects

The inspected rendering path uses ModelBatch for the scene, enemy and prop layers, followed by effects, markers and shadows. The shadow system is particularly economical:

- A shadow is a four-vertex, six-index quad.
- It uses a transparent textured material.
- The quad is positioned relative to an enemy or prop.
- Circular and rectangular shadow textures are used.

This is not a full real-time shadow-map system. It is a textured contact-shadow approximation.

World3d constructs a DirectionalLight environment object, but the visible ModelBatch render calls inspected in the draw path do not pass that environment to the rendered instances. Dynamic directional lighting is therefore not established by the inspected path. The strong environmental illumination is consistent with much of the shading being carried by the source textures.

Explosions, muzzle flashes, gunfire, hit effects, screen shake, sound and camera motion provide additional feedback. The bucket explosion has a 1.5-second effect lifetime and affects live enemies within a 15-unit radius.

## 3. Why the APK is only about 11.6 MB

The small size is not a miracle compression format. It is the result of strict content and simulation boundaries.

### 3.1 Asset budget

The APK's asset inventory is dominated by:

- 124 PNG files: about 3.76 MB.
- 52 JPEG files: about 3.07 MB.
- 38 OGG audio files: about 721 KB.
- 13 OBJ files: about 213 KB expanded.
- 9 G3DJ files: about 67 KB expanded.
- 1 G3DB file: about 703 KB expanded.

The game also bundles 79 compact level data files. Their combined expanded size is approximately 1.12 MB. They describe scene placement, enemy placement, paths, ranges, spawn behaviour and mission parameters rather than containing a unique world mesh for every mission.

#### Asset budget by directory

The 240 files under assets/data total 9,337,401 expanded bytes:

| Directory | Files | Expanded bytes |
|---|---:|---:|
| audio | 38 | 720,955 |
| editdata | 3 | 47,991 |
| level | 79 | 1,118,902 |
| model | 13 | 834,829 |
| scene | 10 | 148,489 |
| texs | 66 | 3,453,462 |
| ui2d | 31 | 3,012,773 |
| **Total** | **240** | **9,337,401** |

Nine 1024 × 1024 scene-background JPEGs occupy 2,354,229 bytes. Some scene IDs use left/right background panels; the six playable scene IDs therefore do not correspond to only six image files.

### 3.2 Reuse instead of duplication

The same six environments are reused across many missions. The same enemy rig is reused across common enemies and bosses. Weapon definitions use data arrays rather than separate simulation code for every weapon. The 2D interface uses texture atlases.

### 3.3 Controlled scene complexity

The player does not need an open-world renderer, large-scale streaming, complex traffic simulation, world-scale physics, or a large crowd of simultaneously active enemies. The active enemy cap is six. Most environmental objects are static, and interactions are implemented only for selected objects.

### 3.4 Local loading and disposal

Resource3d registers common assets separately from level-specific assets. When a new level is loaded, it disposes the previous dynamic model and texture collections and loads the assets required for the new level. This limits the amount of level-specific content retained at once.

**Conclusion:** the game spends its storage budget on a small set of high-value images, character textures, sound and a few reusable models. It does not spend that budget on a large general-purpose world.

## 4. Mission and progression system

### 4.1 Campaign size

The internal LevelInf table contains 70 progression records. SettingData also declares 70 campaign levels. The APK includes 79 separate level configuration files; three files named 0_1, 0_2 and 0_3 are special layouts, while six additional configurations are not resolved to independent progression slots by the current mapping.

The publisher's store listing describes 50+ missions. The internal data table therefore contains 70 campaign progression entries, a more precise count than the store's rounded marketing description.

The 70 campaign entries are distributed as follows:

| Mode ID | Mode | Campaign records |
|---:|---|---:|
| 0 | Wipeout | 24 |
| 1 | Strike | 12 |
| 2 | Assassinate | 13 |
| 3 | Survive | 9 |
| 5 | Bonus | 4 |
| 6 | All Silence | 4 |
| 7 | Power Challenge | 4 |
| | Total campaign records | 70 |

Endless is mode 4 and is handled separately from the 70 campaign records.

The six scene IDs are reused across the campaign: scene 1 has 12 records, scene 2 has 11, scene 3 has 13, scene 4 has 11, scene 5 has 11 and scene 6 has 12.

### 4.2 What each mode actually does

**Wipeout:** eliminate a required number of enemies before the timer expires. The level also checks player health.

**Strike:** eliminate enemies until the specified boss is encountered, then kill that boss. If the specified target escapes, the mission fails.

**Assassinate:** eliminate the specified target before it escapes. This has a target-specific success/failure condition.

**Survive:** stay alive until the timer ends. The objective is survival, not clearing the entire enemy set.

**Endless:** survive successive enemy stages. The current stage advances after ten kills. The game records the longest survival time and raises enemy difficulty up to its configured cap.

**Bonus:** shoot fleeing enemies within a timed window for additional rewards.

**All Silence:** eliminate all required enemies without being detected. Detection is a failure condition.

**Power Challenge:** duel elite enemies in sequence and survive.

The game therefore has several different objective evaluators rather than one generic kill-count mission loop.

### 4.3 Level data is authored

A level configuration carries the camera position/direction, camera view angle, scene ID, time limit, target kill count, refresh timing and instance definitions. Instance definitions can include:

- Enemy type and attack type.
- Spawn delay and visibility type.
- Region and activity range.
- Hide behaviour.
- Movement paths.
- Run-away endpoint.
- Refresh type and refresh-point data.
- Scene props and collision objects.

This is a data-driven mission system. Designers can create a new encounter by changing configuration data and reusing the same scene and enemy assets.

## 5. Aiming, shooting and hit detection

### 5.1 Camera and zoom

The camera has a normal field of view of 15 degrees and a scoped field of view of 5 degrees. Weapon-specific field-of-view scale factors alter the effective zoom between weapons. Touch dragging rotates the camera within approximately 30 degrees horizontally and 20 degrees vertically; this is not free-flight movement.

### 5.2 Breath-hold stabilisation

Shake8Type generates a periodic sinusoidal camera sway. The default sway radii are 0.4 and 0.2 with a velocity of 100. Breath-hold reduces the radii to 0.1 and 0.05 and reduces the velocity to 50. A stronger hold state freezes the sway at zero.

This is a deliberately simple but effective simulation of breathing-induced aim movement. It gives the player a reason to time shots and use breath control without needing a complex physiological model.

### 5.3 Shot model: visual projectile, ray-based collision

Shot is a ModelInstance with a direction and position. Its update translates it linearly along the direction vector. The active collision path, however, constructs a ray from the camera position along the shot direction and tests that ray against enemies and scene objects.

This is not a gravity-driven ballistic system. The inspected code does not implement bullet drop, wind drift, air resistance or a projectile trajectory affected by gravity. The visible shot object supplies a projectile/tracer effect; the hit decision is made by ray intersection.

This is an important distinction: the game feels like a sniper simulator, but its core hit calculation is closer to a camera raycast than a physical bullet simulation.

### 5.4 Body-part hitboxes and damage

Enemy hit detection uses oriented bounding boxes associated with skeleton bones. The code identifies the neck/head region, chest region and other body parts.

The damage formula is explicit:

- Head: approximately 2 × (weapon attack power − head defence).
- Chest/body: approximately 1 × (weapon attack power − body defence).
- Other body parts: approximately 0.5 × (weapon attack power − other defence).
- Minimum damage is clamped to 12.5% of the enemy's total health.
- Damage is capped at the enemy's remaining full-health value.
- A head hit against an enemy with zero head defence can be an immediate kill.

The game therefore has more than a generic hit/miss test. It classifies the body region and applies different damage multipliers. The static balance data contains 16 enemy base-stat rows and 70 level-scaling rows. Campaign enemies scale with the campaign level; Endless mode raises enemy level by stage and caps it at level 49.

### 5.5 Destructible objects

The shot ray is also tested against windows, boxes, cars, scene geometry and explosive buckets. Breakable objects in front of the nearest non-breakable object can be processed before the shot is stopped by the solid obstruction. Buckets produce a larger explosion and can damage enemies within 15 world units.

This creates tactical environmental shooting without a general-purpose physics engine.

## 6. Enemy AI and stealth

### 6.1 Enemy state machine

Enemy behaviour is implemented as a finite-state system with states for walking, holding, running, attention, taking cover, attacking in four directions, hurt, hurt-walk and several death/fall animations.

The game does not show evidence of a general-purpose navigation mesh or open-world path planner. Instead, each level supplies movement paths, activity regions, hide points and run endpoints. The enemy can follow random, determined-return or determined-cycle walking patterns.

Hide behaviour includes:

- Random cover selection.
- No movement / immediate attack.
- Optimised cover-path selection.
- A determined authored path.
- Running toward an escape endpoint.

The BlockRangeManager is used to calculate cover/hide paths around configured obstacles. This is a bounded, authored AI system designed for small encounters.

### 6.2 Enemy population and performance budget

EnemyManager uses the following explicit limits:

| Parameter | Value |
|---|---:|
| Pre-created enemy instances | 7 |
| Maximum active enemies | 6 |
| Minimum active threshold for immediate refresh | 2 |
| Maximum new enemies per refresh batch | 3 |
| Bone-update scheduling span in the non-GL20 fallback | 3 render cycles |

Enemies are pooled and reused rather than continually constructed. Spawn points and refresh timers control the flow of the encounter. Refreshing is gated by kill counts, alert state and the active-enemy cap.

This is a major reason the game can maintain a convincing encounter on low-end hardware: it never attempts to simulate a city full of autonomous agents.

### 6.3 Alert propagation

The stealth logic has several layers.

1. A shot without a valid muffler causes the gun-sound handler to alert all active enemies.
2. With a valid muffler, the immediate all-enemy sound alert is skipped.
3. A separate post-shot detection check still runs probabilistically: 80% in daytime and 30% at night.
4. That check tests whether an enemy intersects the shot ray or is close to the nearest blocking surface.
5. When an enemy is alerted, the alert can propagate to other active enemies.
6. When an enemy dies, the game checks whether another enemy is close enough or has a clear view to discover the death.

A silencer therefore reduces the sound-based alert but does not guarantee stealth. The line-of-fire, proximity and corpse-discovery checks still matter.

In All Silence mode, an alert triggers the discovery failure path.

### 6.4 Enemy attacks and player defence

Enemy attack strength, hit probability, double-damage probability, movement speed, health and defence are derived from a per-enemy base-data row multiplied by a level factor.

Danger increases over time. The code defines danger thresholds at 25 and 60 seconds and accuracy increments of 0.2 and 0.5. Enemy attacks can deal 1.5× their normal attack power when the double-probability check succeeds.

The player begins with 100 health. Successful enemy hits reduce health after applying player defence. Armour durability is consumed when damage is received. Crouching multiplies incoming hit probability by 0.5, so it halves the chance of being hit; it is not merely a visual posture.

## 7. Weapons, upgrades and economy

The weapon system contains seven weapon definitions. Each weapon has four independently upgradeable properties:

1. Power.
2. Magazine size.
3. Fire rate.
4. Stability.

The property table is dimensioned as seven weapons × four properties × five levels. Each weapon also has its own reload time and field-of-view scale factor.

The economy includes ordinary money, premium bullion, armour, ammunition, health recovery and muffler/silencer consumables. The data contains six armour goods and nine consumable entries across ammunition, health recovery and muffler categories. A constructed weapon uses five gun parts.

The campaign energy system has a maximum of 25 energy. It regenerates one energy every 360 seconds (six minutes). The 70 campaign records use an energy cost of five, so a full energy bar supports five standard campaign entries before waiting or replenishing. Energy state and timestamps are persisted locally, with wall-clock fallback logic to restore elapsed regeneration after the app is closed.

There is also a 48-hour introductory goods offer. The code tracks its expiry and hides the offer when it expires; this is a limited-time store offer, not a 48-hour limit on playing the game.

## 8. Why the game works offline

The core game loop is local:

- All six scenes and their image textures are inside the APK.
- All 79 level configuration files are inside the APK.
- The enemy model, weapon/prop models, UI atlases and audio are inside the APK.
- Mission logic, enemy state machines, raycasts, collision and scoring execute in the app.
- Player progression is stored locally through Android SharedPreferences-backed settings.
- Energy regeneration is calculated locally from elapsed time and persisted timestamps.

No OBB, nested asset archive or separate content pack was found. No remote mission-content delivery path was identified in the inspected game-specific code.

The APK nevertheless requests Internet and network-state permissions. It includes Google Mobile Ads and Doodle advertising integration, advertising-ID permissions and Google Play Billing 7.1.1. These services support advertisements and purchases, not the core mission simulation.

The game sets its internal Setting.online flag to true during activity creation. That assignment is unconditional and should not be treated as evidence that a live server connection is required.

**Conclusion:** offline play is technically credible because the actual game world and mission logic are bundled locally. Internet access is for optional monetisation and platform services.

## 9. Native code and CPU optimisation

The APK contains two native libraries, both for arm64-v8a:

| Library | Size | Role |
|---|---:|---|
| libgdx.so | 428,416 bytes | LibGDX native runtime |
| libMatrix4SSE.so | 6,608 bytes | Custom JNI bone/matrix calculation |

libMatrix4SSE exports the JNI entry point Java_com_sniper_util_Matrix4SSE_caculateBone. The Java-side Matrix4SSE helper is integrated into a modified LibGDX VertexBufferObject skinning path. The game enables this path through isUseNative_Matirx4.


Matrix4SSE exposes a bone-calculation entry point. The Java-side Matrix4SSE helper is integrated into a modified LibGDX VertexBufferObject skinning path. The game enables this path through isUseNative_Matirx4.

This is not a second rendering engine. It is a native acceleration path for skeletal vertex/bone calculations. The small library is an optimisation around the character animation pipeline.

Other important CPU/memory strategies include:

- Six active enemies maximum.
- Enemy object pooling.
- Shot pooling.
- Reuse of common character and prop models.
- Per-level asset loading and disposal of previous dynamic assets.
- Simple ray/OBB collision rather than general physics.
- Textured quad shadows.
- Static image backgrounds.
- Limited number of simultaneously active effects.

## 10. Engineering findings and defects to verify

### Finding A — Potential box collision index defect

In the decompiled World3d.checkCollision_shotAndBox method, an inner loop iterates with index i2 but retrieves box.renderObbs.get(i), where i is the outer box index. The likely intended expression is box.renderObbs.get(i2).

If the decompiled expression reflects the original bytecode, this can cause the wrong OBB to be checked repeatedly or an index-out-of-range error when the outer box index exceeds the OBB count. This is a high-priority runtime test candidate, not a confirmed user-visible failure.

### Finding B — Redundant enemy hitbox intersection

In Enemy.checkIntersect, the attack-state branch invokes the same RenderOBB.intersectRay call twice in a boolean AND expression. The second call appears redundant. It may be harmless but is unnecessary work in a hot collision path.

### Finding C — Directional-light object is not used in the visible render path

World3d creates a DirectionalLight and Environment, but the inspected draw path calls ModelBatch.render on instances without passing that Environment. The shadow implementation is a textured quad, not a shadow map. This supports the conclusion that the game's visual shading is primarily texture-driven.

### Finding D — Static analysis cannot prove runtime frame rate

The APK structure and source show several optimisations, but no FPS, memory, battery or thermal measurements were taken. Performance claims must be tested on real hardware at multiple resolutions and device classes.

## 11. What the game is and is not

| Capability | Audit conclusion |
|---|---|
| Photorealistic-looking environments | Yes, largely through image textures and composition |
| Animated 3D human enemies | Yes, rigged shared model with animation clips |
| Multiple enemy types | Yes, 16 logical types from one shared model and texture variants |
| Scripted cover and movement | Yes |
| Body-part damage | Yes, bone-associated OBB hitboxes |
| Stealth and alert propagation | Yes, rule-based and probabilistic |
| Destructible props and explosive barrels | Yes |
| General-purpose open world | No |
| Large crowds of active AI agents | No; active cap is six |
| Physical bullet trajectory | Not in the inspected collision path |
| Wind, gravity and bullet drop | Not found |
| Full dynamic shadow maps | Not found; textured shadow quads are used |
| Server-hosted mission content | Not found |
| Core offline campaign | Supported by local assets and logic |

## 12. Relevance to Reckon and future game analysis

Modern Sniper should become a permanent benchmark for these Reckon capabilities:

1. Identify engine/framework from DEX packages and native libraries.
2. Inventory all asset families and measure compressed versus expanded size.
3. Parse G3DJ/G3DB/OBJ model formats and extract mesh/triangle counts.
4. Parse texture dimensions and identify shared texture atlases.
5. Parse level configuration formats and derive mission/mode distributions.
6. Reconstruct finite-state enemy logic and spawn/refresh rules.
7. Trace raycast, collision and damage formulas.
8. Detect local persistence versus network-dependent features.
9. Inspect native JNI calls and identify CPU acceleration paths.
10. Generate evidence-linked reports that distinguish observed code from inference.

The next useful generalisation is to move the asset, level-data and mechanics extractors out of the Modern Sniper target workflow and into reusable Reckon game-analysis modules. Modern Sniper is an excellent low-footprint 3D benchmark because its rendering, AI, asset reuse and offline architecture are all visible in a relatively compact APK.

## Appendix A — Main code paths reviewed

The audit is based primarily on these reconstructed classes in the workflow artifact:

- com/sniper/main/ArmySniperGame.java
- com/sniper/main/DoodleActivity.java
- com/sniper/screen/PlayScreen.java
- com/sniper/resource/Resource3d.java
- com/sniper/resource/Setting.java
- com/sniper/resource/SettingData.java
- com/sniper/resource/DataStr.java
- com/sniper/level/Level.java
- com/sniper/level/LevelInf.java
- com/sniper/world3d/World3d.java
- com/sniper/world3d/Enemy.java
- com/sniper/world3d/EnemyManager.java
- com/sniper/world3d/Shot.java
- com/sniper/world3d/ShotManager.java
- com/sniper/world3d/Cam3d.java
- com/sniper/world3d/Shadow.java
- com/sniper/world3d/ShadowManager.java
- com/sniper/util/Shake8Type.java
- com/sniper/util/Matrix4SSE.java
- com/sniper/world2d/Army.java
- com/sniper/world2d/Energy.java
- com/sniper/world2d/ShopData.java
- com/badlogic/gdx/graphics/glutils/VertexBufferObject.java

## Appendix B — External cross-checks

External gameplay descriptions are useful corroboration but are not substitutes for the version 2.8 binary:

- Google Play listing: Modern Sniper, package com.xs.armysniper — https://play.google.com/store/apps/details?id=com.xs.armysniper
- MobyGames game record — https://www.mobygames.com/game/77911/modern-sniper/
- Level Winner gameplay guide — https://www.levelwinner.com/modern-sniper-cheats-tips-strategy-guide/

The public descriptions document timed missions, weapons, upgrades, headshots, stealth, enemy alerting and explosive objects. The version 2.8 code review independently confirms many of these systems and adds implementation detail.

---

**Final assessment:** Modern Sniper achieves its visual impact through authored composition and aggressive scope control, not through a large or physically complete simulation. Its most reusable engineering lessons are photographic texture mapping on simple geometry, shared rigged character assets, data-driven encounter layouts, bounded enemy populations, ray-based interaction, textured shadow approximations, local asset loading and selective native acceleration.
