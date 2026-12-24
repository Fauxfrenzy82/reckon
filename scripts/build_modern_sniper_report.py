#!/usr/bin/env python3
"""Build an evidence-led static audit report for the Modern Sniper APK."""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import pathlib
import re
import zipfile
from typing import Any

GROUPS = {
    "camera_and_player_input": (
        "camera", "view", "touch", "gesture", "sensor", "accelerometer",
        "orientation", "look", "aim",
    ),
    "scope_and_targeting": (
        "scope", "crosshair", "reticle", "zoom", "magnif", "target",
        "sight", "sniper", "aim",
    ),
    "weapon_and_firing": (
        "weapon", "rifle", "gun", "fire", "shoot", "bullet", "ammo",
        "reload", "muzzle", "recoil", "shot",
    ),
    "hit_detection_and_damage": (
        "hit", "damage", "health", "headshot", "bodyshot", "collision",
        "impact", "kill", "blood", "death", "hitEnemy",
    ),
    "enemy_behaviour_and_ai": (
        "enemy", "npc", "soldier", "guard", "criminal", "patrol",
        "alert", "animation", "enemyAI",
    ),
    "missions_and_progression": (
        "mission", "level", "stage", "objective", "campaign", "map",
        "unlock", "complete", "success", "fail",
    ),
    "weapons_inventory_and_upgrades": (
        "inventory", "upgrade", "weaponshop", "shop", "purchase",
        "equip", "firerate", "accuracy",
    ),
    "rewards_and_economy": (
        "reward", "coin", "gold", "cash", "currency", "bonus",
        "daily", "achievement", "rewarded",
    ),
    "offline_and_network_dependencies": (
        "offline", "internet", "network", "http", "https", "socket",
        "server", "api", "firebase", "admob", "billing", "purchase",
    ),
    "rendering_and_assets": (
        "opengl", "gles", "renderer", "shader", "texture", "mesh",
        "model", "material", "light", "shadow", "fog", "particle",
        "framebuffer",
    ),
    "audio_and_feedback": (
        "sound", "audio", "music", "voice", "effect", "vibration",
        "haptic",
    ),
}


def read_json(path: pathlib.Path, default: Any) -> Any:
    """Read JSON, returning a default when the file is absent or invalid."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def sha256(path: pathlib.Path) -> str:
    """Calculate a streaming SHA-256 digest."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compile_patterns() -> dict[str, re.Pattern[str]]:
    """Compile search terms, using word boundaries for very short tokens."""
    patterns = {}
    for group, words in GROUPS.items():
        terms = []
        for word in words:
            if len(word) <= 3:
                terms.append(
                    r"(?<![A-Za-z0-9])"
                    + re.escape(word)
                    + r"(?![A-Za-z0-9])"
                )
            else:
                terms.append(re.escape(word))
        patterns[group] = re.compile("|".join(terms), re.IGNORECASE)
    return patterns


def scan_java(root: pathlib.Path) -> tuple[list[pathlib.Path], dict[str, list[dict]]]:
    """Search game-specific Java sources, excluding most bundled SDK code."""
    source_root = root / "jadx" / "sources"
    prefixes = ("/com/sniper/", "/com/p006xs/", "/com/doodlemobile/")
    files = sorted(
        path
        for path in source_root.rglob("*.java")
        if any(prefix in path.as_posix() for prefix in prefixes)
    )
    evidence = {group: [] for group in GROUPS}
    patterns = compile_patterns()

    for file_path in files:
        try:
            source_lines = file_path.read_text(
                encoding="utf-8", errors="replace"
            ).splitlines()
        except OSError:
            continue

        for line_number, line in enumerate(source_lines, 1):
            clean = re.sub(r"\s+", " ", line).strip()
            if not clean or len(clean) > 500:
                continue
            for group, pattern in patterns.items():
                if len(evidence[group]) >= 30 or not pattern.search(clean):
                    continue
                evidence[group].append(
                    {
                        "file": file_path.relative_to(source_root).as_posix(),
                        "line": line_number,
                        "text": clean[:320],
                    }
                )
    return files, evidence


