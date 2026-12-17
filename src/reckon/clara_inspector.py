"""Read-only Clara v12 inspection for embedded Gameloft game data."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any
import zipfile

from .vendor.clara import bclara_editor, blibclara_library_editor, clara_common


class ClaraInspectionError(RuntimeError):
    """Raised when an embedded Clara archive cannot be inspected."""


def _walk_folder(
    folder: dict[str, Any],
    counts: Counter[str],
    entities: list[dict[str, Any]],
    names: dict[str, list[str]],
    depth: int = 0,
) -> None:
    if depth > 256:
        raise ClaraInspectionError("Clara folder nesting exceeds 256 levels")
    for record in folder.get("records", []):
        kind = str(record.get("kind", "unknown"))
        counts[kind] += 1
        if kind == "folder":
            nested = record.get("folder", {})
            names["folders"].append(str(nested.get("name", "")))
            _walk_folder(nested, counts, entities, names, depth + 1)
        elif kind == "entity":
            entities.append(record)
            if record.get("name"):
                names["entities"].append(str(record["name"]))
        elif kind in {"group", "movie", "multilayer"} and record.get("name"):
            names[f"{kind}s"].append(str(record["name"]))


_REFERENCE_PROPERTIES = {
    "CarId", "CarName", "CarVisualDefs", "CarChassisDef", "CarPhysicsDef",
    "GhostVisualDef", "InfectedVisualDef", "PoliceVisualDef", "EngineSound",
    "EngineSoundForNPC", "AvailableInGame", "Country", "Region", "Manufactorer",
    "Class", "Year", "Model", "ReflectedModel", "Materials", "SimpleMtls",
    "GarageMtls", "OverrideLODs", "CollisionShapeName", "CollisionShape",
    "ShapeDefName", "CollisionMaterial", "CarHeight", "CarWidth", "CarLength",
    "Mass", "WheelBase", "FrontAxisWidth", "BackAxisWidth", "MaxSpeedKmH",
    "EngineMaxRPM", "EngineMaxTorque", "Drivetrain", "GearBoxTemplate",
    "FrictionMultiplier", "DestructionSpeed", "BreakSound", "Shader", "Passes",
    "DrawLayer", "Position", "Rotation", "Scale", "Camera", "Track", "Path",
    "Texture", "TextureName", "MaterialName",
}


def _safe_value(value: Any, depth: int = 0) -> Any:
    if depth > 4:
        return "<depth-limit>"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:240]
    if isinstance(value, bytes):
        return {"bytes_hex": value[:32].hex(), "size_bytes": len(value)}
    if isinstance(value, (list, tuple)):
        return [_safe_value(item, depth + 1) for item in value[:32]]
    if isinstance(value, dict):
        return {
            str(key): _safe_value(item, depth + 1)
            for key, item in list(value.items())[:32]
        }
    return str(value)[:240]


def _entity_index(entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    indexed = []
    for item in entities:
        properties = item.get("properties", [])
        property_names = [
            str(prop.get("name"))
            for prop in properties
            if isinstance(prop, dict) and prop.get("name") is not None
        ] if isinstance(properties, list) else []
        property_values = {}
        if isinstance(properties, list):
            for prop in properties:
                if (
                    isinstance(prop, dict)
                    and prop.get("name") in _REFERENCE_PROPERTIES
                    and "value" in prop
                ):
                    property_values[str(prop["name"])] = {
                        "type": prop.get("type_name"),
                        "value": _safe_value(prop.get("value")),
                    }
        indexed.append({
            "class": item.get("class"),
            "name": item.get("name"),
            "opaque": bool(item.get("opaque")),
            "property_names": property_names[:80],
            "property_values": property_values,
        })
    return indexed


def _summarize_clara_document(
    document: dict[str, Any],
) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    entities: list[dict[str, Any]] = []
    names: dict[str, list[str]] = {
        "folders": [],
        "entities": [],
        "groups": [],
        "movies": [],
        "multilayers": [],
    }
    root = document.get("root", {})
    names["folders"].append(str(root.get("name", "")))
    _walk_folder(root, counts, entities, names)
    class_counts = Counter(str(item.get("class", "<unknown>")) for item in entities)
    opaque_count = sum(bool(item.get("opaque")) for item in entities)
    entity_index = _entity_index(entities)
    return {
        "library_name": document.get("library_name"),
        "root_folder": root.get("name"),
        "entity_mode": document.get("entity_mode"),
        "record_counts": dict(sorted(counts.items())),
        "entity_count": len(entities),
        "opaque_entity_count": opaque_count,
        "entity_class_counts": dict(sorted(class_counts.items())),
        "record_names": {key: values[:500] for key, values in names.items()},
        "entity_samples": entity_index[:100],
        "entity_index": entity_index,
    }


def inspect_clara_archive(archive_path: Path) -> dict[str, Any]:
    """Parse embedded BLIBCLARA schema and all BCLARA level files read-only."""
    if not archive_path.is_file():
        raise ClaraInspectionError(f"game-data archive does not exist: {archive_path}")

    with zipfile.ZipFile(archive_path) as archive:
        members = [
            info.filename for info in archive.infolist()
            if not info.is_dir()
        ]
        blib_files = sorted(
            name for name in members if name.lower().endswith(".blibclara")
        )
        bclara_files = sorted(
            name for name in members if name.lower().endswith(".bclara")
        )
        if len(blib_files) != 1:
            raise ClaraInspectionError(
                f"expected exactly one embedded BLIBCLARA schema, found {len(blib_files)}"
            )
        blib_name = blib_files[0]
        blib_data = archive.read(blib_name)
        blib_report: dict[str, Any] = {
            "path": blib_name,
            "size_bytes": len(blib_data),
            "sha256": clara_common.sha256(blib_data),
        }
        schema = None
        schema_hash = None
        try:
            schema = clara_common.parse_schema(blib_data)
            schema_hash = clara_common.sha256(blib_data[:schema.end])
            manifest = blibclara_library_editor.decode_file(blib_data, blib_name)
            rebuilt = blibclara_library_editor.encode_manifest(blib_data, manifest)
            libraries = manifest.get("libraries", [])
            blib_report.update({
                "status": "parsed",
                "schema_header": schema.header,
                "schema_end_offset": schema.end,
                "schema_sha256": schema_hash,
                "parameter_count": len(schema.params),
                "class_count": len(schema.classes),
                "class_names": [item.name for item in schema.classes],
                "schema_definition": clara_common.schema_json(schema),
                "library_count": len(libraries),
                "library_names": [item.get("name") for item in libraries],
                "entity_count": len(manifest.get("entities", [])),
                "library_entity_class_counts": dict(sorted(
                    Counter(
                        str(item.get("class", "<unknown>"))
                        for item in manifest.get("entities", [])
                    ).items()
                )),
                "library_entity_index": _entity_index(manifest.get("entities", [])),
                "byte_identical_roundtrip": rebuilt == blib_data,
            })
        except Exception as exc:
            blib_report.update({
                "status": "parse_failed",
                "error": f"{type(exc).__name__}: {exc}",
                "byte_identical_roundtrip": False,
            })

        level_reports = []
        for name in bclara_files:
            data = archive.read(name)
            item: dict[str, Any] = {
                "path": name,
                "size_bytes": len(data),
                "sha256": clara_common.sha256(data),
            }
            try:
                mode = "semantic"
                semantic_error = None
                try:
                    if schema is None or schema_hash is None:
                        raise ClaraInspectionError("BLIBCLARA schema was not parsed")
                    document = bclara_editor.decode_bytes(
                        data,
                        name,
                        schema=schema,
                        schema_sha256=schema_hash,
                    )
                except Exception as exc:
                    semantic_error = f"{type(exc).__name__}: {exc}"
                    mode = "raw"
                    document = bclara_editor.decode_bytes(data, name)
                rebuilt = bclara_editor.encode_document(
                    document,
                    schema=schema if mode == "semantic" else None,
                    schema_sha256=schema_hash if mode == "semantic" else None,
                )
                item.update({
                    "status": "parsed",
                    "marker": bclara_editor.MARKER,
                    "version": bclara_editor.VERSION,
                    "semantic_error": semantic_error,
                    "byte_identical_roundtrip": rebuilt == data,
                    **_summarize_clara_document(document),
                })
            except Exception as exc:
                item.update({
                    "status": "parse_failed",
                    "error": f"{type(exc).__name__}: {exc}",
                    "byte_identical_roundtrip": False,
                })
            level_reports.append(item)

    all_roundtrips = (
        blib_report.get("byte_identical_roundtrip") is True
        and bool(level_reports)
        and all(item.get("byte_identical_roundtrip") is True for item in level_reports)
    )
    return {
        "archive": str(archive_path),
        "blibclara": blib_report,
        "bclara_file_count": len(bclara_files),
        "bclara_files": level_reports,
        "all_byte_identical_roundtrips": all_roundtrips,
        "parse_failures": (
            (1 if blib_report.get("status") != "parsed" else 0)
            + sum(item.get("status") != "parsed" for item in level_reports)
        ),
    }
