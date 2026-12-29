"""Metadatos del JPG de salida con ExifTool (un solo proceso para todo el lote)."""
from __future__ import annotations

import html
import re
import shutil
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

from .errors import ConfigError, PhotoError

TIMEOUT = 60  # segundos por foto

# Con --no-people solo se conserva esto del original: nada que identifique personas, lugar o autor
SAFE_TAGS = ("DateTimeOriginal", "CreateDate", "OffsetTimeOriginal", "Make", "Model", "LensModel", "ExposureTime",
             "FNumber", "ISO", "FocalLength", "Flash", "ColorSpace")


def find_exiftool() -> list[str]:
    # El paquete de conda es un script de Perl; su .bat no sirve para un proceso persistente. No exige activar el env
    prefix = Path(sys.prefix)
    perl, script = prefix / "Library" / "bin" / "perl.exe", prefix / "bin" / "exiftool"
    if perl.exists() and script.exists():
        return [str(perl), str(script)]
    found = shutil.which("exiftool")
    if not found or found.lower().endswith(".bat"):
        raise ConfigError("No encuentro ExifTool. Instálalo con: conda install -c conda-forge exiftool")
    return [found]


class ExifTool:
    def __init__(self):
        self.command = find_exiftool()
        self.process: subprocess.Popen | None = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.process and self.process.poll() is None:
            try:
                self.process.communicate(b"-stay_open\nFalse\n", timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                self.process.kill()

    def run(self, args: list[str]) -> str:
        """Los argumentos van por stdin en UTF-8: la linea de comandos de Windows estropea los acentos."""
        if any("\n" in a or "\r" in a for a in args):
            raise PhotoError("Argumento de ExifTool con salto de línea")
        if self.process is None or self.process.poll() is not None:
            self.process = subprocess.Popen([*self.command, "-stay_open", "True", "-@", "-"], stdin=subprocess.PIPE,
                                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        lines = ["-charset", "filename=utf8", "-charset", "exif=utf8", *args, "-echo4", "{status=${status}}", "-execute"]
        self.process.stdin.write(("\n".join(lines) + "\n").encode("utf-8"))
        self.process.stdin.flush()
        # Si ExifTool deja de responder se cierra, y la lectura de abajo termina con error en vez de colgar el lote
        watchdog = threading.Timer(TIMEOUT, self.process.kill)
        watchdog.start()
        try:
            return self._read()
        finally:
            watchdog.cancel()

    def _read(self) -> str:
        output, status = [], None
        # Sin -q en los argumentos: suprime {ready}, que sale por stdout; el estado va por stderr: pueden llegar en cualquier orden
        ready = False
        while not (ready and status is not None):
            line = self.process.stdout.readline().decode("utf-8", "replace")
            if not line:
                raise PhotoError("ExifTool se cerró: " + " ".join(output).strip())
            if match := re.search(r"\{status=(\d+)\}", line):
                status = int(match[1])
                line = line.replace(match[0], "")
            if "{ready}" in line:
                ready = True
                line = line.replace("{ready}", "")
            if line.strip():
                output.append(line.rstrip("\r\n"))
        text = "\n".join(output)
        if status:
            raise PhotoError(f"ExifTool: {text}")
        return text


def escape(text: str) -> str:
    """Para -E: ExifTool decodifica entidades HTML, asi caben saltos de linea en un argumento."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return html.escape(text, quote=False).replace("\n", "&#xa;")


def parse_date(fecha: str, tz: str) -> tuple[str, str | None]:
    """ISO -> ("YYYY:MM:DD HH:MM:SS", zona). Sin hora conocida, 00:00:00 y sin zona."""
    try:
        when = datetime.fromisoformat(fecha)
    except (TypeError, ValueError) as exc:
        raise PhotoError(f"Fecha no válida en el JSON: {fecha!r}") from exc
    offset = None
    if "T" in fecha or " " in fecha:
        own = when.strftime("%z")
        offset = f"{own[:3]}:{own[3:5]}" if own else tz
    return when.strftime("%Y:%m:%d %H:%M:%S"), offset


def record_args(record: dict, tz: str, no_people: bool, processing: str) -> list[str]:
    """Campos del JSON. Los null o vacios se omiten."""
    def clean(key: str) -> str:
        return str(record.get(key) or "").strip()

    args = []
    if fecha := clean("fecha"):
        when, offset = parse_date(fecha, tz)
        args.append(f"-EXIF:DateTimeOriginal={when}")
        args.append(f"-EXIF:OffsetTimeOriginal={offset or ''}")
    comment = []
    if not no_people:
        if text := clean("descripcion"):
            args += [f"-EXIF:ImageDescription={escape(text)}", f"-XMP-dc:Description={escape(text)}"]
        if url := clean("url"):
            args.append(f"-XMP-dc:Source={escape(url)}")
        if fbid := clean("fbid"):
            args.append(f"-XMP-dc:Identifier={escape(fbid)}")
        if who := clean("quien_publica"):
            comment.append(f"Publicado por {who}")
    if downloaded := clean("descargado_en"):
        comment.append(f"Descargado: {downloaded}")
    comment.append(f"Edición: {processing}")
    return args + [f"-EXIF:UserComment={escape(chr(10).join(comment))}"]


def build_args(source: Path, target: Path, reused: bool, settings, record: dict | None, processing: str,
               has_icc: bool = False) -> list[str]:
    """reused: target es una copia exacta del original y ya trae sus metadatos."""
    args = ["-E", "-m", "-overwrite_original"]
    if not has_icc and not reused:
        # Sin esto ExifTool escribe "Uncalibrated"; si el original trae su valor, gana el del original
        args.append("-ExifIFD:ColorSpace#=1")
    if settings.no_people:
        # -all= tambien limpia la copia exacta; el perfil de color se queda
        args += ["-all=", "--ICC_Profile:all", "-TagsFromFile", str(source), *(f"-{tag}" for tag in SAFE_TAGS)]
    elif not reused:
        args += ["-TagsFromFile", str(source), "-all:all"]
    if not reused:
        # La miniatura y el tamaño del original ya no corresponden
        args += ["-IFD1:all=", "-ExifIFD:ExifImageWidth=", "-ExifIFD:ExifImageHeight="]
    args += ["-IFD0:Orientation#=1", f"-XMP-xmp:CreatorTool={escape('photo-enhancer: ' + processing)}"]
    if record:
        args += record_args(record, settings.tz, settings.no_people, processing)
    if settings.author:
        args += [f"-EXIF:Artist={escape(settings.author)}", f"-XMP-dc:Creator={escape(settings.author)}"]
    if settings.copyright:
        args += [f"-EXIF:Copyright={escape(settings.copyright)}", f"-XMP-dc:Rights={escape(settings.copyright)}"]
    return args + [str(target)]


def file_date_args(target: Path) -> list[str]:
    """Fecha del archivo = DateTimeOriginal ya escrito, con su zona si la tiene. Sin fecha no hace nada."""
    args = ["-m", "-P"]
    for tag in ("FileModifyDate", "FileCreateDate"):
        # Gana la ultima asignacion valida: SubSec incluye la zona
        args += [f"-{tag}<EXIF:DateTimeOriginal", f"-{tag}<Composite:SubSecDateTimeOriginal"]
    return args + [str(target)]
