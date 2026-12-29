"""Seleccion de archivos, cruce del JSON, ajustes y analisis: sin GPU ni ExifTool."""
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from photo_enhancer import cli, export, files, metadata
from photo_enhancer.analyze import analyze, jpeg_quality, needs
from photo_enhancer.errors import ConfigError, PhotoError
from photo_enhancer.modes.facebook import FacebookMode
from photo_enhancer.settings import CASES, DEFAULTS, STEPS, Settings


def touch(*paths):
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")


# --- archivos ---

def test_folder_skips_outputs_and_avoids_name_clash(tmp_path):
    touch(tmp_path / "a.jpg", tmp_path / "a.png", tmp_path / "b.PNG", tmp_path / "nota.txt",
          tmp_path / "sub" / "c.jpg", tmp_path / "enhanced" / "a.jpg")
    out = tmp_path / "enhanced"
    assert [j.output.name for j in files.find_jobs(tmp_path, out)] == ["a.jpg", "a_png.jpg", "b.jpg"]
    recursive = files.find_jobs(tmp_path, out, recursive=True)
    assert [j.output.relative_to(out).as_posix() for j in recursive][-1] == "sub/c.jpg"
    assert len(recursive) == 4


def test_single_file_gets_same_output_as_folder(tmp_path):
    touch(tmp_path / "a.jpg", tmp_path / "a.png")
    jobs = files.find_jobs(tmp_path / "a.png", files.default_output(tmp_path / "a.png"))
    assert [j.output for j in jobs] == [(tmp_path / "enhanced" / "a_png.jpg").resolve()]


def test_never_writes_over_originals(tmp_path):
    touch(tmp_path / "a.jpg", tmp_path / "sub" / "a.jpg")
    with pytest.raises(ConfigError):
        files.find_jobs(tmp_path, tmp_path)
    with pytest.raises(ConfigError):
        files.find_jobs(tmp_path / "a.jpg", tmp_path)


def test_load_applies_rotation_and_flattens_alpha(tmp_path, scene):
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.fromarray(scene).save(tmp_path / "r.jpg", exif=exif)
    photo = files.load(tmp_path / "r.jpg")
    assert photo.rgb.shape[:2] == (160, 120) and photo.rotated and not photo.reusable
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(tmp_path / "t.png")
    assert files.load(tmp_path / "t.png").rgb.min() == 255


def test_max_side_reduces_only_larger_photos(tmp_path, scene):
    Image.fromarray(scene).save(tmp_path / "a.jpg")
    small, same = files.load(tmp_path / "a.jpg", 80), files.load(tmp_path / "a.jpg", 500)
    assert small.rgb.shape == (60, 80, 3) and not small.reusable
    assert same.rgb.shape == scene.shape and same.reusable


# --- JSON de Facebook ---

RECORD = {"fbid": "1000000000000001", "archivo": "20170218_1000000000000001.jpg", "fecha": "2017-02-18T20:56:00",
          "url": "https://www.facebook.com/photo/?fbid=1000000000000001", "quien_publica": "José Ñúñez",
          "descripcion": "Año nuevo\n<3 & más", "descargado_en": "2026-12-23T17:28:07-06:00"}


@pytest.mark.parametrize("wrap", [lambda r: [r], lambda r: {"fotos": [r]}, lambda r: {"x": r}])
def test_match_by_file_then_fbid_as_text(tmp_path, wrap):
    path = tmp_path / "m.json"
    text = json.dumps(wrap(RECORD)).replace('"fbid": "1000000000000001"', '"fbid": 1000000000000001')
    path.write_text(text, encoding="utf-8")
    mode = FacebookMode(path)
    assert mode.find(Path("20170218_1000000000000001.JPG"))["fbid"] == "1000000000000001"
    assert mode.find(Path("otra_1000000000000001.png")) is not None
    assert mode.find(Path("otra_999999.png")) is None
    assert mode.unused([Path("otra.jpg")]) == [RECORD["archivo"]]


def test_bad_json_is_a_config_error(tmp_path):
    path = tmp_path / "m.json"
    for text in ("{", "[1]", '"x"'):
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ConfigError):
            FacebookMode(path)


