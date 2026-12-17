"""Command-line interface for discovery, acquisition and local APK inspection."""

from __future__ import annotations

import json
import os
from pathlib import Path

import typer

from .acquisition import acquire as acquire_apk
from .discovery.fdroid import discover as discover_fdroid
from .discovery.github import discover_repository as discover_github_repository, search_repositories
from .discovery.apkmirror import discover as discover_apkmirror
from .discovery.registry import list_sources
from .inspector import InspectionError, inspect_apk
from .bundle_inspector import BundleInspectionError, inspect_bundle
from .device_acquisition import DeviceAcquisitionError, acquire_installed_package
from .discovery.remote_sources import (
    acquire_packrat,
    discover_apkcombo,
)
from .models import Provenance
from .am5_acquisition import acquire_asphalt_nitro_am5
from .static_analysis import StaticAnalysisError, write_report
from .game_data_inspector import GameDataInspectionError, inspect_game_data
from .clara_inspector import ClaraInspectionError, inspect_clara_archive
from .texture_inspector import TextureFormatError, export_texture_archive
from .pig_inspector import (
    PigFormatError, export_pig_archive, inspect_pig_archive,
    inspect_pig_geometry_archive,
)

app = typer.Typer(no_args_is_help=True, help="Reckon Android research lab.")


@app.command()
def discover(
    query: str | None = typer.Option(
        None, "--query", "-q", help="Filter by app name or package ID."
    ),
    limit: int = typer.Option(
        200, min=1, max=250000, help="Maximum package versions to return."
    ),
    acquire_package: str | None = typer.Option(
        None, "--acquire-package", help="Also acquire the latest indexed version of this package."
    ),
    output: Path = typer.Option(
        Path("./artifacts"), "--output", "-o", help="Artifact directory for optional acquisition."
    ),
) -> None:
    """Discover versions from signed F-Droid and IzzyOnDroid catalogues."""
    try:
        source_errors: dict[str, str] = {}
        candidates = discover_fdroid(
            query=query, limit=limit, source_errors=source_errors
        )
        result: dict[str, object] = {
            "candidates": [item.as_dict() for item in candidates],
            "source_errors": source_errors,
        }
        if acquire_package:
            matches = [item for item in candidates if item.package_id == acquire_package]
            if not matches:
                raise ValueError(
                    f"Package ID {acquire_package!r} was not present in the verified catalogue."
                )
            latest = max(matches, key=lambda item: item.version_code)
            result["acquisition"] = acquire_apk(latest, output)
        typer.echo(json.dumps(result, indent=2))
    except Exception as exc:
        raise typer.BadParameter(f"F-Droid discovery/acquisition failed: {exc}") from exc


@app.command()
def acquire(
    package_id: str = typer.Argument(..., help="Exact Android package ID from discover."),
    version_code: int = typer.Argument(..., min=1, help="Exact version code from discover."),
    output: Path = typer.Option(
        Path("./artifacts"), "--output", "-o", help="Artifact directory."
    ),
) -> None:
    """Download one exact signed-repository version and verify its indexed SHA-256."""
    try:
        candidates = discover_fdroid(query=package_id, limit=250000)
        match = next(
            (
                item for item in candidates
                if item.package_id == package_id and item.version_code == version_code
            ),
            None,
        )
        if match is None:
            raise ValueError("Exact package/version was not present in the verified catalogue.")
        result = acquire_apk(match, output)
    except Exception as exc:
        raise typer.BadParameter(f"Acquisition refused or failed: {exc}") from exc
    typer.echo(json.dumps(result, indent=2))


@app.command("acquire-latest")
def acquire_latest(
    package_id: str = typer.Argument(..., help="Exact Android package ID to acquire."),
    output: Path = typer.Option(
        Path("./artifacts"), "--output", "-o", help="Artifact directory."
    ),
) -> None:
    """Acquire the newest indexed version from the enabled signed repositories."""
    try:
        candidates = discover_fdroid(query=package_id, limit=5000)
        matches = [item for item in candidates if item.package_id == package_id]
        if not matches:
            raise ValueError("Package ID was not present in the verified F-Droid catalogue.")
        latest = max(matches, key=lambda item: item.version_code)
        result = acquire_apk(latest, output)
    except Exception as exc:
        raise typer.BadParameter(f"Latest-version acquisition failed: {exc}") from exc
    typer.echo(json.dumps(result, indent=2))



@app.command()
def sources() -> None:
    """List registered discovery sources, trust tiers and supported automation."""
    typer.echo(json.dumps(list_sources(), indent=2))


