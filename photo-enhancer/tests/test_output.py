"""De punta a punta sin IA, con ExifTool real."""
import json
import subprocess
from datetime import datetime

import pytest
from PIL import Image

from photo_enhancer.cli import main
from photo_enhancer.metadata import find_exiftool

RECORD = {"fbid": "1000000000000001", "archivo": "20170218_1000000000000001.jpg", "fecha": "2017-02-18T20:56:00",
          "url": "https://www.facebook.com/photo/?fbid=1000000000000001", "quien_publica": "José Ñúñez",
          "descripcion": "Año nuevo\n<3 & más", "descargado_en": "2026-12-23T17:28:07-06:00"}


@pytest.fixture
def folder(tmp_path, scene):
    root = tmp_path / "fotos ñ"
    root.mkdir()
    Image.fromarray(scene).save(root / RECORD["archivo"], quality=95)
    (root / "metadata.json").write_text(json.dumps([RECORD]), encoding="utf-8")
    return root


def read_tags(path):
    out = subprocess.run([*find_exiftool(), "-j", "-G1", "-charset", "exif=utf8", "-charset", "filename=utf8", "-@", "-"],
                         input=str(path), capture_output=True, encoding="utf-8").stdout
    return json.loads(out)[0]


def test_facebook_metadata_and_second_run(folder):
    source = folder / RECORD["archivo"]
    before = source.read_bytes()
    argv = ["optimize", str(folder), "--mode", "facebook", "--set-file-dates"]
    assert main(argv) == 0
    output = folder / "enhanced" / "optimize" / RECORD["archivo"]
    tags = read_tags(output)
    assert tags["ExifIFD:DateTimeOriginal"] == "2017:02:18 20:56:00"
    assert tags["ExifIFD:OffsetTimeOriginal"] == "-06:00"
    assert tags["IFD0:ImageDescription"] == tags["XMP-dc:Description"] == RECORD["descripcion"]
    assert tags["XMP-dc:Source"] == RECORD["url"]
    assert str(tags["XMP-dc:Identifier"]) == RECORD["fbid"]
    assert "Publicado por José Ñúñez" in tags["ExifIFD:UserComment"]
    assert output.stat().st_mtime == datetime.fromisoformat("2017-02-18T20:56:00-06:00").timestamp()

    stamp = output.stat().st_mtime_ns, output.read_bytes()
    assert main(argv) == 0
    assert (output.stat().st_mtime_ns, output.read_bytes()) == stamp
    assert source.read_bytes() == before
    assert not list(output.parent.glob(".*"))


def test_no_people_drops_names_already_in_the_original(folder):
    source = folder / RECORD["archivo"]
    subprocess.run([*find_exiftool(), "-overwrite_original", "-XMP-iptcExt:PersonInImage=Ana Secreta",
                    "-ImageDescription=Ana Secreta", "-GPSLatitude=19.4", "-GPSLatitudeRef=N", "-Make=Canon",
                    "-IPTC:Caption-Abstract=Ana Secreta", "-Comment=Ana Secreta", "-@", "-"],
                   input=str(source), encoding="utf-8", check=True, capture_output=True)
    for quality in ("100", "75"):  # con 100 se reutilizan los bytes originales
        assert main(["share", str(folder), "--steps", "none", "--mode", "facebook", "--quality", quality,
                     "--overwrite"]) == 0
        output = folder / "enhanced" / "share" / RECORD["archivo"]
        data, tags = output.read_bytes(), read_tags(output)
        for secret in (b"Ana Secreta", b"facebook.com", "José".encode(), RECORD["fbid"].encode()):
            assert secret not in data
        assert not any("GPS" in k for k in tags)
        assert tags["IFD0:Make"] == "Canon" and tags["ExifIFD:DateTimeOriginal"] == "2017:02:18 20:56:00"


def test_orientation_icc_and_exif_survive(tmp_path, scene):
    from PIL import ImageCms
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    exif = Image.Exif()
    exif[0x0112], exif[0x010F] = 6, "Canon"
    Image.fromarray(scene).save(tmp_path / "r.jpg", exif=exif, icc_profile=icc)
    assert main(["optimize", str(tmp_path / "r.jpg"), "--author", "Zoë", "--compare"]) == 0
    output = tmp_path / "enhanced" / "optimize" / "r.jpg"
    tags = read_tags(output)
    assert tags["IFD0:Orientation"] == "Horizontal (normal)" and tags["IFD0:Make"] == "Canon"
    assert tags["IFD0:Artist"] == "Zoë"
    with Image.open(output) as image:
        assert image.size == (120, 160) and image.info["icc_profile"] == icc
    assert (output.parent / "compare" / "r.jpg").exists()


def test_max_size_includes_metadata(folder):
    source = folder / RECORD["archivo"]
    with Image.open(source) as image:
        image.resize((800, 600)).save(source, quality=95)
    limit = source.stat().st_size // 1024 + 1  # el original cabe, pero no con sus metadatos
    for kb in (limit, limit - 4):
        assert main(["optimize", str(folder), "--mode", "facebook", "--quality", "100", "--max-size-kb", str(kb),
                     "--overwrite"]) == 0
        assert (folder / "enhanced" / "optimize" / RECORD["archivo"]).stat().st_size <= kb * 1024


def test_broken_photo_does_not_stop_the_batch(folder):
    (folder / "0_rota.jpg").write_bytes(b"\xff\xd8 no es una foto")
    assert main(["optimize", str(folder)]) == 2
    out = folder / "enhanced" / "optimize"
    assert (out / RECORD["archivo"]).exists() and not (out / "0_rota.jpg").exists()
    photos = json.loads((out / "report.json").read_text(encoding="utf-8"))["photos"]
    assert photos["0_rota.jpg"]["status"] == "error" and photos[RECORD["archivo"]]["status"] == "ok"
