"""Minimal service surface exposing current Reckon capabilities."""

import os

from fastapi import FastAPI

from . import __version__

app = FastAPI(
    title="Reckon Research API",
    version=__version__,
    description="Evidence-first Android application discovery and reconstruction.",
)


@app.get("/healthz", tags=["operations"])
def health() -> dict[str, str]:
    return {"status": "ok", "service": "reckon"}


@app.get("/readyz", tags=["operations"])
def ready() -> dict[str, str | bool]:
    return {"ready": True, "database_configured": bool(os.getenv("RECKON_DATABASE_URL"))}


@app.get("/v1", tags=["system"])
def identity() -> dict[str, object]:
    return {
        "name": "Reckon",
        "version": __version__,
        "capabilities": [
            "artifact-fingerprinting",
            "safe-apk-container-inspection",
            "fdroid-signed-index-discovery",
            "verified-fdroid-apk-acquisition",
        ],
        "discovery_sources": ["fdroid-official"],
        "status": "discovery-acquisition-milestone",
    }
