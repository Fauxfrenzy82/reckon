#!/usr/bin/env python3
"""Build a static, non-executing inventory and evidence-led Asphalt Legends report."""
from __future__ import annotations
import argparse
import collections
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import zipfile

PACKAGE = "com.gameloft.android.ANMP.GloftA9HM"
VERSION = "54.1.0a"
BASE_SHA256 = "003300d02cbe458ccdd3bfa0d4240d8389db9d8343ccbe90673e1b55c5ed7980"
BUNDLE_MD5 = "6f2333477bdb00e94b6e38d27b6399b5"

def digest(path, algorithm="sha256"):
    h = hashlib.new(algorithm)
    with pathlib.Path(path).open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def safe_path(name):
    p = pathlib.PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or "\\" in name:
        raise ValueError("Unsafe archive member: " + name)
    return p

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", required=True, type=pathlib.Path)
    ap.add_argument("--reports", required=True, type=pathlib.Path)
    args = ap.parse_args()
    bundle, root = args.bundle.resolve(), args.reports.resolve()
    root.mkdir(parents=True, exist_ok=True)
    if not zipfile.is_zipfile(bundle):
        raise SystemExit("Acquired bundle is not a readable ZIP/APKS container")
    hashes = {"bytes": bundle.stat().st_size, "md5": digest(bundle, "md5"),
              "sha256": digest(bundle)}
    hashes["md5_matches_listing"] = hashes["md5"] == BUNDLE_MD5
    hashes["listing_md5"] = BUNDLE_MD5
    split_dir = root / "splits"
    split_dir.mkdir(exist_ok=True)
    rows, nested, native_all, dex_all = [], [], [], []
    with zipfile.ZipFile(bundle) as outer:
        infos = [x for x in outer.infolist() if not x.is_dir()]
        expanded_total = sum(x.file_size for x in infos)
        if len(infos) > 100000 or expanded_total > 20 * 1024**3:
            raise SystemExit("Bundle exceeds safety limits")
        for info in infos:
            p = safe_path(info.filename)
            if p.suffix.lower() != ".apk":
                continue
            target = split_dir / p.name
            with outer.open(info) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst, 8 * 1024 * 1024)
            if target.stat().st_size != info.file_size:
                raise SystemExit("Split extraction size mismatch: " + p.name)
            rows.append({"name": p.name, "bytes": target.stat().st_size,
                         "sha256": digest(target), "path": str(target)})
    if not rows:
        raise SystemExit("No APK splits found")
    bases = [r for r in rows if re.search(r"(^|[-_])54\.1\.0a|^Asphalt", r["name"], re.I)]
    if not bases:
        bases = [r for r in rows if "base" in r["name"].lower()]
    if len(bases) != 1:
        raise SystemExit("Could not identify exactly one base APK: " + repr(bases))
    base = pathlib.Path(bases[0]["path"])
    if digest(base) != BASE_SHA256:
        raise SystemExit("Base APK SHA-256 mismatch: " + digest(base))
    for row in rows:
        apk = pathlib.Path(row["path"])
        exts, roots, largest, native, dex = collections.Counter(), collections.Counter(), [], [], []
        asset_count = asset_bytes = expanded = 0
        with zipfile.ZipFile(apk) as z:
            members = [x for x in z.infolist() if not x.is_dir()]
            if len(members) > 150000:
                raise SystemExit("APK member count exceeds cap: " + row["name"])
            for item in members:
                p = safe_path(item.filename)
                expanded += item.file_size
                exts[p.suffix.lower() or "[none]"] += 1
                roots[p.parts[0] if len(p.parts) > 1 else "[root]"] += 1
                largest.append({"path": item.filename, "compressed": item.compress_size,
                                "expanded": item.file_size})
                if item.filename.startswith("assets/"):
                    asset_count += 1
                    asset_bytes += item.file_size
                if item.filename.endswith(".dex"):
                    d = {"path": item.filename, "bytes": item.file_size}
                    dex.append(d)
                    dex_all.append({"split": row["name"], **d})
                if item.filename.startswith("lib/") and item.filename.endswith(".so"):
                    n = {"path": item.filename, "bytes": item.file_size}
                    native.append(n)
                    native_all.append({"split": row["name"], **n})
                if item.filename.lower().endswith((".zip", ".obb")) and item.file_size <= 1024**3:
                    try:
                        with tempfile.NamedTemporaryFile(suffix=".zip") as tmp:
                            with z.open(item) as src, pathlib.Path(tmp.name).open("wb") as dst:
                                shutil.copyfileobj(src, dst, 8 * 1024 * 1024)
                            if zipfile.is_zipfile(tmp.name):
                                with zipfile.ZipFile(tmp.name) as inner:
                                    inner_files = [x for x in inner.infolist() if not x.is_dir()]
                                    inner_ext = collections.Counter(
                                        pathlib.PurePosixPath(x.filename).suffix.lower() or "[none]"
                                        for x in inner_files)
                                    nested.append({
                                        "split": row["name"], "path": item.filename,
                                        "bytes": item.file_size, "entries": len(inner_files),
                                        "expanded_bytes": sum(x.file_size for x in inner_files),
                                        "extension_counts": dict(sorted(inner_ext.items())),
                                        "custom_asset_counts": {e: inner_ext.get(e, 0) for e in
                                            (".pig", ".bclara", ".blibclara", ".anim", ".coll",
                                             ".shapedef", ".pvr", ".ktx", ".astc")}})
                    except (zipfile.BadZipFile, OSError, RuntimeError):
                        pass
        row.update({"entry_count": len(members), "expanded_bytes": expanded,
                    "asset_entry_count": asset_count, "asset_expanded_bytes": asset_bytes,
                    "top_level_counts": dict(sorted(roots.items())),
                    "extension_counts": dict(sorted(exts.items())),
                    "largest_entries": sorted(
                        largest, key=lambda x: x["expanded"], reverse=True
                    )[:60],
                    "native_libraries": native, "dex_files": dex})
    evidence = {"bundle": hashes, "split_count": len(rows), "bundle_entry_count": len(infos),
                "bundle_expanded_bytes": expanded_total, "splits": rows,
                "native_libraries": native_all, "dex_files": dex_all,
                "nested_archives": nested, "non_execution": True}
    (root / "bundle-and-splits.json").write_text(json.dumps(evidence, indent=2) + "\n")
    sdk_root = pathlib.Path(os.environ.get("ANDROID_HOME", "/usr/local/lib/android/sdk"))
    analyzer = shutil.which("apkanalyzer") or str(
        sdk_root / "cmdline-tools/latest/bin/apkanalyzer"
    )
    summary = subprocess.run([analyzer, "apk", "summary", str(base)], capture_output=True,
                             text=True, check=False)
    (root / "apk-summary.txt").write_text(summary.stdout + summary.stderr)
    if summary.returncode or PACKAGE not in summary.stdout:
        raise SystemExit("apkanalyzer failed or package identity mismatch")
    md = ["# Asphalt Legends 54.1.0a — static acquisition and reverse-engineering audit", "",
          "- Package: " + PACKAGE, "- Bundle bytes: " + f"{hashes['bytes']:,}",
          "- Bundle MD5: " + hashes["md5"],
          "- APK.HOUSE listed MD5: " + BUNDLE_MD5,
          "- Bundle MD5 matches listing: " + str(hashes["md5_matches_listing"]),
          "- Bundle SHA-256: " + hashes["sha256"], "- APK splits: " + str(len(rows)),
          "- Base APK SHA-256: " + digest(base) + " (matches published base hash)", "",
          "## Evidence boundary", "",
          "Static analysis only. No APK code was executed and no game account was accessed. "
          "No DRM, anti-cheat, licensing, payment, or protected-download control was bypassed. "
          "A matching checksum proves byte identity against the checksum source, not publisher "
          "authorship. The signing certificate is checked independently in the workflow.", "",
          "## Bundle composition", "",
          "- Container entries: " + f"{len(infos):,}",
          "- Expanded bytes represented by entries: " + f"{expanded_total:,}",
          "- Native libraries: " + str(len(native_all)), "- DEX files: " + str(len(dex_all)),
          "- Nested ZIP/OBB archives recognized: " + str(len(nested)), "",
          "## Split inventory", "",
          "| Split APK | Bytes | Entries | Expanded bytes | Asset entries | "
          "Native libraries | DEX |",
          "|---|---:|---:|---:|---:|---:|---:|"]
    for r in sorted(rows, key=lambda x: x["bytes"], reverse=True):
        md.append("| " + r["name"] + " | " + f"{r['bytes']:,}" + " | " +
                  f"{r['entry_count']:,}" + " | " + f"{r['expanded_bytes']:,}" + " | " +
                  f"{r['asset_entry_count']:,}" + " | " + str(len(r["native_libraries"])) +
                  " | " + str(len(r["dex_files"])) + " |")
    md += ["", "## Largest packaged files", ""]
    for r in rows:
        for x in r["largest_entries"][:12]:
            md.append("- " + r["name"] + "::" + x["path"] + " — " + f"{x['expanded']:,}" + " bytes")
    md += ["", "## Nested archive signatures", ""]
    if nested:
        for x in nested:
            md.append(
                "- " + x["split"] + "::" + x["path"] + ": " + str(x["entries"])
                + " entries; " + f"{x['expanded_bytes']:,}"
                + " expanded bytes; format counts "
                + json.dumps(x["custom_asset_counts"], sort_keys=True)
            )
    else:
        md.append("No nested ZIP/OBB archives were recognized by the bounded scan.")
    md += ["", "## Native and managed-code evidence", "",
           "Native library names and sizes are recorded in bundle-and-splits.json. ELF headers, "
           "dynamic dependencies, exported symbols, strings, DEX tables and JADX reconstruction "
           "are emitted by subsequent workflow steps. Names and strings are leads, not proof of "
           "runtime call paths.", "", "## Technical limits", "",
           "- Static inventories do not establish frame rate, memory use, thermals, network "
           "protocol, or actual offline capability.",
           "- Asset formats are classified only when their structure is parsed and validated; "
           "extensions alone are not proof.",
           "- Physics constants, rendering algorithms and gameplay systems are not asserted "
           "without code or parsed asset evidence.", "",
           "## Reproducibility", "",
           "Machine-readable evidence: bundle-and-splits.json, apk-summary.txt, "
           "apksigner-verification.txt, asset-inventory.json and native-analysis/.", ""]
    (root / "ASPHALT-LEGENDS-STATIC-AUDIT.md").write_text("\n".join(md), encoding="utf-8")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
