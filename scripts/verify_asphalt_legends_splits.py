#!/usr/bin/env python3
"""Verify the previously acquired Asphalt Legends split APK set before deeper analysis."""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
from typing import Any

EXPECTED_PACKAGE = "com.gameloft.android.ANMP.GloftA9HM"
EXPECTED_BASE_SHA256 = "003300d02cbe458ccdd3bfa0d4240d8389db9d8343ccbe90673e1b55c5ed7980"


def sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=pathlib.Path)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    metadata_path = root / "bundle-and-splits.json"
    if not metadata_path.is_file():
        raise SystemExit("Acquisition metadata is missing from the downloaded artifact.")
    metadata: dict[str, Any] = json.loads(metadata_path.read_text(encoding="utf-8"))
    rows = metadata.get("splits", [])
    if not rows or len(rows) != metadata.get("split_count"):
        raise SystemExit("Split manifest is empty or internally inconsistent.")

    verified = []
    total_bytes = 0
    for row in rows:
        name = pathlib.PurePosixPath(str(row.get("name", ""))).name
        target = root / "splits" / name
        if not target.is_file():
            raise SystemExit("Missing acquired split: " + name)
        actual_size = target.stat().st_size
        actual_hash = sha256(target)
        if actual_size != row.get("bytes") or actual_hash != row.get("sha256"):
            raise SystemExit("Split hash/size mismatch: " + name)
        total_bytes += actual_size
        verified.append({"name": name, "bytes": actual_size, "sha256": actual_hash})

    bases = [item for item in verified if item["name"].lower().startswith("asphalt-54.1.0a")]
    if len(bases) != 1:
        raise SystemExit("Expected exactly one Asphalt Legends 54.1.0a base APK.")
    if bases[0]["sha256"] != EXPECTED_BASE_SHA256:
        raise SystemExit("Base APK SHA-256 does not match the pinned 54.1.0a base.")

    summary_path = root / "apk-summary.txt"
    summary = (
        summary_path.read_text(encoding="utf-8", errors="replace")
        if summary_path.exists()
        else ""
    )
    if EXPECTED_PACKAGE not in summary or "54.1.0a" not in summary:
        raise SystemExit("Previously generated Android package summary does not match target.")

    result = {
        "status": "verified",
        "package": EXPECTED_PACKAGE,
        "version": "54.1.0a",
        "split_count": len(verified),
        "total_split_bytes": total_bytes,
        "base_apk_sha256": bases[0]["sha256"],
        "bundle_md5": metadata.get("bundle", {}).get("md5"),
        "bundle_md5_matches_mirror_listing": metadata.get("bundle", {}).get(
            "md5_matches_listing"
        ),
        "split_files": verified,
        "verification_scope": (
            "Every split's byte length and SHA-256 were recomputed after artifact transfer; "
            "the base APK was also checked against the pinned SHA-256."
        ),
    }
    (root / "split-transfer-verification.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
