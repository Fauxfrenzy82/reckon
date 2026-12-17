import json
import zipfile

from reckon.game_data_inspector import inspect_game_data


def test_summarizes_game_data_assets_and_profiles_without_extraction(tmp_path):
    path = tmp_path / "data01.zip"
    profiles = {
        "CPU_PROFILE": {
            "CPU_0": {"useQualityPhysics": 0, "useTrafficCars": 0, "processors": []}
        },
        "GPU_PROFILE": {
            "GPU_0": {
                "GFXOption": "GFX_0",
                "fpsLimitMenu": 30,
                "fpsLimitNonMenu": 17,
                "renderers": [{"n": "Adreno 200"}],
                "useDof": 0,
            }
        },
        "MEM_PROFILE": {"MEM_0": {}},
    }
    options = {"header": {"file_version": 2}, "profiles": {"CPU": {"defaults": []}}}
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("levels/nevada.bclara", b"\xaa\x1a\x0c\x00level")
        archive.writestr("levels/italy.bclara", b"level")
        archive.writestr("models/car_test.pig", b"model")
        archive.writestr("models/car_orphan.pig", b"model")
        archive.writestr("models/road.pig", b"model")
        archive.writestr("textures/road.sbsbin", b"\xb1SSBtexture")
        archive.writestr("audio/track.mpc", b"MPCKSHaudio")
        shape_xml = (
            b'<def><shape name="box" type="box" length="4.0" '
            b'width="2.0" /></def>'
        )
        archive.writestr("collisions/car.shapedef", shape_xml)
        archive.writestr("collisions/test_final.shapedef", shape_xml)
        archive.writestr("gameprofiles/gameprofiles.json", json.dumps(profiles))
        archive.writestr("misc/GameOptions.json", json.dumps(options))

    report = inspect_game_data(path)
    assert report["levels"] == ["levels/italy.bclara", "levels/nevada.bclara"]
    assert report["model_asset_count"] == 3
    assert report["vehicle_model_count"] == 2
    assert report["vehicle_models_without_collision_candidate"] == ["models/car_orphan.pig"]
    assert report["configuration"]["gameprofiles"]["cpu_profiles"][0]["quality_physics"] == 0
    assert report["configuration"]["gameprofiles"]["gpu_profiles"][0]["fps_gameplay"] == 17
    assert report["configuration"]["game_options"]["profile_names"] == ["CPU"]
    assert report["extraction_performed"] is False
    bclara_prefix = report["format_fingerprints"][".bclara"]["samples"][0]["prefix_hex"]
    assert bclara_prefix.startswith("aa 1a 0c 00")
    sbsbin_prefix = report["format_fingerprints"][".sbsbin"]["samples"][0]["prefix_hex"]
    assert sbsbin_prefix.startswith("b1 53 53 42")
    classifications = report["asset_format_classifications"]
    assert classifications[".sbsbin"]["classification"] == "substance_sbsbin_linked_binary"
    assert classifications[".mpc"]["classification"] == "musepack_sv8_audio"
    assert classifications[".bclara"]["classification"] == "gameloft_clara_binary_scene"
    assert classifications[".bclara"]["signature_matches"] is True
    assert classifications[".sbsbin"]["signature_matches"] is True
    assert classifications[".mpc"]["signature_matches"] is True
    assert ".sbsbin" not in report["engine_assessment"]["observed_custom_formats"]
    shapes = report["shape_definitions"]
    assert shapes["valid_xml_files"] == 2
    assert shapes["shape_type_counts"] == {"box": 2}
    candidate = report["vehicle_collision_candidates"][0]
    assert candidate["collision_candidate"] == "collisions/test_final.shapedef"
    assert candidate["similarity"] == 1.0
    assert candidate["verified_mapping"] is False
