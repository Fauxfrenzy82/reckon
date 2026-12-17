from reckon.discovery.apkmirror import discover as discover_apkmirror
from reckon.discovery.github import discover_repository
from reckon.discovery.registry import list_sources


def test_registry_has_multiple_independent_source_types():
    sources = {item["source_id"]: item for item in list_sources()}
    expected = {"fdroid-official", "fdroid-archive", "izzyondroid"}
    expected |= {"github-releases", "apkmirror", "apkcombo", "packrat"}
    assert expected <= set(sources)
    assert sources["apkmirror"]["automatic_acquisition"] is False\n    assert sources["apkcombo"]["automatic_acquisition"] is False\n    assert sources["packrat"]["automatic_acquisition"] is True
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


def test_signed_catalogue_source_outage_does_not_discard_healthy_sources(
    monkeypatch, tmp_path
):
    from reckon.discovery import fdroid

    def download_index(_session, repo_url):
        if "apt.izzysoft.de" in repo_url:
            raise ConnectionError("repository unavailable")
        return tmp_path / "signed-index.jar"

    index_data = {
        "apps": [{"packageName": "org.example.app", "name": "Example"}],
        "packages": {
            "org.example.app": [{
                "apkName": "org.example.app.apk",
                "hash": "a" * 64,
                "versionName": "1.0",
                "versionCode": 1,
            }]
        },
    }
    monkeypatch.setattr(fdroid, "_download_index", download_index)
    monkeypatch.setattr(fdroid, "_read_verified_index", lambda *_: index_data)
    errors = {}
    results = fdroid.discover(query="example", source_errors=errors)
    assert results
    assert "izzyondroid" in errors
    assert any(item.source_id == "fdroid-official" for item in results)


def test_all_signed_catalogue_sources_unavailable_is_explicit(monkeypatch):
    from reckon.discovery import fdroid

    def fail(*_args, **_kwargs):
        raise ConnectionError("offline")

    monkeypatch.setattr(fdroid, "_download_index", fail)
    import pytest
    with pytest.raises(RuntimeError, match="All signed catalogue sources failed"):
        fdroid.discover(query="example")



def test_apkcombo_rejects_wrong_package_page(monkeypatch):
    import pytest
    from reckon.discovery.remote_sources import discover_apkcombo

    class Response:
        status_code = 200
        text = '{"packageName":"com.gameloft.android.GloftANPH"}'

        def raise_for_status(self):
            pass

    monkeypatch.setattr(
        "reckon.discovery.remote_sources.requests.get", lambda *a, **k: Response()
    )
    with pytest.raises(ValueError, match="does not match"):
        discover_apkcombo("com.gameloft.android.ANMP.GloftAGHM")


def test_apkcombo_reads_exact_package_page(monkeypatch):
    from reckon.discovery.remote_sources import discover_apkcombo

    class Response:
        status_code = 200
        text = (
            '<title>Asphalt Nitro</title>'
            '{"packageName":"com.gameloft.android.ANMP.GloftAGHM",'
            '"versionName":"1.8.0a","sha256":"' + "a" * 64 + '"}'
        )

        def raise_for_status(self):
            pass

    monkeypatch.setattr(
        "reckon.discovery.remote_sources.requests.get", lambda *a, **k: Response()
    )
    result = discover_apkcombo("com.gameloft.android.ANMP.GloftAGHM")
    assert result[0].package_id == "com.gameloft.android.ANMP.GloftAGHM"
    assert result[0].version == "1.8.0a"
    assert result[0].reported_sha256 == "a" * 64
