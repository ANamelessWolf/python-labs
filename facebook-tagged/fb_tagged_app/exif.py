"""Escritura de metadatos en los JPG con ExifTool."""
from __future__ import annotations

import html
import shutil
import subprocess
from pathlib import Path


class ExifToolError(Exception):
    pass


def find_exiftool() -> str | None:
    return shutil.which("exiftool")


def _value(text: str) -> str:
    # Con -E ExifTool decodifica entidades HTML: permite saltos de linea dentro del archivo de argumentos
    return html.escape(text, quote=False).replace("\r\n", "\n").replace("\r", "\n").replace("\n", "&#xa;")


def exif_datetime(fecha: str) -> str:
    """ISO -> "YYYY:MM:DD HH:MM:SS"; 00:00:00 si no se conoce la hora."""
    day, _, hour = fecha.partition("T")
    return f"{day.replace('-', ':')} {hour or '00:00:00'}"


def build_args(path: Path, record: dict, me: str) -> list[str]:
    author = record.get("quien_publica")
    credit = f"Publicada por {author} en Facebook" if author else "Publicada en Facebook"
    description = _value("\n".join(filter(None, [record.get("descripcion"), credit])))
    args = ["-charset", "filename=utf8", "-charset", "exif=utf8", "-E", "-P", "-overwrite_original"]
    if record.get("fecha"):
        when = exif_datetime(record["fecha"])
        args += [f"-EXIF:DateTimeOriginal={when}", f"-EXIF:CreateDate={when}"]
    return args + [
        f"-XMP-dc:Description={description}",
        f"-EXIF:ImageDescription={description}",
        f"-XMP-iptcExt:PersonInImage={_value(me)}",
        "-XMP-dc:Subject=Facebook",
        str(path),
    ]


def write_metadata(exiftool: str, path: Path, record: dict, me: str) -> None:
    # Los argumentos van por stdin en UTF-8: la linea de comandos de Windows estropea los acentos
    try:
        result = subprocess.run([exiftool, "-@", "-"], input="\n".join(build_args(path, record, me)) + "\n",
                                capture_output=True, encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ExifToolError(str(exc)) from exc
    if result.returncode:
        raise ExifToolError(result.stderr.strip() or f"ExifTool terminó con código {result.returncode}")