def scan_native(root: pathlib.Path) -> dict[str, list[str]]:
    """Search extracted native-library strings for subsystem indicators."""
    evidence = {group: [] for group in GROUPS}
    patterns = compile_patterns()
    string_files = sorted((root / "native-analysis").glob("*.strings.txt"))

    for file_path in string_files:
        source_lines = file_path.read_text(
            encoding="utf-8", errors="replace"
        ).splitlines()
        for line in source_lines:
            clean = line.strip()
            if not clean or len(clean) > 400:
                continue
            for group, pattern in patterns.items():
                if len(evidence[group]) >= 40 or not pattern.search(clean):
                    continue
                evidence[group].append(f"{file_path.name}: {clean}")
    return evidence


def build_mechanics(
    java_evidence: dict[str, list[dict]],
    native_evidence: dict[str, list[str]],
) -> dict[str, dict[str, Any]]:
    """Combine Java and native indicators into a machine-readable evidence map."""
    mechanics = {}
    for group in GROUPS:
        java_items = java_evidence[group]
        native_items = native_evidence[group]
        found = bool(java_items or native_items)
        mechanics[group] = {
            "java_match_count": len(java_items),
            "native_string_match_count": len(native_items),
            "java_evidence": java_items,
            "native_evidence": native_items,
            "assessment": (
                "static indicators found; review methods and call paths"
                if found
                else "no matching indicators recovered; absence is not proof"
            ),
        }
    return mechanics


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apk", required=True, type=pathlib.Path)
    parser.add_argument("--reports", required=True, type=pathlib.Path)
    args = parser.parse_args()

    apk = args.apk.resolve()
    root = args.reports.resolve()
    root.mkdir(parents=True, exist_ok=True)

    inventory_files = sorted(
        (root / "static-inventory").glob("*.static-analysis.json")
    )
    inventory = read_json(inventory_files[0], {}) if inventory_files else {}
    assets = read_json(root / "asset-inventory.json", {})

    java_files, java_evidence = scan_java(root)
    native_evidence = scan_native(root)
    mechanics = build_mechanics(java_evidence, native_evidence)

    dex_files = inventory.get("dex_files", [])
    native_libraries = inventory.get("native_libraries", [])
    native_architectures = inventory.get("native_architectures", [])

    permissions_path = root / "permissions.txt"
    permissions = (
        permissions_path.read_text(errors="replace")
        if permissions_path.exists()
        else ""
    )
    manifest_path = root / "AndroidManifest.xml"
    manifest = (
        manifest_path.read_text(errors="replace")
        if manifest_path.exists()
        else ""
    )
    internet_permission = (
        "android.permission.INTERNET" in permissions
        or "android.permission.INTERNET" in manifest
    )

    source_root = root / "jadx" / "sources"
    package_counts = collections.Counter()
    for file_path in java_files:
        relative = file_path.relative_to(source_root)
        package_counts[".".join(relative.parts[:-1])] += 1

    with zipfile.ZipFile(apk) as archive:
        member_names = [item.filename for item in archive.infolist()]
        engine_markers = {
            "libgdx": any("libgdx" in name.lower() for name in member_names),
            "unity": any(
                name.startswith("assets/bin/data/") for name in member_names
            ),
            "unreal": any(
                name.lower().endswith((".pak", ".ucas", ".utoc"))
                for name in member_names
            ),
            "cocos": any("cocos" in name.lower() for name in member_names),
            "native_libraries_present": bool(native_libraries),
        }
        asset_extensions = collections.Counter(
            pathlib.PurePosixPath(name).suffix.lower() or "[none]"
            for name in member_names
            if name.startswith("assets/")
        )

    mechanics_path = root / "mechanics-evidence.json"
    mechanics_report = {
        "schema_version": 1,
        "analysis_subject": "Modern Sniper 2.8",
        "package_name": "com.xs.armysniper",
        "apk_sha256": sha256(apk),
        "evidence_source": "static DEX reconstruction and native strings",
        "runtime_execution_performed": False,
        "mechanics": mechanics,
    }
    mechanics_path.write_text(
        json.dumps(mechanics_report, indent=2) + "\n",
        encoding="utf-8",
    )

    report_lines = [
        "# Modern Sniper 2.8 — Static Reverse-Engineering Report",
        "",
        "> Static analysis only. The APK was not executed. Decompiled Java is",
        "> a best-effort reconstruction; string matches are investigation leads.",
        "",
        "## Artifact identity",
        "",
        f"- APK: {apk.name}",
        f"- Size: {apk.stat().st_size:,} bytes",
        f"- SHA-256: {sha256(apk)}",
        f"- ZIP entries: {inventory.get('entry_count', 'not available')}",
        f"- Expanded bytes: {inventory.get('expanded_bytes', 'not available')}",
        f"- Compression ratio: {inventory.get('compression_ratio', 'not available')}",
        "- Expected package: com.xs.armysniper",
        "- Expected version: 2.8 (versionCode 20; verify against manifest)",
        "",
        "## Package structure",
        "",
        f"- DEX files: {len(dex_files)} — {', '.join(dex_files) or 'none'}",
        f"- Native libraries: {len(native_libraries)}",
        f"- Native ABIs: {', '.join(native_architectures) or 'none'}",
        f"- Recovered game Java files: {len(java_files)}",
        f"- Recovered game package groups: {len(package_counts)}",
        f"- Internet permission: {'present' if internet_permission else 'not observed'}",
        "",
        "## Engine indicators",
        "",
        "| Indicator | Observed |",
        "|---|---|",
    ]
    for name, present in engine_markers.items():
        report_lines.append(
            f"| {name} | {'yes' if present else 'no'} |"
        )

    report_lines.extend(
        [
            "",
            "## Asset extension counts",
            "",
            "| Extension | Count |",
            "|---|---:|",
        ]
    )
    for extension, count in asset_extensions.most_common():
        report_lines.append(f"| {extension} | {count} |")

    report_lines.extend(
        [
            "",
            "## Largest recovered game packages",
            "",
        ]
    )
    for package, count in package_counts.most_common(25):
        report_lines.append(f"- {package or '[root]'}: {count} source files")

    report_lines.extend(
        [
            "",
            "## Mechanics evidence map",
            "",
            "Matches are leads, not counts of implemented mechanics or proof",
            "that a code path is active at runtime.",
            "",
        ]
    )
    for group, data in mechanics.items():
        report_lines.extend(
            [
                f"### {group.replace('_', ' ').title()}",
                "",
                f"- Java matches: {data['java_match_count']}",
                f"- Native-string matches: {data['native_string_match_count']}",
                f"- Assessment: {data['assessment']}",
                "",
            ]
        )
        for item in data["java_evidence"][:10]:
            report_lines.append(
                f"  - {item['file']}:{item['line']} — {item['text'][:260]}"
            )
        for item in data["native_evidence"][:10]:
            report_lines.append(f"  - {item[:280]}")
        if not data["java_evidence"] and not data["native_evidence"]:
            report_lines.append("  - No matching indicator recovered.")
        report_lines.append("")

    report_lines.extend(
        [
            "## Offline and online dependencies",
            "",
            (
                "Store metadata classifies the game as single-player and offline. "
                "The APK also contains local mission data and assets. Static "
                "inspection cannot prove every mission works with radios disabled."
            ),
            (
                "Advertising, analytics, billing and optional platform services "
                "may still require connectivity."
            ),
            (
                "An Internet permission or hostname does not prove that a remote "
                "endpoint is required for the core campaign."
            ),
            "",
            "## Limitations",
            "",
            "- JADX reconstruction may be incomplete or contain decompiler errors.",
            "- Native strings do not establish call reachability.",
            "- No runtime gameplay, FPS, memory or network measurements were made.",
            "- No DRM or anti-tamper controls were bypassed.",
            "",
            "## Raw evidence",
            "",
            "- static-inventory/: Reckon APK inventory.",
            "- asset-inventory.json: archive and asset inventory.",
            "- AndroidManifest.xml and permissions.txt: package metadata.",
            "- apksigner-verification.txt: signature verification output.",
            "- jadx/: best-effort Java reconstruction.",
            "- native-analysis/: ELF, exports and native strings.",
            "- mechanics-evidence.json: machine-readable evidence map.",
            "",
        ]
    )

    report_path = root / "STATIC-REPORT.md"
    report_path.write_text("\n".join(report_lines), encoding="utf-8")
    print(f"Static report written: {report_path}")
    print(
        f"Recovered game Java files: {len(java_files)}; "
        f"native libraries: {len(native_libraries)}"
    )


if __name__ == "__main__":
    main()
