from reckon.discovery.apkmirror import discover as discover_apkmirror
from reckon.discovery.github import discover_repository
from reckon.discovery.registry import list_sources


def test_registry_has_multiple_independent_source_types():
    sources = {item["source_id"]: item for item in list_sources()}
    expected = {"fdroid-official", "fdroid-archive", "izzyondroid"}
    expected |= {"github-releases", "apkmirror"}
    assert expected <= set(sources)
    assert sources["apkmirror"]["automatic_acquisition"] is False
    assert sources["github-releases"]["metadata_verification"] != "signed-index"


def test_github_release_discovery_extracts_only_android_package_assets(monkeypatch):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return [{
                "tag_name": "v1.2",
                "html_url": "https://github.com/example/app/releases/tag/v1.2",
                "published_at": "2026-01-01T00:00:00Z",
                "prerelease": False,
                "assets": [
                    {
                        "name": "app.apk",
                        "browser_download_url": (
                            "https://github.com/example/app/releases/download/v1.2/app.apk"
                        ),
                        "size": 100,
                        "digest": "sha256:" + "a" * 64,
                    },
                    {
                        "name": "source.zip",
                        "browser_download_url": (
                            "https://github.com/example/app/releases/download/v1.2/source.zip"
                        ),
                        "size": 200,
                        "digest": None,
                    },
                ],
            }]

    monkeypatch.setattr("reckon.discovery.github.requests.get", lambda *a, **k: Response())
    result = discover_repository("example", "app")
    assert len(result) == 1
    assert result[0].asset_name == "app.apk"
    assert result[0].sha256 == "a" * 64


def test_apkmirror_discovery_refuses_non_success_or_protection(monkeypatch):
    class Response:
        status_code = 403
        text = ""

        def raise_for_status(self):
            raise AssertionError("403 should be handled before raise_for_status")

    monkeypatch.setattr("reckon.discovery.apkmirror.requests.get", lambda *a, **k: Response())
    import pytest
    with pytest.raises(RuntimeError, match="declined automated catalogue access"):
        discover_apkmirror("Asphalt Nitro")
