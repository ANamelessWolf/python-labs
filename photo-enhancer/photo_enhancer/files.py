"""Que fotos se procesan, donde queda cada salida y lectura de imagenes."""
from __future__ import annotations

import io
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms, ImageOps

from .errors import ConfigError

EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp"}


@dataclass(frozen=True)
class Job:
    source: Path
    output: Path

    @property
    def compare(self) -> Path:
        return self.output.parent / "compare" / self.output.name


@dataclass
class Photo:
    rgb: np.ndarray            # uint8, ya rotada
    icc: bytes | None
    tables: dict | None        # cuantizacion, solo JPG
    rotated: bool
    reusable: bool             # los bytes originales valen como salida JPG


def default_output(target: Path) -> Path:
    return (target if target.is_dir() else target.parent) / "enhanced"


def output_name(source: Path, siblings: set[str]) -> str:
    """foto.jpg y foto.png en la misma carpeta no pueden dar la misma salida."""
    if source.suffix.lower() == ".jpg":
        return source.stem + ".jpg"
    stem = source.stem.lower()
    clash = any(name != source.name.lower() and Path(name).stem == stem and Path(name).suffix in EXTENSIONS
                for name in siblings)
    return f"{source.stem}_{source.suffix[1:].lower()}.jpg" if clash else source.stem + ".jpg"


def find_jobs(target: Path, output: Path, recursive: bool = False) -> list[Job]:
    target, output = target.resolve(), output.resolve()
    if not target.exists():
        raise ConfigError(f"No existe: {target}")
    if target.is_file():
        if target.suffix.lower() not in EXTENSIONS:
            raise ConfigError(f"Formato no soportado: {target.name} ({', '.join(sorted(EXTENSIONS))})")
        root, sources = target.parent, [target]
    else:
        root, sources = target, []
        for folder, dirs, names in os.walk(target):
            here = Path(folder)
            # Nada de lo que genera el programa vuelve a entrar como foto
            dirs[:] = sorted(d for d in dirs if recursive and here / d != output and d.lower() != "enhanced")
            sources += [here / n for n in sorted(names)
                        if Path(n).suffix.lower() in EXTENSIONS and not n.startswith(".")]
    if output == root or output.is_file():
        raise ConfigError("--output tiene que ser una carpeta distinta a la de los originales.")

    siblings: dict[Path, set[str]] = {}
    jobs = []
    for source in sources:
        folder = source.parent
        if folder not in siblings:
            siblings[folder] = {n.lower() for n in os.listdir(folder)}
        jobs.append(Job(source, output / folder.relative_to(root) / output_name(source, siblings[folder])))
    # Con --output dentro de la carpeta (o en otra con fotos), nunca pisar un original
    originals = {os.path.normcase(s) for s in sources}
    if any(os.path.normcase(job.output) in originals for job in jobs):
        raise ConfigError("La salida sobrescribiría originales: elige otra carpeta en --output.")
    return jobs


def load(path: Path, max_side: int = 0) -> Photo:
    """max_side: reduce las fotos mas grandes; 0 = sin limite."""
    with Image.open(path) as image:
        image.load()
        icc, mode, is_jpeg = image.info.get("icc_profile"), image.mode, image.format == "JPEG"
        tables = getattr(image, "quantization", None)
        rotated = image.getexif().get(0x0112, 1) not in (0, 1)
        image = ImageOps.exif_transpose(image)
        if mode.startswith("I;16") or mode in ("I", "F"):
            values = np.asarray(image, dtype=np.float32)
            image = Image.fromarray((values / (257 if values.max() > 255 else 1)).clip(0, 255).astype(np.uint8))
            icc = None
        elif mode == "CMYK" and icc:
            image = ImageCms.profileToProfile(image, ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                                              ImageCms.createProfile("sRGB"), outputMode="RGB")
            icc = None
        elif mode in ("CMYK", "L", "LA", "LAB"):
            icc = None  # el perfil no es RGB y la salida si
        if image.has_transparency_data:
            image = image.convert("RGBA")
            image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image)
        image = image.convert("RGB")
        reduced = bool(max_side) and max(image.size) > max_side
        if reduced:
            image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS, reducing_gap=None)
        rgb = np.array(image)
    return Photo(rgb, icc, tables, rotated,
                 reusable=is_jpeg and mode in ("RGB", "L") and not rotated and not reduced)