@app.command("discover-github")
def discover_github(
    owner: str = typer.Argument(..., help="GitHub developer or organization."),
    repository: str = typer.Argument(..., help="GitHub repository name."),
    limit: int = typer.Option(100, min=1, max=100, help="Maximum releases to inspect."),
) -> None:
    """Discover APK/APKM/XAPK/APKS assets attached to public GitHub releases."""
    try:
        results = discover_github_repository(owner, repository, limit)
    except Exception as exc:
        raise typer.BadParameter(f"GitHub release discovery failed: {exc}") from exc
    typer.echo(json.dumps([item.as_dict() for item in results], indent=2))


@app.command("search-github")
def search_github(
    query: str = typer.Argument(..., help="Application, engine or developer search terms."),
    limit: int = typer.Option(20, min=1, max=100),
) -> None:
    """Find candidate Android source repositories on GitHub; results need validation."""
    try:
        results = search_repositories(query, limit)
    except Exception as exc:
        raise typer.BadParameter(f"GitHub repository search failed: {exc}") from exc
    typer.echo(json.dumps(results, indent=2))


@app.command("discover-archive")
def discover_archive(
    query: str = typer.Argument(
        ..., help="Application name to search in APKMirror's public catalogue."
    ),
    limit: int = typer.Option(30, min=1, max=100),
) -> None:
    """Discover public APKMirror release pages without bypassing download protections."""
    try:
        results = discover_apkmirror(query, limit)
    except Exception as exc:
        raise typer.BadParameter(f"APKMirror page discovery failed: {exc}") from exc
    typer.echo(json.dumps([item.as_dict() for item in results], indent=2))


@app.command()
def hunt(
    query: str = typer.Argument(..., help="Application name, package ID or developer keyword."),
    limit: int = typer.Option(20, min=1, max=100, help="Maximum results per source family."),
) -> None:
    """Run a bounded multi-source discovery sweep and preserve per-source failures."""
    report: dict[str, object] = {
        "query": query,
        "source_results": {},
        "source_errors": {},
        "acquisition_performed": False,
    }

    try:
        signed_errors: dict[str, str] = {}
        report["source_results"]["signed_repositories"] = [
            item.as_dict()
            for item in discover_fdroid(
                query=query, limit=limit * 10, source_errors=signed_errors
            )
        ]
        report["source_errors"].update(signed_errors)
    except Exception as exc:
        report["source_errors"]["signed_repositories"] = str(exc)

    try:
        repositories = search_repositories(query, min(limit, 30))
        github_results = []
        for repository in repositories[: min(limit, 10)]:
            owner, name = repository["repository"].split("/", 1)
            try:
                assets = discover_github_repository(owner, name, 20)
                github_results.extend(item.as_dict() for item in assets)
            except Exception as exc:
                report["source_errors"][f"github:{repository['repository']}"] = str(exc)
        report["source_results"]["github_repositories"] = repositories
        report["source_results"]["github_release_assets"] = github_results
    except Exception as exc:
        report["source_errors"]["github_search"] = str(exc)

    try:
        report["source_results"]["apkmirror_listings"] = [
            item.as_dict() for item in discover_apkmirror(query, min(limit, 30))
        ]
    except Exception as exc:
        report["source_errors"]["apkmirror"] = str(exc)

    report["sources_with_results"] = [
        name for name, values in report["source_results"].items() if values
    ]
    typer.echo(json.dumps(report, indent=2))


