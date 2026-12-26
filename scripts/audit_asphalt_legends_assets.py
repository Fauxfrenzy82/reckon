#!/usr/bin/env python3
"""Parse Asphalt Legends' embedded Gameloft asset formats using RECKON's readers."""
from __future__ import annotations

import collections
import json
import pathlib
import tempfile
import zipfile
from typing import Any

from reckon.clara_inspector import ClaraInspectionError, inspect_clara_archive
from reckon.game_data_inspector import GameDataInspectionError, inspect_game_data
from reckon.pig_inspector import PigFormatError, inspect_pig_geometry_archive
from reckon.texture_inspector import TextureFormatError, inspect_pvr

RELEVANT_EXTENSIONS = {
    ".pig", ".bclara", ".blibclara", ".shapedef", ".sbsbin",
    ".mpc", ".ogg", ".bgin", ".coll", ".anim",
}
TEXTURE_EXTENSIONS = {".pvr"}
CONFIG_PATH_PARTS = {"gameprofiles", "gameoptions", "sns"}
MAX_RELEVANT_BYTES = 3 * 1024**3
MAX_TEXTURE_BYTES = 256 * 1024**2


def relative_asset_path(name: str) -> str | None:
    path = pathlib.PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name:
        return None
    parts = list(path.parts)
    if parts and parts[0] == "assets":
        parts = parts[1:]
    if not parts:
        return None
    return pathlib.PurePosixPath(*parts).as_posix()


