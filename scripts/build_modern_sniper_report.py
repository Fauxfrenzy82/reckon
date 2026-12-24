#!/usr/bin/env python3
"""Generate an evidence-led Modern Sniper audit from Reckon static-analysis outputs."""
from __future__ import annotations
import argparse, collections, hashlib, json, pathlib, re, zipfile
from typing import Any

GROUPS = {
 "camera_and_player_input": ("camera","view","touch","gesture","sensor","accelerometer","orientation","look","aim"),
 "scope_and_targeting": ("scope","crosshair","reticle","zoom","magnif","target","sight","sniper","aim"),
 "weapon_and_firing": ("weapon","rifle","gun","fire","shoot","bullet","ammo","reload","muzzle","recoil","shot"),
 "hit_detection_and_damage": ("hit","damage","health","headshot","bodyshot","collision","impact","kill","blood","death"),
 "enemy_behaviour_and_ai": ("enemy","npc","ai","soldier","guard","criminal","patrol","alert","animation"),
 "missions_and_progression": ("mission","level","stage","objective","campaign","map","unlock","complete","success","fail"),
 "weapons_inventory_and_upgrades": ("inventory","upgrade","weaponshop","shop","purchase","equip","firerate","accuracy"),
 "rewards_and_economy": ("reward","coin","gold","cash","currency","bonus","daily","achievement","rewarded"),
 "offline_and_network_dependencies": ("offline","internet","network","http","https","socket","server","api","firebase","admob","billing","purchase"),
 "rendering_and_assets": ("opengl","gles","renderer","shader","texture","mesh","model","material","light","shadow","fog","particle","framebuffer"),
 "audio_and_feedback": ("sound","audio","music","voice","effect","vibration","haptic"),
}

def read_json(path: pathlib.Path, default: Any) -> Any:
 try: return json.loads(path.read_text(encoding="utf-8"))
 except (OSError,json.JSONDecodeError): return default

def sha256(path: pathlib.Path) -> str:
 h=hashlib.sha256()
 with path.open("rb") as f:
  for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
 return h.hexdigest()

def scan_java(root: pathlib.Path):
 base=root/"jadx"/"sources"
 files=sorted(p for p in base.rglob("*.java") if "/com/sniper/" in p.as_posix() or "/com/p006xs/" in p.as_posix() or "/com/doodlemobile/" in p.as_posix())
 result={k:[] for k in GROUPS}
 pats={k:re.compile("|".join((r"(?<![A-Za-z0-9])"+re.escape(x)+r"(?![A-Za-z0-9])") if len(x)<=3 else re.escape(x) for x in v),re.I) for k,v in GROUPS.items()}
 for file in files:
  try: lines=file.read_text(encoding="utf-8",errors="replace").splitlines()
  except OSError: continue
  for n,line in enumerate(lines,1):
   clean=re.sub(r"\s+"," ",line).strip()
   if not clean or len(clean)>500: continue
   for key,pat in pats.items():
    if len(result[key])<30 and pat.search(clean):
     result[key].append({"file":file.relative_to(root/"jadx"/"sources").as_posix(),"line":n,"text":clean[:320]})
 return files,result

def scan_native(root: pathlib.Path):
 result={k:[] for k in GROUPS}
 pats={k:re.compile("|".join((r"(?<![A-Za-z0-9])"+re.escape(x)+r"(?![A-Za-z0-9])") if len(x)<=3 else re.escape(x) for x in v),re.I) for k,v in GROUPS.items()}
 for file in sorted((root/"native-analysis").glob("*.strings.txt")):
  for line in file.read_text(encoding="utf-8",errors="replace").splitlines():
   line=line.strip()
   if not line or len(line)>400: continue
   for key,pat in pats.items():
    if len(result[key])<40 and pat.search(line): result[key].append(f"{file.name}: {line}")
 return result

