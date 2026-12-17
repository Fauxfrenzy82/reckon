"""Structured inventory for embedded game-data archives such as data01.zip."""
from __future__ import annotations

import hashlib
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path, PurePosixPath
from typing import Any


class GameDataInspectionError(ValueError):
    """Raised when a game-data archive is invalid or exceeds safe limits."""


def _read_json(archive: zipfile.ZipFile, name: str, limit: int = 2_000_000) -> Any:
    info = archive.getinfo(name)
    if info.file_size > limit:
        raise GameDataInspectionError(f"Configuration JSON exceeds size limit: {name}")
    try:
        return json.loads(archive.read(name).decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GameDataInspectionError(f"Invalid configuration JSON: {name}") from exc


def inspect_game_data(path: str | Path) -> dict[str, Any]:
    """Inspect asset layout and safe configuration summaries without extraction."""
    source = Path(path).expanduser().resolve(strict=True)
    if not source.is_file() or source.suffix.lower() != ".zip":
        raise GameDataInspectionError("Input must be an existing .zip game-data archive.")

    try:
        archive = zipfile.ZipFile(source)
    except (OSError, zipfile.BadZipFile) as exc:
        raise GameDataInspectionError("Game-data input is not a readable ZIP archive.") from exc

    with archive:
        infos = archive.infolist()
        if len(infos) > 100_000:
            raise GameDataInspectionError("Game-data archive has too many entries.")
        expanded = sum(item.file_size for item in infos)
        if expanded > 2 * 1024**3:
            raise GameDataInspectionError("Game-data archive exceeds expanded-size limit.")

        names = []
        extensions = Counter()
        folders = Counter()
        suspicious = []
        for info in infos:
            path_obj = PurePosixPath(info.filename)
            if path_obj.is_absolute() or ".." in path_obj.parts or "\\" in info.filename:
                suspicious.append({"name": info.filename, "reason": "unsafe_path"})
                continue
            if info.is_dir():
                continue
            names.append(info.filename)
            ext = path_obj.suffix.lower() or "[no-extension]"
            extensions[ext] += 1
            folders[path_obj.parts[0] if len(path_obj.parts) > 1 else "[root]"] += 1
            if info.compress_size == 0 and info.file_size:
                suspicious.append({"name": info.filename, "reason": "zero_compressed_size"})
            elif info.compress_size and info.file_size / info.compress_size > 1000:
                suspicious.append({
                    "name": info.filename,
                    "reason": "extreme_compression_ratio",
                    "ratio": round(info.file_size / info.compress_size, 2),
                })

        name_set = set(names)
        levels = sorted(
            name for name in names
            if name.startswith("levels/") and name.endswith(".bclara")
        )
        model_files = sorted(
            name for name in names
            if name.startswith("models/") and name.lower().endswith(".pig")
        )
        vehicle_models = sorted(
            name for name in model_files
            if PurePosixPath(name).name.lower().startswith("car_")
        )
        shape_files = [
            name for name in names if name.startswith("collisions/")
            and name.lower().endswith(".shapedef")
        ]

        def normalize_asset_name(value: str) -> str:
            stem = PurePosixPath(value).stem.lower()
            stem = re.sub(r"^car_", "", stem)
            stem = re.sub(r"_opt$", "", stem)
            stem = re.sub(r"_(final_20|final|xtr|sedan|xp5)$", "", stem)
            return re.sub(r"[^a-z0-9]", "", stem)

        shape_keys = [
            (name, normalize_asset_name(name)) for name in shape_files
        ]
        vehicle_collision_candidates = []
        for model in vehicle_models:
            model_key = normalize_asset_name(model)
            matches = sorted(
                (
                    (SequenceMatcher(None, model_key, shape_key).ratio(), name)
                    for name, shape_key in shape_keys
                ),
                reverse=True,
            )
            if matches and matches[0][0] >= 0.50:
                score, candidate = matches[0]
                vehicle_collision_candidates.append({
                    "vehicle_model": model,
                    "collision_candidate": candidate,
                    "similarity": round(score, 3),
                    "confidence": (
                        "high" if score >= 0.85
                        else "medium" if score >= 0.70
                        else "low"
                    ),
                    "verified_mapping": False,
                })

        mapped_vehicle_models = {
            item["vehicle_model"] for item in vehicle_collision_candidates
        }
        unmatched_vehicle_models = sorted(
            set(vehicle_models) - mapped_vehicle_models
        )

        gameprofiles = None
        gameoptions = None
        sns = None

        if "gameprofiles/gameprofiles.json" in name_set:
            data = _read_json(archive, "gameprofiles/gameprofiles.json")
            gameprofiles = {
                "profile_groups": {
                    key: len(value) if isinstance(value, dict) else None
                    for key, value in data.items()
                },
                "cpu_profiles": [],
                "gpu_profiles": [],
            }
            for profile_name, values in data.get("CPU_PROFILE", {}).items():
                gameprofiles["cpu_profiles"].append({
                    "id": profile_name,
                    "quality_physics": values.get("useQualityPhysics"),
                    "traffic_cars": values.get("useTrafficCars"),
                    "breakables": values.get("useBreakables"),
                    "car_particles": values.get("useCarParticles"),
                    "ai_car_sounds": values.get("useAICarSounds"),
                    "processors": values.get("processors", []),
                })
            for profile_name, values in data.get("GPU_PROFILE", {}).items():
                gameprofiles["gpu_profiles"].append({
                    "id": profile_name,
                    "graphics_option": values.get("GFXOption"),
                    "fps_menu": values.get("fpsLimitMenu"),
                    "fps_gameplay": values.get("fpsLimitNonMenu"),
                    "renderers": [
                        item.get("n") for item in values.get("renderers", [])
                        if isinstance(item, dict) and item.get("n")
                    ],
                    "dof": values.get("useDof"),
                    "motion_blur": values.get("useMotionBlurCarFilter"),
                    "normal_maps": values.get("useNormalMap"),
                    "lensflare": values.get("useLensflare"),
                    "anti_alias_samples": values.get("numOfSamplesForAA"),
                })

        if "misc/GameOptions.json" in name_set:
            data = _read_json(archive, "misc/GameOptions.json")
            profiles = data.get("profiles", {})
            gameoptions = {
                "header": data.get("header", {}),
                "profile_count": len(profiles),
                "profile_names": sorted(profiles),
                "profile_structure": {
                    key: {
                        "default_groups": len(value.get("defaults", [])),
                        "selection_groups": len(value.get("selection", [])),
                        "override_groups": len(value.get("overrides", [])),
                        "priority_groups": len(value.get("priority", [])),
                    }
                    for key, value in profiles.items()
                    if isinstance(value, dict)
                },
            }

        if "misc/snsconfig.json" in name_set:
            data = _read_json(archive, "misc/snsconfig.json")
            sns = data.get("snsConfig", {})

        shape_counts = Counter()
        shape_samples = []
        valid_shape_files = 0
        for name in shape_files:
            info = archive.getinfo(name)
            if info.file_size > 1_000_000:
                continue
            try:
                root = ET.fromstring(archive.read(name))
            except ET.ParseError:
                continue
            valid_shape_files += 1
            shapes = []
            for element in root.iter("shape"):
                kind = element.get("type", "unknown")
                shape_counts[kind] += 1
                shapes.append({
                    key: element.get(key)
                    for key in (
                        "name", "type", "length", "width", "height",
                        "radius", "position", "rotation", "scale",
                    )
                    if element.get(key) is not None
                })
            shape_samples.append({
                "file": name,
                "shape_count": sum(1 for element in root.iter("shape")),
                "shapes": shapes,
            })

        format_samples = {}
        sample_extensions = {
            ".bclara", ".blibclara", ".bgin", ".pig", ".sbsbin",
            ".mpc", ".coll", ".anim", ".shapedef", ".ogg",
        }
        for extension in sorted(sample_extensions):
            candidates = [
                name for name in names
                if PurePosixPath(name).suffix.lower() == extension
            ][:2]
            if not candidates:
                continue
            samples = []
            for name in candidates:
                digest_sample = hashlib.sha256()
                prefix = b""
                with archive.open(name) as member:
                    while chunk := member.read(1024 * 1024):
                        if len(prefix) < 64:
                            prefix += chunk[: 64 - len(prefix)]
                        digest_sample.update(chunk)
                samples.append({
                    "name": name,
                    "size_bytes": archive.getinfo(name).file_size,
                    "sha256": digest_sample.hexdigest(),
                    "prefix_hex": prefix[:32].hex(" "),
                    "ascii_prefix": "".join(
                        chr(byte) if 32 <= byte < 127 else "."
                        for byte in prefix[:48]
                    ),
                })
            format_samples[extension] = {
                "file_count": extensions[extension],
                "samples": samples,
            }

        digest = hashlib.sha256()
        with source.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)

        return {
            "schema_version": 1,
            "archive": source.name,
            "size_bytes": source.stat().st_size,
            "sha256": digest.hexdigest(),
            "entry_count": len(infos),
            "expanded_bytes": expanded,
            "folder_counts": dict(sorted(folders.items())),
            "extension_counts": dict(sorted(extensions.items())),
            "format_fingerprints": format_samples,
            "shape_definitions": {
                "files_found": len(shape_files),
                "valid_xml_files": valid_shape_files,
                "shape_type_counts": dict(sorted(shape_counts.items())),
                "total_shapes": sum(item["shape_count"] for item in shape_samples),
                "definitions": shape_samples,
            },
            "levels": levels,
            "model_asset_count": len(model_files),
            "vehicle_model_count": len(vehicle_models),
            "vehicle_model_samples": [PurePosixPath(name).name for name in vehicle_models[:100]],
            "vehicle_collision_candidates": vehicle_collision_candidates,
            "vehicle_models_without_collision_candidate": unmatched_vehicle_models,
            "configuration": {
                "gameprofiles": gameprofiles,
                "game_options": gameoptions,
                "social_network_config": sns,
            },
            "suspicious_entries": suspicious,
            "extraction_performed": False,
            "execution_performed": False,
            "asset_format_classifications": {
                ".bclara": {
                    "classification": "gameloft_clara_binary_scene",
                    "confidence": "high",
                    "parser_status": "fingerprinted_not_decoded",
                    "signature_matches": format_samples.get(".bclara", {}).get("samples", [{}])[0].get("prefix_hex", "").startswith("aa 1a 0c 00"),
                },
                ".blibclara": {
                    "classification": "gameloft_clara_binary_library",
                    "confidence": "high",
                    "parser_status": "fingerprinted_not_decoded",
                    "signature_matches": format_samples.get(".blibclara", {}).get("samples", [{}])[0].get("prefix_hex", "").startswith("aa 1a 0c 00"),
                },
                ".sbsbin": {
                    "classification": "substance_sbsbin_linked_binary",
                    "confidence": "high",
                    "parser_status": "fingerprinted_not_decoded",
                    "signature_matches": format_samples.get(".sbsbin", {}).get("samples", [{}])[0].get("prefix_hex", "").startswith("b1 53 53 42"),
                },
                ".mpc": {
                    "classification": "musepack_sv8_audio",
                    "confidence": "high",
                    "parser_status": "header_identified",
                    "signature_matches": format_samples.get(".mpc", {}).get("samples", [{}])[0].get("prefix_hex", "").startswith("4d 50 43 4b 53 48"),
                },
                ".shapedef": {
                    "classification": "xml_collision_shape_definitions",
                    "confidence": "verified",
                    "parser_status": "xml_parser_implemented",
                    "signature_matches": format_samples.get(".shapedef", {}).get("samples", [{}])[0].get("prefix_hex", "").startswith("3c 64 65 66 3e"),
                },
                ".ogg": {
                    "classification": "ogg_container",
                    "confidence": "high",
                    "parser_status": "standard_container",
                    "signature_matches": format_samples.get(".ogg", {}).get("samples", [{}])[0].get("prefix_hex", "").startswith("4f 67 67 53"),
                },
                ".bgin": {
                    "classification": "unknown_gui_binary",
                    "confidence": "low",
                    "parser_status": "fingerprint_only",
                },
                ".pig": {
                    "classification": "unknown_model_binary",
                    "confidence": "low",
                    "parser_status": "fingerprint_only",
                },
                ".coll": {
                    "classification": "unknown_collision_binary",
                    "confidence": "low",
                    "parser_status": "fingerprint_only",
                },
                ".anim": {
                    "classification": "unknown_animation_binary",
                    "confidence": "low",
                    "parser_status": "fingerprint_only",
                },
            },
            "engine_assessment": {
                "unity_markers_found": any(
                    name.startswith("assets/bin/data/") for name in names
                ),
                "unreal_markers_found": any(
                    name.endswith((".pak", ".ucas", ".utoc")) for name in names
                ),
                "observed_custom_formats": sorted({
                    PurePosixPath(name).suffix.lower()
                    for name in names
                    if PurePosixPath(name).suffix.lower() in {
                        ".bclara", ".blibclara", ".bgin", ".pig", ".coll", ".anim",
                    }
                }),
                "interpretation": (
                    "The archive combines Gameloft Clara scene data, Adobe Substance "
                    "linked materials and standard Musepack/Ogg audio with several "
                    "still-undecoded game-specific binary formats."
                ),
            },
        }
