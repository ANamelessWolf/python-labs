"""Catalogo de modelos, descarga verificada y carga con spandrel."""
from __future__ import annotations

import hashlib
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .errors import ConfigError

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
GITHUB = "https://github.com"


@dataclass(frozen=True)
class Model:
    key: str
    label: str
    file: str
    url: str
    sha256: str
    license: str


CATALOG = {m.key: m for m in (
    Model("jpeg", "FBCNN", "fbcnn_color.pth",
          f"{GITHUB}/jiaxi-jiang/FBCNN/releases/download/v1.0/fbcnn_color.pth", "8b0e4ef23d59cf7ac934a342cb31a17619e4fa4a0b3374a9d78c5174312387e8", "Apache-2.0"),
    Model("denoise", "SCUNet PSNR", "scunet_color_real_psnr.pth",
          f"{GITHUB}/cszn/KAIR/releases/download/v1.0/scunet_color_real_psnr.pth", "fa78899ba2caec9d235a900e91d96c689da71c42029230c2028b00f09f809c2e", "Apache-2.0"),
    # Enlace oficial (Google Drive) de docs/GoPro.md del repositorio de NAFNet
    Model("deblur", "NAFNet GoPro", "NAFNet-GoPro-width64.pth",
          "https://drive.usercontent.google.com/download?id=1S0PVRbyTakYY9a82kujgZLbMihfNBLfC&export=download&confirm=t",
          "329d3ab4077b8d6b7ff61de376e483714667960bf85be027bf4335cda701196f", "MIT"),
    Model("upscale", "Real-ESRGAN x2plus", "RealESRGAN_x2plus.pth",
          f"{GITHUB}/xinntao/Real-ESRGAN/releases/download/v0.2.1/RealESRGAN_x2plus.pth", "49fafd45f8fd7aa8d31ab2a22d14d91b536c34494a5cfe31eb5d89c2fa266abb", "BSD-3-Clause"),
    Model("codeformer", "CodeFormer", "codeformer.pth",
          f"{GITHUB}/sczhou/CodeFormer/releases/download/v0.1.0/codeformer.pth", "1009e537e0c2a07d4cabce6355f53cb66767cd4b4297ec7a4a64ca4b8a5684b7", "S-Lab 1.0 (no comercial)"),
    Model("gfpgan", "GFPGAN 1.4", "GFPGANv1.4.pth",
          f"{GITHUB}/TencentARC/GFPGAN/releases/download/v1.3.0/GFPGANv1.4.pth", "e2cd4703ab14f4d01fd1383a8a8b266f9a5833dacee8e6a79d3bf21a1b6be5ad", "Apache-2.0"),
    # Los nombres de estos dos los fija facexlib
    Model("detect", "RetinaFace", "detection_Resnet50_Final.pth",
          f"{GITHUB}/xinntao/facexlib/releases/download/v0.1.0/detection_Resnet50_Final.pth", "6d1de9c2944f2ccddca5f5e010ea5ae64a39845a86311af6fdf30841b0a5a16d", "MIT"),
    Model("parse", "ParseNet", "parsing_parsenet.pth",
          f"{GITHUB}/xinntao/facexlib/releases/download/v0.2.2/parsing_parsenet.pth", "3d558d8d0e42c20224f13cf5a29c79eba2d59913419f945545d8cf7b72920de2", "MIT"),
)}


def model_path(key: str) -> Path:
    return MODELS_DIR / CATALOG[key].file


def sha256(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def fetch(model: Model) -> str:
    """Descarga si falta o esta danado. El archivo solo aparece con su nombre final si el SHA-256 coincide."""
    target = MODELS_DIR / model.file
    if target.exists() and sha256(target) == model.sha256:
        return "ya estaba"
    part = target.with_name(target.name + ".part")
    try:
        with urllib.request.urlopen(model.url, timeout=60) as response, part.open("wb") as out:
            while chunk := response.read(1 << 20):
                out.write(chunk)
        found = sha256(part)
        if found != model.sha256:
            raise ConfigError(f"SHA-256 inesperado ({found}). El archivo publicado cambió o la descarga falló.")
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    return "descargado"


def download_all(on_done) -> int:
    """Descarga todo en paralelo; on_done(model, estado, error). Devuelve cuantos fallaron."""
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    failed = 0
    with ThreadPoolExecutor(4) as pool:
        jobs = [(model, pool.submit(fetch, model)) for model in CATALOG.values()]
        for model, job in jobs:
            try:
                on_done(model, job.result(), None)
            except (OSError, ConfigError) as exc:
                failed += 1
                on_done(model, None, exc)
    return failed


def require(keys: list[str]) -> None:
    missing = [CATALOG[key].label for key in keys if not model_path(key).exists()]
    if missing:
        raise ConfigError(f"Faltan modelos: {', '.join(missing)}. Descárgalos con: "
                          "python -m photo_enhancer download-models")
