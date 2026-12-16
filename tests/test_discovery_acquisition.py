from pathlib import Path

import pytest

from reckon.acquisition import acquire
from reckon.discovery.fdroid import PackageCandidate


def candidate(**overrides):
    values = dict(
        package_id="org.example.app", name="Example", version_name="1.0",
        version_code=1, apk_name="example.apk",
        apk_url="https://f-droid.org/repo/example.apk", sha256="0" * 64,
    )
    values.update(overrides)
    return PackageCandidate(**values)


def test_acquisition_refuses_unverified_metadata(tmp_path: Path):
    with pytest.raises(ValueError, match="signed catalogue"):
        acquire(candidate(metadata_signature_verified=False), tmp_path)


def test_acquisition_refuses_untrusted_host(tmp_path: Path):
    with pytest.raises(ValueError, match="trusted F-Droid"):
        acquire(candidate(apk_url="https://example.com/app.apk"), tmp_path)


def test_discovery_model_has_explicit_provenance():
    item = candidate()
    assert item.source_id == "fdroid-official"
    assert item.metadata_signature_verified is True
