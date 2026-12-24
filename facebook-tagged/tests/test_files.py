"""Conversion a JPG y argumentos de ExifTool."""
import io
from pathlib import Path

import pytest
from PIL import Image

from fb_tagged_app.exif import build_args, exif_datetime
from fb_tagged_app.images import to_jpeg


def encode(fmt, mode="RGB", color=(200, 10, 10)):
    buffer = io.BytesIO()
    Image.new(mode, (20, 10), color).save(buffer, fmt)
    return buffer.getvalue()


def test_jpeg_is_untouched():
    data = encode("JPEG")
    assert to_jpeg(data) is data


@pytest.mark.parametrize("data", [encode("PNG"), encode("WEBP"), encode("PNG", "RGBA", (0, 0, 0, 0))])
def test_other_formats_become_jpeg(data):
    with Image.open(io.BytesIO(to_jpeg(data))) as image:
        assert (image.format, image.size) == ("JPEG", (20, 10))


def test_transparency_becomes_white():
    with Image.open(io.BytesIO(to_jpeg(encode("PNG", "RGBA", (0, 0, 0, 0))))) as image:
        assert image.getpixel((5, 5)) == (255, 255, 255)


def test_not_an_image():
    with pytest.raises(ValueError):
        to_jpeg(b"<html>error</html>")


def test_exif_datetime():
    assert exif_datetime("2022-06-12") == "2022:06:12 00:00:00"
    assert exif_datetime("2022-06-12T15:30:00") == "2022:06:12 15:30:00"


def test_build_args():
    record = {"fecha": "2022-06-12", "quien_publica": "Luis", "descripcion": "Playa & sol\nDía 1"}
    args = build_args(Path("a.jpg"), record, "Ana Pérez")
    assert "-EXIF:DateTimeOriginal=2022:06:12 00:00:00" in args
    assert "-XMP-dc:Description=Playa &amp; sol&#xa;Día 1&#xa;Publicada por Luis en Facebook" in args
    assert "-XMP-iptcExt:PersonInImage=Ana Pérez" in args
    assert {"-P", "-overwrite_original", "-XMP-dc:Subject=Facebook"} <= set(args)


def test_build_args_without_date_or_author():
    args = build_args(Path("a.jpg"), {"fecha": None, "quien_publica": None, "descripcion": None}, "Ana")
    assert not any("Date" in arg for arg in args)
    assert "-XMP-dc:Description=Publicada en Facebook" in args