def test_dates():
    assert metadata.parse_date("2017-02-18T20:56:00", "-06:00") == ("2017:02:18 20:56:00", "-06:00")
    assert metadata.parse_date("2017-02-18T20:56:00+02:00", "-06:00") == ("2017:02:18 20:56:00", "+02:00")
    assert metadata.parse_date("2017-02-18", "-06:00") == ("2017:02:18 00:00:00", None)
    with pytest.raises(PhotoError):
        metadata.parse_date("ayer", "-06:00")


def test_empty_fields_are_omitted():
    args = metadata.record_args({**RECORD, "descripcion": None, "url": " "}, "-06:00", False, "x")
    assert not any("Description" in a or "Source" in a for a in args)


# --- opciones ---

def parse(*argv):
    return cli.build_parser().parse_args(list(argv))


def test_user_options_beat_case_and_case_beats_defaults():
    assert cli.make_settings(parse("faces-soft", "x"), "faces-soft").fidelity == 0.9
    assert cli.make_settings(parse("faces-soft", "x", "--fidelity", "0.7"), "faces-soft").fidelity == 0.7
    assert cli.make_settings(parse("run", "x")) == Settings()


def test_path_option_and_tz_with_space(tmp_path, scene):
    Image.fromarray(scene).save(tmp_path / "a.jpg")
    assert cli.main(["optimize", "--path", str(tmp_path), "--tz", "-05:00", "--dry-run"]) == 0
    assert cli.main(["optimize", str(tmp_path), "--path", str(tmp_path), "--dry-run"]) == 1
    assert cli.main(["optimize", "--dry-run"]) == 1


def test_every_case_is_valid():
    for name, case in CASES.items():
        assert set(case.options) <= set(DEFAULTS)
        cli.make_settings(parse(name, "x"), name)


def test_steps():
    assert Settings().step_list() == tuple(s for s in STEPS if s not in ("night", "finish"))
    assert "night" in Settings(steps="night").step_list()
    assert Settings(steps="none").step_list() == ()
    assert Settings(steps="face, jpeg").step_list() == ("jpeg", "face")
    assert "face" not in Settings(face_model="none").step_list()
    with pytest.raises(ConfigError):
        Settings(steps="otro").step_list()
    with pytest.raises(ConfigError):
        cli.make_settings(parse("run", "x", "--force"))


def test_cli_without_ai_does_not_import_torch(tmp_path, scene):
    Image.fromarray(scene).save(tmp_path / "a.jpg")
    code = ("import sys; from photo_enhancer.cli import main; "
            f"rc = main(['optimize', {str(tmp_path)!r}, '--dry-run']); print(rc, 'torch' in sys.modules)")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, encoding="utf-8",
                            cwd=Path(__file__).parent.parent)
    assert result.stdout.strip().endswith("0 False"), result.stderr
    assert not (tmp_path / "enhanced").exists()


# --- analisis y JPG ---

def test_analysis_detects_each_problem(scene):
    clean = np.full((400, 600, 3), 128, np.uint8)
    cv2.circle(clean, (300, 200), 120, (220, 180, 150), -1)
    base = analyze(clean)
    assert not any(needs(s, base, 500) for s in ("jpeg", "denoise", "light", "upscale"))
    noisy = np.clip(clean + np.random.default_rng(0).normal(0, 8, clean.shape), 0, 255).astype(np.uint8)
    assert needs("denoise", analyze(noisy), 500)
    assert needs("light", analyze(clean // 5), 500)
    assert needs("upscale", base, 1500)
    ramp = np.clip(np.add.outer(np.arange(400) * .2, np.arange(600) * .25) + 20, 0, 255).astype(np.uint8)
    blocky = np.array(Image.open(__import__("io").BytesIO(export.encode(np.dstack([ramp] * 3), 5))))
    assert needs("jpeg", analyze(blocky), 500)


def test_jpeg_quality_estimate(tmp_path, scene):
    for quality in (50, 75, 90):
        Image.fromarray(scene).save(tmp_path / "q.jpg", quality=quality)
        with Image.open(tmp_path / "q.jpg") as image:
            assert abs(jpeg_quality(image.quantization) - quality) <= 2


def test_max_size_lowers_quality_with_floor(scene):
    full, _ = export.encode_within(scene, 95, None)
    limit = len(full) - 2048
    data, quality = export.encode_within(scene, 95, limit)
    assert len(data) <= limit and 75 <= quality < 95
    assert export.encode_within(scene, 95, 1)[1] == 75
