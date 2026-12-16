"""Typed records shared by discovery and analysis components."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ArtifactKind(StrEnum):
    APK = "apk"
    AAB = "aab"
    XAPK = "xapk"
    APKM = "apkm"
    UNKNOWN = "unknown"


class AnalysisStatus(StrEnum):
    DISCOVERED = "discovered"
    ACQUIRED = "acquired"
    FINGERPRINTED = "fingerprinted"
    INSPECTED = "inspected"
    ANALYZING = "analyzing"
    COMPLETE = "complete"
    FAILED = "failed"
    QUARANTINED = "quarantined"


class Provenance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_name: str = Field(min_length=1, max_length=120)
    source_url: str | None = None
    retrieved_at: datetime = Field(default_factory=utc_now)
    license_or_terms: str | None = None
    authorization_note: str | None = None


class ArtifactRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    artifact_id: str
    file_name: str
    path: Path
    kind: ArtifactKind
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    provenance: Provenance
    status: AnalysisStatus = AnalysisStatus.FINGERPRINTED
    created_at: datetime = Field(default_factory=utc_now)


class InspectionReport(BaseModel):
    artifact: ArtifactRecord
    zip_valid: bool
    entries_count: int = Field(ge=0)
    total_uncompressed_bytes: int = Field(ge=0)
    has_android_manifest: bool
    has_dex: bool
    dex_files: list[str]
    native_libraries: list[str]
    resource_file_count: int
    suspicious_entries: list[str]
    notes: list[str]
