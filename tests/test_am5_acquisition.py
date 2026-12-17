from reckon.am5_acquisition import (
    PACKAGE_ID,
    VERSION_CODE,
    VERSION_NAME,
    _is_sharepoint,
)


def test_pinned_asphalt_nitro_baseline():
    assert PACKAGE_ID == "com.gameloft.android.ANMP.GloftAGHM"
    assert VERSION_NAME == "1.8.0a"
    assert VERSION_CODE == 18001


def test_sharepoint_download_host_validation():
    assert _is_sharepoint(
        "https://microsingle-my.sharepoint.com/_layouts/15/download.aspx?share=x"
    )
    assert not _is_sharepoint("http://microsingle-my.sharepoint.com/file.apk")
    assert not _is_sharepoint("https://sharepoint.com.evil.example/file.apk")
    assert not _is_sharepoint("https://example.com/file.apk")