@app.command()
def inspect(
    apk: Path = typer.Argument(
        ..., exists=True, readable=True, help="Authorized APK file."
    ),  # noqa: B008
    output: Path = typer.Option(
        Path("./case"), "--output", "-o", help="Directory for the JSON report."
    ),  # noqa: B008
    source: str = typer.Option("user-supplied", help="Provenance source label."),  # noqa: B008
    source_url: str | None = typer.Option(
        None, help="Public source URL, if applicable."
    ),  # noqa: B008
) -> None:
    """Fingerprint and inspect an APK without executing or extracting it."""
    max_mb = int(os.getenv("RECKON_MAX_APK_MB", "512"))
    try:
        report = inspect_apk(
            apk,
            Provenance(source_name=source, source_url=source_url),
            max_size_bytes=max_mb * 1024 * 1024,
        )
    except (InspectionError, OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    output.mkdir(parents=True, exist_ok=True)
    target = output / f"{report.artifact.sha256}.inspection.json"
    target.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    typer.echo(json.dumps({
        "artifact_id": report.artifact.artifact_id,
        "sha256": report.artifact.sha256,
        "entries": report.entries_count,
        "dex_files": report.dex_files,
        "native_libraries": report.native_libraries,
        "report": str(target),
    }, indent=2))



@app.command("discover-remote")
def discover_remote(
    package_id: str = typer.Argument(..., help="Exact Android package ID."),
    apkcombo_slug: str | None = typer.Option(None, "--apkcombo-slug"),
    archive_query: str | None = typer.Option(None, "--archive-query"),
) -> None:
    """Query APKCombo by exact package ID and cross-check APKMirror listings."""
    report: dict[str, object] = {"package_id": package_id, "results": {}, "errors": {}}
    try:
        report["results"]["apkcombo"] = [
            item.as_dict() for item in discover_apkcombo(package_id, apkcombo_slug)
        ]
    except Exception as exc:
        report["errors"]["apkcombo"] = str(exc)
    try:
        report["results"]["apkmirror"] = [
            item.as_dict() for item in discover_apkmirror(archive_query or package_id, 30)
        ]
    except Exception as exc:
        report["errors"]["apkmirror"] = str(exc)
    typer.echo(json.dumps(report, indent=2))


@app.command("acquire-packrat")
def acquire_packrat_command(
    package_id: str = typer.Argument(..., help="Exact free Google Play package ID."),
    output: Path = typer.Option(
        Path("./artifacts/packrat"), "--output", "-o", help="Packrat archive directory."
    ),
    packrat: str = typer.Option("packrat", "--packrat", help="Packrat executable."),
) -> None:
    """Acquire via the optional Packrat Google Play CLI adapter."""
    try:
        report = acquire_packrat(package_id, output, packrat=packrat)
    except Exception as exc:
        raise typer.BadParameter(f"Packrat acquisition failed: {exc}") from exc
    typer.echo(json.dumps(report, indent=2))


@app.command("inspect-bundle")
def inspect_bundle_command(
    bundle: Path = typer.Argument(..., exists=True, readable=True),
    output: Path = typer.Option(Path("./case"), "--output", "-o"),
) -> None:
    """Inventory an APK/XAPK/APKM/APKS/OBB container without extracting it."""
    try:
        report = inspect_bundle(str(bundle))
    except (BundleInspectionError, OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"{bundle.name}.bundle-inspection.json"
    target.write_text(json.dumps(report, indent=2), encoding="utf-8")
    typer.echo(json.dumps({"report": str(target), "inventory": report}, indent=2))


@app.command("acquire-device")
def acquire_device_command(
    package_id: str = typer.Argument(..., help="Installed Android package ID."),
    output: Path = typer.Option(Path("./artifacts/device"), "--output", "-o"),
    serial: str | None = typer.Option(None, "--serial"),
    adb: str = typer.Option("adb", "--adb"),
) -> None:
    """Acquire installed APK splits and accessible shared OBB files via ADB."""
    try:
        report = acquire_installed_package(package_id, output, serial=serial, adb=adb)
    except (DeviceAcquisitionError, OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps(report, indent=2))


@app.command("inspect-game-data")
def inspect_game_data_command(
    archive: Path = typer.Argument(
        ..., exists=True, readable=True, help="Embedded game-data ZIP archive."
    ),
    output: Path = typer.Option(
        Path("./case"), "--output", "-o", help="Directory for the game-data report."
    ),
) -> None:
    """Inventory game assets, tracks, vehicle models and device graphics profiles."""
    try:
        report = inspect_game_data(archive)
    except (GameDataInspectionError, OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"{archive.name}.game-data.json"
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    typer.echo(json.dumps({"report": str(target), "inventory": report}, indent=2))


@app.command("inspect-pig-archive")
def inspect_pig_archive_command(
    archive: Path = typer.Argument(
        ..., exists=True, readable=True, help="Embedded game-data ZIP archive."
    ),
    output: Path = typer.Option(
        Path("./case"), "--output", "-o", help="Directory for the PIG inspection report."
    ),
) -> None:
    """Inventory PIG model hierarchy, LODs, meshes, materials and texture references."""
    try:
        report = inspect_pig_archive(archive)
    except (PigFormatError, OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"{archive.name}.pig-inspection.json"
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    typer.echo(json.dumps({"report": str(target), "inspection": report}, indent=2))
    if report["parse_failure_count"] or not report["pig_file_count"]:
        raise typer.Exit(code=1)


@app.command("decode-pig-geometry")
def decode_pig_geometry_command(
    archive: Path = typer.Argument(
        ..., exists=True, readable=True, help="Embedded game-data ZIP archive."
    ),
    output: Path = typer.Option(
        Path("./case"), "--output", "-o", help="Directory for decoded geometry evidence."
    ),
) -> None:
    """Decode PIG vertex streams and validate every mesh index buffer."""
    try:
        report = inspect_pig_geometry_archive(archive)
    except (PigFormatError, OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"{archive.name}.pig-geometry.json"
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    typer.echo(json.dumps({
        "report": str(target),
        "geometry_decode": report["geometry_decode"],
        "models": report["pig_file_count"],
        "parse_failures": report["parse_failure_count"],
    }, indent=2))
    if report["geometry_decode"]["status"] != "complete":
        raise typer.Exit(code=1)


@app.command("export-pig-archive")
def export_pig_archive_command(
    archive: Path = typer.Argument(
        ..., exists=True, readable=True, help="Embedded game-data ZIP archive."
    ),
    output: Path = typer.Option(
        Path("./case/pig-export"), "--output", "-o", help="Directory for glTF models."
    ),
) -> None:
    """Export PIG models and their LODs to glTF 2.0 with binary geometry."""
    try:
        report = export_pig_archive(archive, output)
    except (PigFormatError, OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps({
        "manifest": str(output / "export-manifest.json"),
        "exported_models": report["exported_model_count"],
        "failed_models": report["failed_model_count"],
        "exported_meshes": report["exported_mesh_count"],
        "binary_bytes": report["exported_binary_bytes"],
    }, indent=2))
    if report["failed_model_count"] or not report["exported_model_count"]:
        raise typer.Exit(code=1)


@app.command("export-textures")
def export_textures_command(
    archive: Path = typer.Argument(
        ..., exists=True, readable=True, help="Embedded game-data ZIP archive."
    ),
    output: Path = typer.Option(
        Path("./case/texture-export"), "--output", "-o", help="Directory for decoded textures."
    ),
) -> None:
    """Decode ETC1/PVR textures and preserve their alpha companions."""
    try:
        report = export_texture_archive(archive, output)
    except (TextureFormatError, OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps({
        "manifest": str(output / "texture-inventory.json"),
        "texture_members": report["texture_member_count"],
        "decoded_or_copied": report["decoded_or_copied_count"],
        "unsupported": report["unsupported_count"],
        "formats": report["format_counts"],
    }, indent=2))
    if not report["decoded_or_copied_count"]:
        raise typer.Exit(code=1)


@app.command("inspect-clara")
def inspect_clara_command(
    archive: Path = typer.Argument(
        ..., exists=True, readable=True, help="Embedded game-data ZIP archive."
    ),
    output: Path = typer.Option(
        Path("./case"), "--output", "-o", help="Directory for the Clara inspection report."
    ),
) -> None:
    """Parse Clara v12 scene/library files and verify byte-identical round trips."""
    try:
        report = inspect_clara_archive(archive)
    except (ClaraInspectionError, OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"{archive.name}.clara-inspection.json"
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    typer.echo(json.dumps({"report": str(target), "inspection": report}, indent=2))
    if report["parse_failures"] or not report["all_byte_identical_roundtrips"]:
        raise typer.Exit(code=1)


@app.command("analyze-apk")
def analyze_apk_command(
    apk: Path = typer.Argument(
        ..., exists=True, readable=True, help="APK to inventory without executing it."
    ),
    output: Path = typer.Option(
        Path("./case"), "--output", "-o", help="Directory for the static inventory JSON."
    ),
) -> None:
    """Inventory DEX, native libraries, engine asset hints and archive composition."""
    try:
        report = write_report(apk, output)
    except (StaticAnalysisError, OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps(report, indent=2))


@app.command("acquire-asphalt-nitro")
def acquire_asphalt_nitro_command(
    output: Path = typer.Option(
        Path("./artifacts/asphalt-nitro-1.8.0a"), "--output", "-o",
        help="Artifact directory for the pinned Asphalt Nitro release."
    ),
) -> None:
    """Acquire Asphalt Nitro 1.8.0a (version code 18001) from its public AM5 archive."""
    try:
        report = acquire_asphalt_nitro_am5(output)
    except Exception as exc:
        raise typer.BadParameter(f"Asphalt Nitro acquisition failed: {exc}") from exc
    typer.echo(json.dumps(report, indent=2))


if __name__ == "__main__":
    app()
