#!/usr/bin/env python3
"""Extract package and Android manifest metadata from every Asphalt Legends split."""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
from typing import Any

PACKAGE_RE = re.compile(r"package:\s+name='([^']+)'")
VERSION_CODE_RE = re.compile(r"versionCode='([^']+)'")
VERSION_NAME_RE = re.compile(r"versionName='([^']+)'")
SPLIT_RE = re.compile(r"split='([^']+)'")
SDK_RE = re.compile(r"uses-sdk:.*?minSdkVersion='([^']+)'.*?targetSdkVersion='([^']+)'")


def run_aapt(aapt: pathlib.Path, apk: pathlib.Path, command: str) -> tuple[int, str, str]:
    result = subprocess.run(
        [str(aapt), "dump", command, str(apk)]
        if command == "badging"
        else [str(aapt), "dump", "xmltree", str(apk), "AndroidManifest.xml"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode, result.stdout, result.stderr


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--splits", required=True, type=pathlib.Path)
    parser.add_argument("--output", required=True, type=pathlib.Path)
    parser.add_argument("--aapt", required=True, type=pathlib.Path)
    args = parser.parse_args()

    split_dir = args.splits.resolve(strict=True)
    output = args.output.resolve()
    aapt = args.aapt.resolve(strict=True)
    output.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []

    for apk in sorted(split_dir.glob("*.apk")):
        code, badging, badging_error = run_aapt(aapt, apk, "badging")
        _, xmltree, xmltree_error = run_aapt(aapt, apk, "xmltree")
        name = apk.name
        (output / f"{name}.badging.txt").write_text(
            badging + badging_error, encoding="utf-8"
        )
        (output / f"{name}.manifest-tree.txt").write_text(
            xmltree + xmltree_error, encoding="utf-8"
        )
        package_match = PACKAGE_RE.search(badging)
        version_code_match = VERSION_CODE_RE.search(badging)
        version_name_match = VERSION_NAME_RE.search(badging)
        split_match = SPLIT_RE.search(badging)
        sdk_match = SDK_RE.search(badging)
        delivery_markers = [
            marker for marker in (
                "dist:module",
                "dist:delivery",
                "dist:on-demand",
                "dist:install-time",
                "dist:fast-follow",
                "com.android.vending.asset-pack",
                "asset-pack",
            )
            if marker.lower() in xmltree.lower()
        ]
        rows.append({
            "file": name,
            "aapt_exit_code": code,
            "package": package_match.group(1) if package_match else None,
            "version_code": version_code_match.group(1) if version_code_match else None,
            "version_name": version_name_match.group(1) if version_name_match else None,
            "split_name": split_match.group(1) if split_match else None,
            "min_sdk": sdk_match.group(1) if sdk_match else None,
            "target_sdk": sdk_match.group(2) if sdk_match else None,
            "delivery_markers": delivery_markers,
            "badging_error": badging_error[:2000] if code else None,
            "manifest_tree_error": xmltree_error[:2000] if xmltree_error else None,
            "manifest_tree_file": f"{name}.manifest-tree.txt",
        })

    result = {
        "split_count": len(rows),
        "aapt": str(aapt),
        "splits": rows,
        "all_package_names_match": len({
            row["package"] for row in rows if row["package"]
        }) <= 1,
        "asset_delivery_markers_found": any(row["delivery_markers"] for row in rows),
    }
    (output / "split-manifest-audit.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
