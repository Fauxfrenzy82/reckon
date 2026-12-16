"""Command-line interface for local, authorized APK inspection."""

from __future__ import annotations

import json
import os
from pathlib import Path

import typer
from pydantic import SecretStr

from .inspector import InspectionError, inspect_apk
from .models import Provenance

app = typer.Typer(no_args_is_help=True, help="Reckon Android research lab.")


@app.command()
def inspect(
    apk: Path = typer.Argument(..., exists=True, readable=True, help="Authorized local APK file."),
    output: Path = typer.Option(Path("./case"), "--output", "-o", help="Directory for the JSON report."),
    source: str = typer.Option("user-supplied", help="Provenance source label."),
    source_url: str | None = typer.Option(None, help="Public source URL, if applicable."),
) -> None:
    """Fingerprint and inspect an APK without executing or extracting it."""
    del SecretStr  # Keep credential-related imports out of the runtime path.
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


if __name__ == "__main__":
    app()
