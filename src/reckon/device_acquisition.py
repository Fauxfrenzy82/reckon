"""Acquire an app already installed on an authorized Android device via ADB.

This uses ordinary package-manager paths and shared-storage OBB paths. It does
not bypass Play protections, access private app data, or execute the APKs.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Sequence


class DeviceAcquisitionError(RuntimeError):
    """Raised when ADB/device package acquisition cannot complete."""


PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$")


def _run(command: Sequence[str], *, timeout: int = 120) -> str:
    try:
        result = subprocess.run(
            list(command), check=True, capture_output=True, text=True, timeout=timeout
        )
    except FileNotFoundError as exc:
        raise DeviceAcquisitionError(
            "ADB executable not found; install Android platform-tools."
        ) from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or str(exc)).strip()
        raise DeviceAcquisitionError(f"ADB command failed: {detail}") from exc
    except subprocess.TimeoutExpired as exc:
        raise DeviceAcquisitionError("ADB command timed out.") from exc
    return result.stdout.strip()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def acquire_installed_package(
    package_id: str,
    output_dir: Path,
    *,
    serial: str | None = None,
    adb: str = "adb",
) -> dict[str, object]:
    """Pull all installed APK splits and accessible OBB data for one package."""
    if not PACKAGE_RE.fullmatch(package_id):
        raise ValueError("A valid fully-qualified Android package ID is required.")
    if shutil.which(adb) is None:
        raise DeviceAcquisitionError("ADB executable not found; install Android platform-tools.")

    base_cmd = [adb]
    if serial:
        base_cmd.extend(["-s", serial])
    state = _run([*base_cmd, "get-state"])
    if state != "device":
        raise DeviceAcquisitionError(f"ADB target is not ready (state: {state or 'unknown'}).")

    paths_text = _run([*base_cmd, "shell", "pm", "path", package_id])
    remote_paths = [
        line.removeprefix("package:").strip()
        for line in paths_text.splitlines()
        if line.strip().startswith("package:")
    ]
    if not remote_paths:
        raise DeviceAcquisitionError(
            f"{package_id} is not installed for the connected Android user/device."
        )

    root = output_dir.expanduser().resolve() / package_id
    apk_dir = root / "apks"
    apk_dir.mkdir(parents=True, exist_ok=True)
    artifacts: list[dict[str, object]] = []
    for index, remote in enumerate(remote_paths):
        filename = Path(remote).name or f"split-{index}.apk"
        if not filename.lower().endswith(".apk") or Path(filename).name != filename:
            filename = f"split-{index}.apk"
        destination = apk_dir / filename
        _run([*base_cmd, "pull", remote, str(destination)], timeout=300)
        if not destination.is_file() or destination.stat().st_size == 0:
            raise DeviceAcquisitionError(f"ADB pull produced no usable file for {remote}.")
        artifacts.append({
            "remote_path": remote,
            "file_name": filename,
            "size_bytes": destination.stat().st_size,
            "sha256": _sha256(destination),
            "local_path": str(destination),
        })

    version_text = _run([*base_cmd, "shell", "dumpsys", "package", package_id])
    version_name = re.search(r"(?m)^\s*versionName=([^\s]+)", version_text)
    version_code = re.search(r"(?m)^\s*versionCode=(\d+)", version_text)

    obb_remote = f"/sdcard/Android/obb/{package_id}"
    obb_dir = root / "obb"
    try:
        obb_result = _run(
            [*base_cmd, "shell", "ls", "-1", obb_remote]
        )
    except DeviceAcquisitionError:
        obb_result = ""
    obb_files: list[dict[str, object]] = []
    if obb_result and "No such file" not in obb_result and "Permission denied" not in obb_result:
        obb_dir.mkdir(parents=True, exist_ok=True)
        _run([*base_cmd, "pull", obb_remote, str(obb_dir)], timeout=900)
        for file in sorted(obb_dir.rglob("*")):
            if file.is_file():
                obb_files.append({
                    "file_name": file.name,
                    "size_bytes": file.stat().st_size,
                    "sha256": _sha256(file),
                    "local_path": str(file),
                })

    report: dict[str, object] = {
        "package_id": package_id,
        "device_serial": serial,
        "version_name": version_name.group(1) if version_name else None,
        "version_code": int(version_code.group(1)) if version_code else None,
        "source": "installed-device-adb",
        "apk_splits": artifacts,
        "obb_files": obb_files,
        "private_app_data_collected": False,
        "asset_delivery_note": (
            "Play Asset Delivery content may be stored outside the shared OBB directory "
            "or downloaded on demand; absence of OBB files does not prove assets are absent."
        ),
    }
    (root / "device-acquisition.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    return report
