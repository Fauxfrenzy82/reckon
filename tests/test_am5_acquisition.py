from reckon.am5_acquisition import (
    EXPECTED_MD5,
    EXPECTED_SIZE,
    PACKAGE_ID,
    VERSION_CODE,
    VERSION_NAME,
    _host_allowed,
)


def test_pinned_asphalt_nitro_baseline():
    assert PACKAGE_ID == "com.gameloft.android.ANMP.GloftAGHM"
    assert VERSION_NAME == "1.8.0a"
    assert VERSION_CODE == 18001
    assert EXPECTED_SIZE == 83_734_337
    assert EXPECTED_MD5 == "afdf384f7f4d7b36dc85ea689c20bc29"


def test_source_download_host_validation():
    assert _host_allowed(
        "https://microsingle-my.sharepoint.com/_layouts/15/download.aspx?share=x",
        "AM5",
    )
    assert _host_allowed(
        "https://srv003.apkgold-vn.com/storage/file.apk",
        "APK.GOLD",
    )
    assert not _host_allowed("http://microsingle-my.sharepoint.com/file.apk", "AM5")
    assert not _host_allowed(
        "https://sharepoint.com.evil.example/file.apk", "AM5"
    )
    assert not _host_allowed("https://example.com/file.apk", "APK.GOLD")