def write_json(path: pathlib.Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--splits", required=True, type=pathlib.Path)
    parser.add_argument("--output", required=True, type=pathlib.Path)
    args = parser.parse_args()

    split_dir = args.splits.resolve(strict=True)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    apk_files = sorted(split_dir.glob("*.apk"))
    if not apk_files:
        raise SystemExit("No split APK files were available for asset parsing.")

    split_summary = []
    texture_rows = []
    included_paths: set[str] = set()
    duplicates = []
    total_relevant_bytes = 0
    temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="reckon-asphalt-assets-"))
    subset_path = temp_dir / "game-assets-subset.zip"

    try:
        with zipfile.ZipFile(subset_path, "w", compression=zipfile.ZIP_STORED) as subset:
            for apk in apk_files:
                ext_counts: collections.Counter[str] = collections.Counter()
                game_data_candidate = False
                with zipfile.ZipFile(apk) as source:
                    for info in source.infolist():
                        if info.is_dir():
                            continue
                        relative = relative_asset_path(info.filename)
                        if relative is None:
                            continue
                        path = pathlib.PurePosixPath(relative)
                        ext = path.suffix.lower() or "[none]"
                        if info.filename.startswith("assets/"):
                            ext_counts[ext] += 1

                        config_path = any(part.lower() in CONFIG_PATH_PARTS for part in path.parts)
                        include = ext in RELEVANT_EXTENSIONS or (
                            ext == ".json" and config_path
                        )
                        if include:
                            if relative in included_paths:
                                duplicates.append({"split": apk.name, "path": relative})
                                continue
                            total_relevant_bytes += info.file_size
                            if total_relevant_bytes > MAX_RELEVANT_BYTES:
                                raise SystemExit(
                                "Relevant asset subset exceeds 3 GiB safety limit."
                            )
                            subset.writestr(
                                relative, source.read(info), compress_type=zipfile.ZIP_STORED
                            )
                            included_paths.add(relative)
                            if (
                                relative.startswith(("levels/", "models/", "collisions/",
                                                     "gameprofiles/", "gameoptions/", "sns/"))
                            ):
                                game_data_candidate = True

                        if ext in TEXTURE_EXTENSIONS:
                            if info.file_size > MAX_TEXTURE_BYTES:
                                texture_rows.append({
                                    "split": apk.name, "path": info.filename,
                                    "bytes": info.file_size, "status": "skipped_size_limit",
                                })
                                continue
                            try:
                                texture_info = inspect_pvr(source.read(info), info.filename)
                                texture_rows.append({
                                    "split": apk.name, "path": info.filename,
                                    "status": "parsed", **texture_info,
                                })
                            except (TextureFormatError, ValueError) as exc:
                                texture_rows.append({
                                    "split": apk.name, "path": info.filename,
                                    "bytes": info.file_size, "status": "parse_failed",
                                    "error": str(exc),
                                })

                split_summary.append({
                    "split": apk.name,
                    "asset_extension_counts": dict(sorted(ext_counts.items())),
                    "asset_entry_count": sum(ext_counts.values()),
                    "game_data_path_candidate": game_data_candidate,
                })

        with zipfile.ZipFile(subset_path) as subset:
            subset_entries = [item for item in subset.infolist() if not item.is_dir()]
            subset_extensions = collections.Counter(
                pathlib.PurePosixPath(item.filename).suffix.lower() or "[none]"
                for item in subset_entries
            )

        results: dict[str, Any] = {
            "split_count": len(apk_files),
            "split_summary": split_summary,
            "subset_entry_count": len(subset_entries),
            "subset_expanded_bytes": sum(item.file_size for item in subset_entries),
            "subset_extension_counts": dict(sorted(subset_extensions.items())),
            "duplicate_asset_paths": duplicates,
            "texture_count": len(texture_rows),
            "texture_parsed_count": sum(row["status"] == "parsed" for row in texture_rows),
            "texture_failed_count": sum(row["status"] == "parse_failed" for row in texture_rows),
            "non_execution": True,
        }

        try:
            game_report = inspect_game_data(subset_path)
            if not subset_entries:
                game_report["engine_assessment"]["interpretation"] = (
                    "No recognized extension-based game assets were present in this subset. "
                    "Track, vehicle, collision, PIG, Clara and texture decoders had no matching "
                    "payloads to inspect; engine classification remains undetermined."
                )
            write_json(output / "game-data-inspection.json", game_report)
            results["game_data"] = {
                "status": "no_known_extension_payloads" if not subset_entries else "parsed",
                "track_count": len(game_report.get("levels", [])),
                "vehicle_model_count": game_report.get("vehicle_model_count", 0),
                "collision_shape_count": game_report.get("shape_definitions", {}).get(
                    "files_found", 0
                ),
                "graphics_profiles": game_report.get("configuration", {}).get("gameprofiles"),
                "report": "game-data-inspection.json",
            }
        except (GameDataInspectionError, OSError, ValueError) as exc:
            results["game_data"] = {"status": "failed", "error": str(exc)}

        pig_names = [
            item.filename for item in subset_entries
            if item.filename.lower().endswith(".pig")
        ]
        if pig_names:
            try:
                pig_report = inspect_pig_geometry_archive(subset_path)
                write_json(output / "pig-geometry-inspection.json", pig_report)
                results["pig_geometry"] = {
                    "status": "parsed",
                    "pig_file_count": pig_report.get("pig_file_count"),
                    "parse_success_count": pig_report.get("parse_success_count"),
                    "parse_failure_count": pig_report.get("parse_failure_count"),
                    "total_objects": pig_report.get("total_objects"),
                    "total_meshes": pig_report.get("total_meshes"),
                    "total_vertices": pig_report.get("total_vertices"),
                    "total_indices": pig_report.get("total_indices"),
                    "decoded_mesh_count": pig_report.get("geometry_decode", {}).get(
                        "decoded_meshes"
                    ),
                    "invalid_mesh_count": pig_report.get("geometry_decode", {}).get(
                        "invalid_meshes"
                    ),
                    "encoding_counts": pig_report.get("geometry_decode", {}).get("encoding_counts"),
                    "report": "pig-geometry-inspection.json",
                }
            except (PigFormatError, OSError, ValueError, RuntimeError) as exc:
                results["pig_geometry"] = {"status": "failed", "error": str(exc)}
        else:
            results["pig_geometry"] = {"status": "not_found"}

        clara_names = [
            item.filename for item in subset_entries
            if item.filename.lower().endswith((".bclara", ".blibclara"))
        ]
        if clara_names:
            try:
                clara_report = inspect_clara_archive(subset_path)
                write_json(output / "clara-inspection.json", clara_report)
                results["clara"] = {
                    "status": "parsed",
                    "blibclara_status": clara_report.get("blibclara", {}).get("status"),
                    "bclara_count": clara_report.get("bclara_file_count"),
                    "entity_count": clara_report.get("blibclara", {}).get("entity_count"),
                    "entity_class_counts": clara_report.get("blibclara", {}).get(
                        "library_entity_class_counts"
                    ),
                    "all_byte_identical_roundtrips": clara_report.get(
                        "all_byte_identical_roundtrips"
                    ),
                    "report": "clara-inspection.json",
                }
            except (ClaraInspectionError, OSError, ValueError, RuntimeError) as exc:
                results["clara"] = {"status": "failed", "error": str(exc)}
        else:
            results["clara"] = {"status": "not_found"}

        write_json(output / "pvr-texture-inventory.json", texture_rows)
        results["texture_report"] = "pvr-texture-inventory.json"
        write_json(output / "asset-format-audit.json", results)
        print(json.dumps(results, indent=2))
        return 0
    finally:
        import shutil

        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