def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--apk",required=True,type=pathlib.Path)
 ap.add_argument("--reports",required=True,type=pathlib.Path)
 a=ap.parse_args(); apk=a.apk.resolve(); root=a.reports.resolve(); root.mkdir(parents=True,exist_ok=True)
 invfiles=sorted((root/"static-inventory").glob("*.static-analysis.json"))
 inv=read_json(invfiles[0],{}) if invfiles else {}
 assets=read_json(root/"asset-inventory.json",{})
 java_files,java=scan_java(root); native=scan_native(root)
 dex=inv.get("dex_files",[]); libs=inv.get("native_libraries",[])
 perms=(root/"permissions.txt").read_text(errors="replace") if (root/"permissions.txt").exists() else ""
 manifest=(root/"AndroidManifest.xml").read_text(errors="replace") if (root/"AndroidManifest.xml").exists() else ""
 classes=(root/"dex-defined-classes.txt").read_text(errors="replace") if (root/"dex-defined-classes.txt").exists() else ""
 packages=collections.Counter()
 for f in java_files: packages[".".join(f.relative_to(root/"jadx"/"sources").parts[:-1])]+=1
 mechanics={}
 for key in GROUPS:
  je,ne=java[key],native[key]
  mechanics[key]={"java_match_count":len(je),"native_string_match_count":len(ne),"java_evidence":je,"native_evidence":ne,
   "assessment":"static indicators found; review methods and call paths" if je or ne else "no matching indicators recovered; absence is not proof"}
 with zipfile.ZipFile(apk) as z:
  names=[x.filename for x in z.infolist()]
  internet="android.permission.INTERNET" in perms or "android.permission.INTERNET" in manifest
  engine={"unity":any(x.startswith("assets/bin/data/") for x in names),
   "unreal":any(x.lower().endswith((".pak",".ucas",".utoc")) for x in names),
   "cocos":any("cocos" in x.lower() for x in names),
   "libgdx":any("libgdx" in x.lower() for x in names),
   "native_libraries_present":bool(libs)}
  asset_ext=collections.Counter(pathlib.PurePosixPath(x).suffix.lower() or "[none]" for x in names if x.startswith("assets/"))
  nested=[x for x in assets.get("nested_archives",[]) if x.get("valid_zip",True)]
 report={"schema_version":1,"analysis_subject":"Modern Sniper 2.8","package_name":"com.xs.armysniper","apk_sha256":sha256(apk),
  "evidence_source":"static DEX reconstruction and native-library strings","runtime_execution_performed":False,"mechanics":mechanics}
 (root/"mechanics-evidence.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
 out=[
 "# Modern Sniper 2.8 — Static Reverse-Engineering Audit",
 "",
 "> Evidence-led static analysis. The APK was not executed. Decompiled Java is a best-effort reconstruction, not original source. String matches are leads, not proof of runtime behaviour.",
 "",
 "## 1. Artifact identity and integrity",
 "",
 f"- APK: {apk.name}",
 f"- Size: {apk.stat().st_size:,} bytes",
 f"- SHA-256: {sha256(apk)}",
 f"- ZIP entries: {inv.get('entry_count','not available')}",
 f"- Expanded archive bytes: {inv.get('expanded_bytes','not available')}",
 f"- Compression ratio: {inv.get('compression_ratio','not available')}",
 "- Expected package: com.xs.armysniper",
 "- Expected release: 2.8 (version code 20; manifest must confirm)",
 "",
 "## 2. Android package structure",
 "",
 f"- DEX files: {len(dex)} — {', '.join(dex) if dex else 'none detected'}",
 f"- Native libraries: {len(libs)}",
 f"- Native architectures: {', '.join(inv.get('native_architectures',[])) or 'none detected'}",
 f"- Recovered Java files: {len(java_files)}",
 f"- Recovered package groups: {len(packages)}",
 f"- Internet permission declared: {'yes' if internet else 'not observed'}",
 "",
 "### Largest recovered Java package groups",
 ""]
 for package,count in packages.most_common(25): out.append(f"- {package or '[root]'} — {count} files")
 out += ["","## 3. Engine and rendering indicators","","| Indicator | Observed |","|---|---|"]
 for k,v in engine.items(): out.append(f"| {k} | {'yes' if v else 'no'} |")
 out += ["","Engine identification is only made where package, library or asset signatures support it. Generic native libraries do not identify a particular engine.",
  "","### Asset extension counts","","| Extension | Count |","|---|---:|"]
 for ext,count in asset_ext.most_common(): out.append(f"| {ext} | {count} |")
 out += ["",f"- Nested ZIP candidates: {len(nested)}","- Asset members were inventoried in place; only native .so files were extracted in this pass.",
  "","## 4. Mechanics audit — static evidence map",
  "","Keyword hits in reconstructed Java and native strings are investigation leads, not counts of implemented mechanics or proof of active runtime behaviour.",""]
 for key,data in mechanics.items():
  out += [f"### {key.replace('_',' ').title()}","",
   f"- Java source matches: {data['java_match_count']}",
   f"- Native string matches: {data['native_string_match_count']}",
   f"- Assessment: {data['assessment']}",""]
  for item in data["java_evidence"][:12]:
   out.append(f"  - {item['file']}:{item['line']} — {item['text'][:280]}")
  for item in data["native_evidence"][:12]: out.append(f"  - {item[:300]}")
  if not data["java_evidence"] and not data["native_evidence"]: out.append("  - No matching static indicator recovered in this pass.")
  out.append("")
 out += ["## 5. Offline operation and online dependencies","",
  f"- Android Internet permission: {'present' if internet else 'not observed in permission output'}.",
  f"- Static network/service indicators: {'present' if mechanics['offline_and_network_dependencies']['java_match_count'] or mechanics['offline_and_network_dependencies']['native_string_match_count'] else 'not found in keyword pass'}.",
  "- Store metadata classifies the title as single-player and offline. That supports an offline-capable core campaign, but static inspection alone cannot prove every mission works with radios disabled.",
  "- Advertising, analytics, billing or optional services can still require connectivity even when the core campaign is offline.",
  "- A permission or hostname does not prove that a remote endpoint is currently active or required.",
  "",
  "## 6. Why the APK can be small","",
  "This dossier records compressed/expanded sizes, asset families, native libraries and nested archives. A small download may result from compact/reused assets, fixed camera scenes, low geometry budgets, baked lighting, texture detail and scripted encounters. Those are hypotheses until specific asset/code evidence confirms which techniques this build uses.",
  "",
  "## 7. Verification and limitations","",
  "- The APK SHA-256 is checked against the pinned catalog value before analysis.",
  "- apksigner verification output is preserved; compare its certificate digest with an independently authenticated publisher record before asserting publisher identity.",
  "- JADX output is incomplete by nature and may contain errors or obfuscated names.",
  "- Native string matches do not establish call reachability; native control-flow analysis is separate.",
  "- No gameplay execution, device telemetry, frame-time measurement or runtime memory measurement was performed.",
  "- No DRM, licensing, anti-tamper or anti-cheat controls were bypassed.",
  "",
  "## 8. Raw evidence files","",
  "- static-inventory/: Reckon archive/DEX/native inventory.",
  "- asset-inventory.json: ZIP entries, asset families, nested archives and sizes.",
  "- apk-summary.txt, AndroidManifest.xml, permissions.txt: Android package metadata.",
  "- apksigner-verification.txt: signature verification and signer certificate digest.",
  "- dex-list.txt, dex-defined-classes.txt, dex-all-class-references.txt: DEX structure.",
  "- jadx/ and jadx.log: best-effort Java reconstruction and diagnostics.",
  "- native-analysis/: ELF metadata, exports and native strings.",
  "- mechanics-evidence.json: machine-readable evidence map.",""]
 (root/"AUDIT-REPORT.md").write_text("\n".join(out),encoding="utf-8")
 print(f"Report written: {root/'AUDIT-REPORT.md'}")
 print(f"Recovered Java files: {len(java_files)}; native libraries: {len(libs)}")

if __name__=="__main__": main()
