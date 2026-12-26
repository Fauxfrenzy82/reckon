#!/usr/bin/env python3
"""Evidence-led static reconstruction of Asphalt Legends' native engine surface."""
from __future__ import annotations
import argparse, collections, hashlib, json, pathlib, re, struct, subprocess
from typing import Any

API_RE = re.compile(r"^::scripting::([A-Za-z0-9_]+)(?:::(.*))?$")
SHADER_SUFFIXES = (".jshader", ".ijshader")

def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def strings(path: pathlib.Path) -> list[tuple[int, str]]:
    run = subprocess.run(["strings", "-a", "-n", "5", "-t", "x", str(path)],
                         check=True, capture_output=True, text=True, errors="replace")
    rows = []
    for line in run.stdout.splitlines():
        m = re.match(r"^\s*([0-9a-fA-F]+)\s+(.*)$", line)
        if m:
            rows.append((int(m.group(1), 16), m.group(2)))
    return rows

def uniq(values: list[str], limit: int = 500) -> list[str]:
    return sorted(set(values))[:limit]

def parse_vxvs_wave(buf: bytes, offset: int) -> dict[str, Any] | None:
    if buf[offset:offset + 4] != b"RIFF" or offset + 12 > len(buf):
        return None
    riff_size = struct.unpack_from("<I", buf, offset + 4)[0]
    end = offset + 8 + riff_size
    if end > len(buf):
        return {"offset": offset, "riff_bytes": 8 + riff_size, "truncated_in_sample": True}
    if buf[offset + 8:offset + 12] != b"WAVE":
        return None
    pos = offset + 12
    fmt = None
    fact_samples = None
    data_bytes = None
    voxa = None
    while pos + 8 <= end:
        chunk_id = buf[pos:pos + 4]
        chunk_size = struct.unpack_from("<I", buf, pos + 4)[0]
        start = pos + 8
        stop = start + chunk_size
        if stop > end:
            break
        if chunk_id == b"fmt " and chunk_size >= 16:
            fmt = struct.unpack_from("<HHIIHH", buf, start)
        elif chunk_id == b"fact" and chunk_size >= 4:
            fact_samples = struct.unpack_from("<I", buf, start)[0]
        elif chunk_id == b"data":
            data_bytes = chunk_size
        elif chunk_id == b"voxa":
            voxa = buf[start:stop].split(b"\0", 1)[0].decode("ascii", "replace")
        pos = stop + (chunk_size & 1)
    if fmt is None:
        return None
    tag, channels, rate, avg_bytes, align, bits = fmt
    codec_names = {1: "PCM", 2: "MS_ADPCM", 17: "IMA_ADPCM"}
    return {
        "offset": offset, "riff_bytes": 8 + riff_size,
        "format_tag": tag, "codec": codec_names.get(tag, "unknown"),
        "channels": channels, "sample_rate": rate,
        "average_bytes_per_second": avg_bytes, "block_align": align,
        "bits_per_sample": bits, "fact_samples": fact_samples,
        "data_bytes": data_bytes,
        "duration_seconds": fact_samples / rate if fact_samples and rate else None,
        "voxa_metadata": voxa
    }

