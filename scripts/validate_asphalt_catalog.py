"""Validate the evidence-state manifest before CI accepts a catalogue change."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "catalog" / "asphalt_targets.json"
EXPECTED = {
    "com.gameloft.android.ANMP.GloftA9HM",
    "com.gameloft.android.ANMP.GloftA8HM",
    "com.gameloft.android.ANMP.GloftAGHM",
}


def main() -> int:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1:
        raise SystemExit("Unsupported Asphalt catalogue schema_version")
    targets = data.get("targets")
    if not isinstance(targets, list):
        raise SystemExit("targets must be a JSON array")
    packages = [item.get("package_id") for item in targets]
    if len(packages) != len(set(packages)):
        raise SystemExit("Duplicate package_id in Asphalt catalogue")
    if set(packages) != EXPECTED:
        raise SystemExit(f"Expected exactly the three benchmark package IDs; found {packages}")
    nitro = next(
        item for item in targets
        if item.get("package_id") == "com.gameloft.android.ANMP.GloftAGHM"
    )
    if (
        nitro.get("latest_observed_version") != "1.8.0a"
        or nitro.get("latest_observed_version_code") != 18001
    ):
        raise SystemExit("Asphalt Nitro baseline must remain pinned to 1.8.0a / 18001")

    for target in targets:
        if target.get("acquisition_status") not in {"not_acquired", "acquired"}:
            raise SystemExit(f"Invalid acquisition_status for {target.get('id')}")
        if target.get("signature_status") not in {"not_verified", "verified"}:
            raise SystemExit(f"Invalid signature_status for {target.get('id')}")
        if target.get("signature_status") == "verified":
            evidence = target.get("verification_evidence")
            if (
                not isinstance(evidence, dict)
                or not evidence.get("sha256")
                or not evidence.get("certificate_sha256")
            ):
                raise SystemExit(
                    f"{target.get('id')} claims verified without hash and certificate evidence"
                )
        if not isinstance(target.get("binary_candidates"), list):
            raise SystemExit(f"binary_candidates must be an array for {target.get('id')}")
        for candidate in target["binary_candidates"]:
            if candidate.get("trust") not in {
                "third_party_candidate", "third_party_listing_only"
            }:
                raise SystemExit(f"Unrecognized candidate trust tier in {target.get('id')}")
    print(f"Validated {len(targets)} Asphalt targets; evidence states are internally consistent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
