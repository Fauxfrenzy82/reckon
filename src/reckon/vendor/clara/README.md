# Vendored Clara v12 codec

Reckon vendors the following MIT-licensed files from [marethyu/Minion-Rush-Modding-Tools](https://github.com/marethyu/Minion-Rush-Modding-Tools):

- scripts/clara_common.py
- scripts/bclara_editor.py
- scripts/blibclara_library_editor.py

Upstream source revisions used:
- clara_common.py: e4d6e96340d080676137b84995063f231e87e0d8
- bclara_editor.py: c804372fdba4d6192edd8da3f40a15899399c97b
- blibclara_library_editor.py: 635f42fbd17275db51e69a49c14bf3f891300265
- LICENSE: 4138e6a9930ae2e380f0bb2fc283b5ae7aa7ce88

The upstream parser documents Clara marker 0x1AAA, version 12. Asphalt Nitro sample files exhibit the same header, but compatibility is not considered established until every target file passes parser validation and byte-identical round-trip checks. The vendor source is kept separate from Reckon's wrapper and test code; modifications are limited to package-relative imports.