def parse_vxvs_index(buf: bytes) -> dict[str, Any] | None:
    if not buf.startswith(b"Vxvs") or len(buf) < 36:
        return None
    version = buf[8:13].decode("ascii", "replace")
    stride = {"0.1.0": 36, "0.0.4": 32}.get(version)
    if stride is None:
        return None
    header_length = struct.unpack_from("<I", buf, 4)[0]
    data_offset, declared_size = struct.unpack_from("<II", buf, 16)
    segm = buf.find(b"Segm")
    if segm < 0 or segm + 12 > len(buf):
        return None
    chunk_size, count = struct.unpack_from("<II", buf, segm + 4)
    if count > 1000 or segm + 12 + count * stride > len(buf):
        return None
    records = []
    field_count = 9 if stride == 36 else 8
    for index in range(count):
        vals = struct.unpack_from("<" + "I" * field_count, buf, segm + 12 + index * stride)
        gain = struct.unpack("<f", struct.pack("<I", vals[7]))[0]
        records.append({
            "segment_id": vals[0], "type_code": vals[1], "sample_rate": vals[2],
            "data_relative_offset": vals[3], "riff_bytes": vals[4],
            "sample_count": vals[5], "field6": vals[6], "gain": gain,
            "field8": vals[8] if field_count == 9 else None,
            "within_declared_file": data_offset + vals[3] + vals[4] <= declared_size
        })
    cfgs = buf.find(b"Cfgs")
    config_count = None
    config_names = []
    if cfgs >= 0 and cfgs + 12 <= len(buf):
        cfg_size, config_count = struct.unpack_from("<II", buf, cfgs + 4)
        cfg_data = buf[cfgs + 12:cfgs + 8 + cfg_size]
        config_names = sorted(set(x.decode("ascii", "replace") for x in
            re.findall(rb"[A-Za-z][A-Za-z0-9_]{1,30}", cfg_data)))
    return {
        "version": version, "header_length": header_length,
        "data_offset": data_offset, "declared_file_size": declared_size,
        "segment_record_count": count, "segment_record_stride": stride,
        "configuration_set_count": config_count, "configuration_names": config_names,
        "conf_chunk_markers": buf[:data_offset].count(b"Conf"),
        "cfgx_chunk_markers": buf[:data_offset].count(b"Cfgx"),
        "segments": records
    }

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--library", required=True, type=pathlib.Path)
    ap.add_argument("--output", required=True, type=pathlib.Path)
    ap.add_argument("--opaque-report", type=pathlib.Path)
    ap.add_argument("--opaque-root", type=pathlib.Path)
    ap.add_argument("--jadx-root", type=pathlib.Path)
    args = ap.parse_args()
    lib = args.library.resolve(strict=True)
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    rows = strings(lib)
    values = [v for _, v in rows]
    lower = [v.lower() for v in values]

    api = collections.defaultdict(list)
    for value in values:
        m = API_RE.match(value)
        if m and m.group(2):
            api[m.group(1)].append(m.group(2))
    api = {k: uniq(v, 500) for k, v in sorted(api.items())}

    shaders = uniq([v for v in values if v.startswith("/embedded/jet-")
                    and v.endswith(SHADER_SUFFIXES)], 1500)
    source_paths = uniq([v for v in values if
        ("\\libs\\Jet-" in v or "/libs/Jet-" in v
         or "\\libs\\MetaShaderBuilder\\" in v or "/libs/MetaShaderBuilder/" in v)], 600)
    modules = collections.Counter()
    for value in source_paths:
        m = re.search(r"libs[\\/](Jet-[^\\/]+|MetaShaderBuilder|App-rt-providers)[\\/]", value, re.I)
        if m:
            modules[m.group(1)] += 1

    def find(terms: tuple[str, ...], limit: int = 300) -> list[str]:
        return uniq([v for v in values if any(t.lower() in v.lower() for t in terms)], limit)

    dynamics_api = {k: api[k] for k in (
        "Racer", "Race", "DynamicCollision", "DynamicBreakable", "ForceGenerator",
        "Collision", "RaceTrackTrigger", "PoliceVehicle", "PostFX",
        "CameraWithTarget", "Replay", "Sound"
    ) if k in api}
    rendering = find(("JetEngine", "Jet-gpu", "Jet-draw", "Jet-scene", "Vulkan",
        "SPIR-V", "MetaShader", "Froxel", "skinning", "Impostor", "CascadedShadowMap",
        "taaResolve", "jetUseTAA", "PostFXChain", "DynamicLightsView",
        "RenderTargetManager", "ShaderPrewarmerStore"), 500)
    gameplay = find(("Drift, DriftLeft", "SmartDrive", "TouchDrive", "SteeringWheelManual",
        "powerTrainThrottle", "powerTrainBrake", "driftTorqueWornMultiplier",
        "steeringSensitivity", "inputThrottle", "FlatSpin", "PerfectNitro", "Shockwave",
        "ActivateSpeederBoost", "GainNitroPoints", "EnterDriftArea", "ExitDriftArea"), 400)
    gameplay_logic_paths = uniq([v for v in values if "A9-gameplay-logic" in v], 200)
    a9_architecture_paths = uniq([v for v in values if any(name in v for name in (
        "A9-gameplay-logic", "A9-business-logic", "A9-gameplay-server",
        "A9-gameplay-common"))], 400)
    vehicle_definition_types = find(("ICarPhysicsDefData", "ICarPreWorstPhysicsDefData",
        "ICarChassisDefData", "ICarDefData", "ICarHandlingTemplateData",
        "ICarBehaviorDefData", "ICarLogicDefData", "ICarSoundDefData",
        "ICarVisualDefData", "ICarBackTrailsDefData", "ICarSkidTrailsDefData",
        "ICarCustomAnimationsDefData", "ICarFilterDefData", "ITrafficCarDefData",
        "IPoliceCarDefData", "ICameraCarDefData", "ISpeederCarEffectsEffectsDefData",
        "ITrackDefData", "IReplayDefData"), 150)
    physics_parameters = find(("driftMu", "gripFallOffStart", "gripFallOffEnd",
        "steeringWheelPhysicsAngle_rad", "driftTorqueWornMultiplier", "tireWearParams",
        "energyRegenerationPerSecondWhenDrifting", "minEnergyPerPickup",
        "optAngularVelocity", "flatSpinDirection", "optNitroLevel", "isReversing",
        "rammingPhase", "maxEnergy", "victimsUnderspeedCountdown", "victimsMinSpeed",
        "aggression", "effectRadius", "keepUpDuration", "accumulated_time_s",
        "isInvulnerableToHumanRacersDueToLag", "slipstreamIntensity",
        "powerTrainThrottle", "powerTrainBrake", "inputThrottle", "steeringSensitivity"), 150)
    racer_role_text = find(("LocalPlayer, LocalAI, RemotePlayer, RemoteAI"), 10)
    racer_roles = [part.strip() for value in racer_role_text for part in value.split(",") if part.strip()]
    game_mode_text = find(("Classic, TimeAttack, Chase, MoneyRun, Takedown, Collector, Drift, Endurance, Fighter"), 10)
    game_mode_labels = [part.strip() for value in game_mode_text for part in value.split(",") if part.strip()]
    platform = find(("libGLESv2.so", "libGLESv3.so", "libEGL.so", "libOpenSLES.so",
        "libvulkan.so", "AssetPackManager", "JNI_OnLoad", "GameActivity_onCreate",
        "DoPrewarmMetashaders", "PrewarmScheduledItems"), 300)
    network = find(("websocketpp", "asio::ssl", "GameAPIComplete", "PartyStartRaceRequest",
        "MultiplayerSeriesStartMatchmakingRequest", "https://sink.gameloft"), 200)
    request_names = []
    for value in values:
        if "Request" not in value:
            continue
        for item in value.split(","):
            item = item.strip()
            if item.endswith("Request"):
                request_names.append(item)
    requests = uniq(request_names, 1000)
    request_prefixes = ("Roguelike", "Gauntlet", "Championship", "MultiplayerSeries",
        "Multiplayer", "Party", "Tournament", "Club", "Season", "Career",
        "Maintenance", "Onboarding", "EvoTuning", "TopUp", "FirstPurchase",
        "ChoiceReward", "Buy", "Upgrade", "Install", "Acquire", "Convert",
        "Apply", "Trash", "Claim", "Receive", "Gain", "Unlock", "Set",
        "Notify", "Ad", "Add", "Remove")
    request_category_counts = collections.Counter()
    for request in requests:
        category = next((p for p in request_prefixes if request.startswith(p)), None)
        if category is None:
            match = re.match(r"[A-Z][a-z]+", request)
            category = match.group(0) if match else "Other"
        request_category_counts[category] += 1

    opaque = {}
    if args.opaque_report and args.opaque_report.is_file():
        opaque = json.loads(args.opaque_report.read_text(encoding="utf-8"))
    asset_group_payload_samples = []
    for sample_meta in opaque.get("asset_group_samples", []):
        sample_rel = sample_meta.get("sample_file")
        if not sample_rel or not args.opaque_root:
            continue
        sample_path = args.opaque_root / sample_rel
        if not sample_path.is_file():
            continue
        raw_sample = sample_path.read_bytes()
        if raw_sample.startswith(b"\x89jtex"):
            format_hint = "jet_texture_jtex"
        elif raw_sample.startswith(b"\x89jmox"):
            format_hint = "jet_mesh_jmox"
        elif raw_sample.startswith(b"Vxvs"):
            format_hint = "gameloft_vxvs_soundbank"
        else:
            format_hint = "unclassified_extensionless_asset"
        asset_group_payload_samples.append({
            "group": pathlib.PurePosixPath(sample_meta.get("path", "")).parts[1]
                if len(pathlib.PurePosixPath(sample_meta.get("path", "")).parts) > 1 else "root",
            "path": sample_meta.get("path"),
            "bytes": sample_meta.get("bytes"),
            "sample_file": sample_rel,
            "format_hint": format_hint,
            "first_128_bytes_hex": raw_sample[:128].hex(),
            "sample_entropy": sample_meta.get("sample_1mb_entropy"),
            "signatures": sample_meta.get("signatures_first_1mb", []),
            "zstd_magic_offsets": [m.start() for m in re.finditer(b"\x28\xb5\x2f\xfd", raw_sample)],
            "gzip_magic_offsets": [m.start() for m in re.finditer(b"\x1f\x8b\x08", raw_sample)],
            "zlib_candidate_offsets": [m.start() for m in re.finditer(rb"\x78[\x01\x5e\x9c\xda]", raw_sample)],
            "sample_strings": [x.decode("utf-8", "replace") for x in
                re.findall(rb"[\x20-\x7e]{4,}", raw_sample)][:60]
        })
    pack_summary = {}
    sound_samples = []
    voxarch_indexes = []
    voxpack_configs = []
    for pack in opaque.get("pack_files", []):
        inner = pack.get("inner_archive", {})
        pack_summary = {
            "asset_file_count": opaque.get("asset_file_count"),
            "asset_expanded_bytes": opaque.get("asset_expanded_bytes"),
            "asset_groups": {k: {"files": v.get("file_count"), "bytes": v.get("total_bytes")}
                             for k, v in opaque.get("asset_groups", {}).items()},
            "so_pack": {"path": pack.get("path"), "bytes": pack.get("bytes"),
                "sha256": pack.get("sha256"), "inner_entry_count": inner.get("entry_count"),
                "inner_expanded_bytes": inner.get("expanded_bytes"),
                "magic_counts": inner.get("magic_counts"),
                "compression_methods": inner.get("compression_methods")},
        }
        for entry in inner.get("largest_entries", []):
            ss = entry.get("sample_strings", [])
            if any(t in " ".join(ss).lower() for t in ("startup", "clutch", "turbo",
                                                         "supercharger", "_lp_")):
                sound_samples.append({"entry": entry.get("path"), "bytes": entry.get("bytes"),
                    "sha256": entry.get("sha256"), "strings": ss[:45]})

            sample_rel = entry.get("sample_file")
            if sample_rel and args.opaque_root:
                sample_path = args.opaque_root / sample_rel
                if sample_path.is_file():
                    raw = sample_path.read_bytes()
                    if raw.startswith(b"Voxarch") and len(raw) >= 64:
                        version = raw[7:8].decode("ascii", "replace")
                        header = struct.unpack_from("<14I", raw, 8)
                        file_count, table_offset = header[2], header[4]
                        names_table_offset, names_data_offset = header[7], header[8]
                        records = []
                        if version == "1" and file_count <= 10000:
                            valid = True
                            for index in range(file_count):
                                name_pos = names_table_offset + index * 4
                                record_pos = table_offset + index * 16
                                if name_pos + 4 > len(raw) or record_pos + 16 > len(raw):
                                    valid = False
                                    break
                                name_rel = struct.unpack_from("<I", raw, name_pos)[0]
                                name_start = names_data_offset + name_rel
                                name_end = raw.find(b"\0", name_start)
                                if name_start < 0 or name_end < 0:
                                    valid = False
                                    break
                                name = raw[name_start:name_end].decode("utf-8", "replace")
                                size, offset = struct.unpack_from("<II", raw, record_pos + 8)
                                if not name or offset + size > entry.get("bytes", 0):
                                    valid = False
                                    break
                                records.append({"name": name, "bytes": size, "offset": offset})
                            if valid and len(records) == file_count:
                                ext_counts = collections.Counter(pathlib.PurePosixPath(x["name"]).suffix.lower() or "[none]" for x in records)
                                ext_bytes = collections.Counter()
                                for row in records:
                                    ext_bytes[pathlib.PurePosixPath(row["name"]).suffix.lower() or "[none]"] += row["bytes"]
                                voxarch_indexes.append({
                                    "container_entry": entry.get("path"),
                                    "container_bytes": entry.get("bytes"),
                                    "container_sha256": entry.get("sha256"),
                                    "format": "Gameloft Voxarch version 1",
                                    "entry_count": len(records),
                                    "payload_bytes": sum(x["bytes"] for x in records),
                                    "extension_counts": dict(ext_counts),
                                    "extension_bytes": dict(ext_bytes),
                                    "entries": records,
                                    "sample_file": sample_rel
                                })
                                voxdata_record = next((x for x in records if x["name"] == "music.voxdata"), None)
                                if voxdata_record and voxdata_record["offset"] + voxdata_record["bytes"] <= len(raw):
                                    voxdata = raw[voxdata_record["offset"]:voxdata_record["offset"] + voxdata_record["bytes"]]
                                    vox_strings = [x.decode("utf-8", "replace") for x in re.findall(rb"[\x20-\x7e]{4,}", voxdata)]
                                    known_fields = set(("folder label string children array link sound waves enum group bank priority loop playlisttype random playlist playlistrandom penalty probability ishidden pack archive mindevicelevel sound_tags cooldown maxcooldown cooldowntype time plays 3dmode relative 3dscope global actor refdist maxdist rolloff volume mingainmod maxgainmod pitch minpitchmod maxpitchmod killonresume fadeonplay fadeonstop randomoffset delay defaultmusicstate wave forcemono deflate seekable behaviour donothing stealoldest steallowestpriority steallowestpriorityoldest stealquietest setpriority threshold maxplaybacks maxplaybacks2 maxplaybacks3 maxplaybacks4 maxplaybacks5 config nameofgame console descriptorversion apiversion creationstamp savestamp bakestamp exportedpackuid 3dmodel inverse linear exponential speedofsound dopplerfactor enableenhanced3d enhanced3d enhanced3dstereopanningpower enhanced3dstereomaxdelayfront enhanced3dstereomaxdelayback enhanced3dnotchdepth enhanced3dnotchdepthside enhanced3dnotchdepthback enhanced3dnotchdepthdistance enhanced3dnotchwidth enhanced3dnotchwidthside enhanced3dnotchwidthback enhanced3dnotchwidthdistance enhanced3ddistancewidthminimum enhanced3ddistancewidthmaximum enhanced3ddistancewidthcurve enhanced3ddistancewidthside enhanced3ddistancewidthback enhanced3ddistancefrequency").split())
                                    group_names = set(("CAR_NPC CAR_MAIN ENGINE_NPC ENGINE_MAIN MUSIC CINEMATIC EPIC Epic_3D_movable AMBIENCE Ambience_loop Ambience_one_shot Passby Passby_loop IMPACT TIRE DRIFT TRANSITION SURFACES SKIDS BRAKE Impact_3d_main Impact_crash Impact_3d_sub Impact_2d Impact_landing Impact_grinding UI_INGAME UI_PICKUP UI_NITRO UI_MENU UI_NITRO_NPC UI_NITRO_MC Impact_3D UI_MULTIPLAYER_TRANS Police_siren POLICE_SIREN POLICE_HELICOPTER Impact_wreck Impact_takedown EPIC_JUMP_MC EPIC_360_MC EPIC_360_NPC UI_HUD CAR_ENGINE_VXVS CAR_CHASSIS").split())
                                    buses = set(("masterbus aux1 aux2 aux3 aux4 aux5 sfx_slider engine_slider music_slider").split())
                                    voxpack_configs.append({
                                        "file": "music.voxdata", "format": "Voxpack version 1",
                                        "bytes": len(voxdata), "sha256": hashlib.sha256(voxdata).hexdigest(),
                                        "header_hex": voxdata[:32].hex(),
                                        "string_count": len(vox_strings),
                                        "schema_fields": uniq([x for x in vox_strings if x.lower() in known_fields], 300),
                                        "audio_group_and_tag_names": uniq([x for x in vox_strings if x in group_names], 200),
                                        "bus_and_volume_control_names": uniq([x for x in vox_strings if x in buses], 100),
                                        "game_markers": uniq([x for x in vox_strings if x in ("Asphalt_9", "iPhone", "1.2.1")], 30),
                                        "creator_stamps": uniq([x for x in vox_strings if x.startswith("VoxCreatorStamp:")], 20),
                                        "other_strings": uniq([x for x in vox_strings if x not in known_fields and x not in group_names and x not in buses], 300)
                                    })

    vxvs = []
    vxvs_sample_sizes = {}
    for pack in opaque.get("pack_files", []):
        for entry in pack.get("inner_archive", {}).get("largest_entries", []):
            if entry.get("sample_file"):
                vxvs_sample_sizes[entry["sample_file"]] = entry.get("bytes")
    if args.opaque_root and args.opaque_root.is_dir():
        for sample in sorted(args.opaque_root.glob("so-pack-inner-samples/*.bin")):
            sample_bytes = sample.read_bytes()
            if sample_bytes.startswith(b"Vxvs"):
                rel = sample.relative_to(args.opaque_root).as_posix()
                waves = []
                truncated_waves = 0
                pos = sample_bytes.find(b"RIFF")
                while pos >= 0:
                    wave = parse_vxvs_wave(sample_bytes, pos)
                    if wave and wave.get("truncated_in_sample"):
                        truncated_waves += 1
                        break
                    if wave:
                        waves.append(wave)
                        pos = sample_bytes.find(b"RIFF", pos + wave["riff_bytes"])
                    else:
                        pos = sample_bytes.find(b"RIFF", pos + 4)
                sample_strings = [x.decode("utf-8", "replace") for x in
                    re.findall(rb"[\x20-\x7e]{4,}", sample_bytes)]
                sound_labels = uniq([x for x in sample_strings if
                    re.match(r"^(normal|Turbo|startup|clutch|turbodump|OnLoad|OffLoad|Turbo Hiss|Turbo Whine|Envelope[-0-9]+|.*_Startup|.*_Lp_.*|sfx_gear_.*|sfx_turbo_.*)$", x)], 150)
                header_index = parse_vxvs_index(sample_bytes) or {}
                vxvs.append({
                    "sample": sample.name, "sampled_bytes": len(sample_bytes),
                    "original_entry_bytes": vxvs_sample_sizes.get(rel),
                    "header_hex": sample_bytes[:64].hex(),
                    "version": header_index.get("version", sample_bytes[8:16].split(b"\0", 1)[0].decode("ascii", "replace")),
                    "has_segment_chunk": b"Segm" in sample_bytes[:8192],
                    "has_config_chunk": b"Cfgs" in sample_bytes[:8192],
                    "config_records_present": b"Conf" in sample_bytes[:8192] and b"Cfgx" in sample_bytes[:8192],
                    "header_index": header_index,
                    "sound_labels": sound_labels,
                    "complete_wave_chunks": waves,
                    "truncated_wave_chunks_at_sample_boundary": truncated_waves
                })
    all_vxvs_waves = [wave for sample in vxvs for wave in sample["complete_wave_chunks"]]
    all_vxvs_segments = [segment for sample in vxvs for segment in sample.get("header_index", {}).get("segments", [])]
    all_vxvs_labels = sorted(set(label for sample in vxvs for label in sample["sound_labels"]))
    vxvs_vehicle_names = sorted(set(match.group(1) for label in all_vxvs_labels
        if (match := re.match(r"(.+?)_(?:Startup|Lp_)", label))))
    vxvs_summary = {
        "sample_files": len(vxvs),
        "format_version_counts": dict(collections.Counter(x.get("header_index", {}).get("version", "unknown") for x in vxvs)),
        "segment_record_count": len(all_vxvs_segments),
        "segment_config_names": sorted(set(name for sample in vxvs for name in sample.get("header_index", {}).get("configuration_names", []))),
        "segment_sample_rate_counts": dict(collections.Counter(str(x["sample_rate"]) for x in all_vxvs_segments)),
        "segment_duration_seconds": round(sum(x["sample_count"] / x["sample_rate"] for x in all_vxvs_segments if x["sample_rate"]), 3),
        "segment_type_code_counts": dict(collections.Counter(str(x["type_code"]) for x in all_vxvs_segments)),
        "vehicle_name_prefixes": vxvs_vehicle_names,
        "distinct_sound_labels": len(all_vxvs_labels),
        "complete_wave_chunks_in_sampled_prefixes": len(all_vxvs_waves),
        "truncated_wave_chunks_at_1mb_sample_boundary": sum(x["truncated_wave_chunks_at_sample_boundary"] for x in vxvs),
        "codec_counts": dict(collections.Counter(x["codec"] for x in all_vxvs_waves)),
        "format_tag_counts": dict(collections.Counter(str(x["format_tag"]) for x in all_vxvs_waves)),
        "sample_rate_counts": dict(collections.Counter(str(x["sample_rate"]) for x in all_vxvs_waves)),
        "channel_counts": dict(collections.Counter(str(x["channels"]) for x in all_vxvs_waves)),
        "bits_per_sample_counts": dict(collections.Counter(str(x["bits_per_sample"]) for x in all_vxvs_waves)),
        "block_align_counts": dict(collections.Counter(str(x["block_align"]) for x in all_vxvs_waves)),
        "decoded_sample_duration_seconds": round(sum(x["duration_seconds"] or 0 for x in all_vxvs_waves), 3)
    }

    java_evidence = {}
    if args.jadx_root and args.jadx_root.is_dir():
        def java_text(package: str, name: str) -> str:
            file = args.jadx_root / package / name
            return file.read_text(encoding="utf-8", errors="replace") if file.is_file() else ""
        common = java_text("asphalt9", "CommonActivity.java")
        prewarm = java_text("asphalt9", "PrewarmService.java")
        manager = java_text("asphalt9", "MultiprocessPrewarmerManager.java")
        connection = java_text("asphalt9", "PrewarmServiceConnection.java")
        jpal = java_text("jpal", "JPal.java")
        phases = re.findall(r'new GamePhase\("([^"]+)"', common)
        services = sorted(set(re.findall(r"(PrewarmService[0-7]?)\.class", manager)))
        native_methods = []
        for source in (common, prewarm, manager, connection):
            native_methods.extend(re.findall(
                r"(?:public|private|protected)\s+(?:static\s+)?native\s+[\w<>\[\].?]+\s+(\w+)\s*\(",
                source))
        cache_match = re.search(r'return\s+getClass\(\)\.getSimpleName\(\)\.concat\("([^"]+)"\)', prewarm)
        library_match = re.search(r'LIB_NAME\s*=\s*"([^"]+)"', common)
        parent_match = re.search(r'class\s+CommonActivity\s+extends\s+(\w+)', common)
        jpal_parent_match = re.search(r'class\s+JPal\s+extends\s+(\w+)', jpal)
        java_evidence = {
            "source_files_found": sum(bool(x) for x in (common, prewarm, manager, connection)),
            "common_activity_parent": parent_match.group(1) if parent_match else None,
            "jpal_parent": jpal_parent_match.group(1) if jpal_parent_match else None,
            "native_library_name": library_match.group(1) if library_match else None,
            "game_phase_states": phases,
            "native_frame_callback": "OnDoFrame" in jpal and "doFrame(long" in jpal,
            "native_frame_time_forwarded": "OnDoFrame(this.mNativeContext, j3)" in jpal,
            "choreographer_frame_pacing": "Choreographer.FrameCallback" in jpal,
            "surface_frame_rate_api": "surface.setFrameRate" in jpal,
            "display_refresh_rate_queries": "GetMaximumRefreshRate" in jpal and "GetSupportedRefreshRates" in jpal,
            "thermal_status_monitoring": "getCurrentThermalStatus" in jpal,
            "surface_lifecycle_callbacks": [name for name in ("surfaceCreated", "surfaceChanged", "surfaceDestroyed") if name in jpal],
            "prewarm_service_process_count": len(services),
            "prewarm_service_classes": services,
            "native_bridge_methods": uniq(native_methods, 100),
            "vulkan_cache_filename": cache_match.group(1) if cache_match else None,
            "debug_tracy_port_8087_marker": "TRACY_PORT" in prewarm and "8087" in prewarm,
            "multiprocess_prewarm_manager_present": bool(manager),
            "messenger_service_connection_present": bool(connection),
        }

    result: dict[str, Any] = {
      "schema_version": 1, "target": "Asphalt Legends Android 54.1.0a",
      "package": "com.gameloft.android.ANMP.GloftA9HM", "analysis_mode": "static_only_no_execution",
      "native_library": {"name": lib.name, "bytes": lib.stat().st_size,
                         "sha256": sha256(lib), "printable_string_count": len(rows)},
      "engine_identity": {"jet_engine_marker": "JetEngine" in values,
        "modules_from_embedded_build_paths": dict(modules), "embedded_source_paths": source_paths,
        "interpretation": "JetEngine is identified by an explicit marker, Jet-gpu/Jet-draw/Jet-scene build paths and embedded shader resources."},
      "graphics_and_rendering": {"platform_indicators": platform, "rendering_indicators": rendering,
        "embedded_shader_resources": shaders, "shader_resource_count": len(shaders),
        "technique_evidence": {
          "clustered_froxel_lighting": any("Froxel" in v for v in values),
          "gpu_skinning": any("skinning_" in v.lower() for v in values),
          "impostor_rendering": any("Impostor" in v for v in values),
          "temporal_aa": any("taaResolve" in v or "jetUseTAA" in v for v in values),
          "metashader_prewarming": any("MetaShader" in v for v in values),
          "vulkan_backend_code_present": any("Vulkan" in v for v in values),
          "gles2_gles3_dependencies": "libGLESv2.so" in values and "libGLESv3.so" in values},
        "runtime_backend_selection_proven": False},
      "gameplay_and_dynamics": {"script_api_group_count": len(api),
        "script_api_total_entries": sum(map(len, api.values())), "script_api_groups": api,
        "selected_dynamics_apis": dynamics_api, "control_and_dynamics_indicators": gameplay,
        "gameplay_logic_source_paths": gameplay_logic_paths,
        "a9_gameplay_architecture_source_paths": a9_architecture_paths,
        "vehicle_definition_type_indicators": vehicle_definition_types,
        "physics_parameter_name_indicators": physics_parameters,
        "racer_role_labels": racer_roles,
        "game_mode_labels": game_mode_labels,
        "interpretation": "Interfaces expose racer/race state, drift/nitro actions, collision impulses and velocities, dynamic/kinematic switching, breakables, force generators, replay and race-track triggers. Separate A9-gameplay-logic source paths identify PhysicsContext, CarLogicComponent, AI directors and local/remote car-physics proxies. Named grip/drift/steering fields are present, but numeric physics constants and integrators are not yet recovered."},
      "network_and_game_services": {"indicators": network, "game_service_request_count": len(requests),
        "game_service_request_category_counts": dict(request_category_counts),
        "game_service_request_names": requests,
        "interpretation": "The binary contains a serialized game-service registry spanning career, progression, upgrades, clubs, multiplayer-series, parties, tournaments, Gauntlet, championships and Roguelike event systems. Packet formats and server authority are not established."},
      "android_host_and_prewarming": java_evidence,
      "asset_payload_samples": {
        "sample_count": len(asset_group_payload_samples),
        "format_hint_counts": dict(collections.Counter(x["format_hint"] for x in asset_group_payload_samples)),
        "groups": sorted(set(x["group"] for x in asset_group_payload_samples)),
        "samples": asset_group_payload_samples
      },
      "asset_and_audio_evidence": {"opaque_asset_summary": pack_summary,
        "vehicle_audio_sample_entries": sound_samples[:100], "vxvs_header_samples": vxvs,
        "voxarch_music_archives": voxarch_indexes,
        "voxpack_audio_configurations": voxpack_configs,
        "vxvs_soundbank_summary": vxvs_summary,
        "interpretation": "Voxpack1 exposes audio group/schema metadata; Voxarch v1 music entries are indexed; Vxvs soundbanks are partially decoded into embedded RIFF/WAVE segments with ADPCM codecs, while their configuration graph remains incomplete."},
      "limitations": [
        "Strings and embedded paths are static indicators, not runtime call traces.",
        "No calibrated vehicle physics constants or complete vehicle parameter tables are claimed.",
        "No runtime profiling, packet capture, anti-cheat interaction or account access was performed.",
        "Native function graph and pseudocode still require successful Ghidra analysis.",
        "Asset payloads remain partly opaque; hashes and fingerprints are preserved."
      ]
    }
    (out / "engine-reconstruction.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if asset_group_payload_samples:
        (out / "asset-group-payload-index.json").write_text(
            json.dumps({"samples":asset_group_payload_samples}, indent=2) + "\n", encoding="utf-8")
    if voxarch_indexes:
        (out / "voxarch-music-index.json").write_text(
            json.dumps({"format_reference":"https://github.com/anderlli0053/quickbms_scripts/blob/4b1dc12d721a98fcb284de98d91d651795c6daad/2/voxarch.bms",
                        "archives":voxarch_indexes}, indent=2) + "\n", encoding="utf-8")
    if voxpack_configs:
        (out / "voxpack-audio-config.json").write_text(
            json.dumps({"configurations":voxpack_configs}, indent=2) + "\n", encoding="utf-8")
    if vxvs:
        (out / "vxvs-soundbank-index.json").write_text(
            json.dumps({"summary":vxvs_summary,"samples":vxvs}, indent=2) + "\n", encoding="utf-8")
    md = [
      "# Asphalt Legends 54.1.0a — engine and dynamics reconstruction", "",
      "## Evidence boundary", "",
      "Static inspection of the acquired ARM64 native library and opaque-asset inventory. No APK or native code was executed. Direct indicators are separated from interpretations; this is not a claim to have recovered proprietary source code or exact physics constants.", "",
      "## Extensionless asset payload samples", "",
      "- Representative samples: " + str(len(asset_group_payload_samples)),
      "- Format hints: " + json.dumps(dict(collections.Counter(x["format_hint"] for x in asset_group_payload_samples))),
      "- Sampled groups: " + ", ".join(sorted(set(x["group"] for x in asset_group_payload_samples))), "",
      "The sample index preserves the first MiB of the largest files from each asset group. Direct markers include the Jet-specific jtex texture header and jmox model/mesh header; compression signatures and embedded strings are recorded without assuming that every payload is fully decoded.", "",
      "## Engine identity", "",
      "- Explicit JetEngine marker: " + str(result["engine_identity"]["jet_engine_marker"]),
      "- Embedded engine modules: " + json.dumps(dict(modules), sort_keys=True),
      "- Embedded shader resources: " + str(len(shaders)),
      "- Native library SHA-256: " + result["native_library"]["sha256"], "",
      "The embedded paths identify a proprietary Jet engine stack with Jet-gpu, Jet-draw, Jet-scene and MetaShaderBuilder components.", "",
      "## Rendering architecture", "",
      "- Backend/platform indicators: " + ", ".join(platform[:35]),
      "- Rendering indicators: " + ", ".join(rendering[:70]),
      "- Vulkan backend code is present, but runtime backend selection is not proven.",
      "- GLES2/GLES3 and EGL are native dependencies.",
      "- Evidence includes froxel clustered lighting, GPU skinning, impostors, temporal AA, render targets and metashader prewarming.", "",
      "## Gameplay and dynamics", "",
      "- Scripting API groups: " + str(len(api)),
      "- Scripting API entries: " + str(sum(map(len, api.values()))),
      "- Main interfaces: Racer, Race, DynamicCollision, DynamicBreakable, ForceGenerator, Collision, RaceTrackTrigger, PoliceVehicle, PostFX, CameraWithTarget and Replay.",
      "- Control/dynamics indicators: " + ", ".join(gameplay[:45]),
      "- A9 gameplay/business/server source paths: " + ", ".join(a9_architecture_paths[:30]),
      "- Vehicle definition types: " + ", ".join(vehicle_definition_types[:20]),
      "- Physics/handling parameter names: " + ", ".join(physics_parameters),
      "- Racer role labels: " + ", ".join(racer_roles),
      "- Game mode labels: " + ", ".join(game_mode_labels), "",
      "Car data interfaces are split into physics, handling-template, chassis, logic, behavior, visual, sound, custom-animation, skid-trail and back-trail definitions. Additional field names cover tire wear, grip falloff, drift friction, angular velocity, flat-spin direction, nitro level, reversing, ramming, slipstream and energy regeneration. These names expose configuration dimensions, not their calibrated values or complete update equations.",
      "Embedded source paths identify PhysicsContext, CarLogicComponent, time-based AI director code, and separate local/remote car-physics component proxies. Vehicle definition interfaces include car physics and chassis data types. Named fields such as driftMu, gripFallOffStart and gripFallOffEnd suggest explicit grip/drift tuning surfaces, but their units and exact semantics are not proven.",
      "The exposed dynamics surface includes linear/angular velocity access, impulse application, dynamic/kinematic switching, racer wreck/respawn, drift areas, nitro-point gain/reset and speeder boost activation. Exact integrators, tyre models, grip curves, suspension coefficients, mass values and nitro equations remain unrecovered.", "",
      "## Android host and shader prewarming", "",
      "- Java wrapper evidence: " + JSON.stringify(java_evidence),
      "",
      "The Android host is CommonActivity, which loads the Asphalt9 native library through JPal, a subclass of Android GameActivity. JPal implements Choreographer.FrameCallback and forwards each frame timestamp to native OnDoFrame while scheduling the next callback. It also supports surface.setFrameRate, enumerates supported display refresh rates, monitors Android thermal status and handles surface lifecycle events. This establishes a vsync-driven native frame entry point, but not whether simulation uses a fixed timestep or how rendering and physics are decoupled.",
      "The decompiled wrapper identifies eight prewarm service classes managed through Messenger/ServiceConnection IPC, with native callbacks for metashader and GPU-item prewarming. The service exposes a device_vulkan.cache filename and a Tracy port marker in non-retail builds. These are code-path indicators; actual process scheduling and cache hit rates need runtime profiling.", "",
      "## Race and online services", "",
      "- Game-service request names: " + str(len(requests)),
      "- Request categories: " + json.dumps(dict(request_category_counts)),
      "- Request/API examples: " + ", ".join(requests[:80]),
      "- Native network indicators: " + ", ".join(network[:25]), "",
      "Distinct career, multiplayer-series, party, tournament, split-screen and Gauntlet service surfaces are present. Request names alone do not prove the authoritative simulation or wire protocol.", "",
      "## Assets and vehicle audio", "",
      "- Asset files inventoried: " + str(opaque.get("asset_file_count", "not supplied")),
      "- Expanded asset bytes: " + str(opaque.get("asset_expanded_bytes", "not supplied")),
      "- Vehicle-specific sound-bank samples: " + str(len(sound_samples)),
      "- Samples with observed Vxvs header: " + str(len(vxvs)),
      "- Complete Vxvs WAV chunks in sampled prefixes: " + str(vxvs_summary["complete_wave_chunks_in_sampled_prefixes"]),
      "- Vxvs segment table records: " + str(vxvs_summary["segment_record_count"]),
      "- Vxvs configuration sets: " + ", ".join(vxvs_summary["segment_config_names"]),
      "- Vxvs segment-record duration seconds: " + str(vxvs_summary["segment_duration_seconds"]),
      "- Vxvs format versions: " + json.dumps(vxvs_summary["format_version_counts"]),
      "- Vxvs codec counts: " + json.dumps(vxvs_summary["codec_counts"]),
      "- Vxvs sample-rate counts: " + json.dumps(vxvs_summary["sample_rate_counts"]),
      "- Vxvs vehicle-name prefixes: " + ", ".join(vxvs_vehicle_names[:40]),
      "- Parsed Voxarch v1 archives: " + str(len(voxarch_indexes)),
      "- Voxarch entry inventory: " + (json.dumps({"count":voxarch_indexes[0]["entry_count"],"extensions":voxarch_indexes[0]["extension_counts"],"payload_bytes":voxarch_indexes[0]["payload_bytes"]}) if voxarch_indexes else "not parsed"), "",
      "The Voxarch v1 table is parsed from the preserved 1 MiB sample: it yields each embedded filename, byte size and offset without needing to extract or decode the audio payloads. VXN is a segmented Gameloft music format; the vgmstream parser identifies the Asphalt 9 codec as Musepack (codec 0x0800) and exposes per-segment offsets, sizes and sample counts.",
      "- Voxpack1 audio configuration files: " + str(len(voxpack_configs)),
      "- Voxpack schema fields: " + (", ".join(voxpack_configs[0]["schema_fields"][:70]) if voxpack_configs else "not parsed"),
      "- Audio groups/tags: " + (", ".join(voxpack_configs[0]["audio_group_and_tag_names"][:70]) if voxpack_configs else "not parsed"),
      "- Audio buses: " + (", ".join(voxpack_configs[0]["bus_and_volume_control_names"]) if voxpack_configs else "not parsed"),
      "The Voxpack1 metadata names separate car/NPC engine and car banks, music, cinematic, ambience, tire, drift, skid, brake, impact, pass-by and UI sound groups. It also defines priority, looping, playlists, cooldown, 3D distance/rolloff, gain/pitch variation, fade, delay, buses and enhanced-3D controls. The vehicle engine group is explicitly named CAR_ENGINE_VXVS. The Vxvs sample payload format itself remains undecoded.", "",
      "## Remaining work", "",
      "1. Complete Ghidra function recovery and xref-led pseudocode export for libAsphalt9.so.",
      "2. Decode opaque gin, mde, mdc, sk, prb, tex and so.pack payloads.",
      "3. Recover car configuration schemas and map them to individual vehicle records.",
      "4. Recover force/handling equations from native functions and parameter consumers.",
      "5. Validate handling hypotheses against an authorized runtime capture.", "",
      "Machine-readable detail: engine-reconstruction.json.", ""
    ]
    (out / "ASPHALT-LEGENDS-ENGINE-RECONSTRUCTION.md").write_text("\n".join(md), encoding="utf-8")
    print(json.dumps({"status":"completed", "native_strings":len(rows),
      "script_api_groups":len(api), "script_api_entries":sum(map(len,api.values())),
      "shader_resources":len(shaders), "vehicle_audio_samples":len(sound_samples),
      "vxvs_samples":len(vxvs), "output":str(out)}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
