"""Medidas de una foto y decision de que pasos necesita. Solo OpenCV: no usa la GPU.

Los umbrales estan calibrados con fotos de Facebook (604 a 2048 px). Subirlos o bajarlos aqui cambia el modo auto.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import cv2
import numpy as np

BLOCKINESS_MIN = 1.45      # escalon en la rejilla de 8x8 frente al resto; 1 = sin bloques
NOISE_MIN = 2.0            # desviacion (0-255) en las zonas mas lisas
SHARPNESS_MAX = 0.06       # varianza del laplaciano / varianza de la imagen, a 800 px
MOTION_MIN = 1.5           # energia de bordes en la direccion mas nitida / la mas borrosa
DARK_MEAN = 62.0           # luminancia media (0-255)
DARK_P90 = 135.0           # y ademas sin zonas claras amplias
GRAY_CHROMA = 3.0          # croma maxima (p99) para tratarla como blanco y negro


@dataclass(frozen=True)
class Analysis:
    width: int
    height: int
    brightness: float
    p90: float
    sharpness: float
    motion: float
    noise: float
    blockiness: float
    jpeg_quality: int | None
    gray: bool

    @property
    def long_side(self) -> int:
        return max(self.width, self.height)

    def as_dict(self) -> dict:
        return {k: round(v, 3) if isinstance(v, float) else v for k, v in asdict(self).items()}


def jpeg_quality(tables: dict | None) -> int | None:
    """Calidad aproximada (escala de libjpeg) segun la tabla de cuantizacion de luminancia."""
    if not tables:
        return None
    # Suma de la tabla estandar de libjpeg a calidad 50
    scale = sum(tables[min(tables)]) / 3692 * 100
    quality = (200 - scale) / 2 if scale <= 100 else 5000 / scale
    return int(np.clip(round(quality), 1, 100))


def _blockiness(y: np.ndarray) -> float:
    ratios = []
    for img in (y, y.T):
        columns = np.abs(np.diff(img, axis=1)).mean(axis=0)
        if columns.size < 24:
            continue
        on_grid = np.arange(columns.size) % 8 == 7
        ratios.append(columns[on_grid].mean() / max(columns[~on_grid].mean(), 0.1))
    return float(np.mean(ratios)) if ratios else 1.0


def _noise(y: np.ndarray) -> float:
    """Desviacion del residuo en los bloques mas lisos, sin contar los quemados o totalmente negros."""
    residual = y - cv2.GaussianBlur(y, (0, 0), 1.2)
    h, w = (y.shape[0] // 16) * 16, (y.shape[1] // 16) * 16
    if not h or not w:
        return 0.0

    def blocks(img):
        return img[:h, :w].reshape(h // 16, 16, w // 16, 16).swapaxes(1, 2).reshape(-1, 256)

    means = blocks(y).mean(axis=1)
    stds = blocks(residual).std(axis=1)[(means > 20) & (means < 235)]
    # El desenfoque se lleva parte del ruido: 1.13 lo compensa para ruido blanco
    return float(np.percentile(stds, 5) * 1.13) if stds.size >= 8 else 0.0


def _motion(y: np.ndarray) -> float:
    gx, gy = cv2.Sobel(y, cv2.CV_32F, 1, 0), cv2.Sobel(y, cv2.CV_32F, 0, 1)
    xx, yy, xy = float((gx * gx).mean()), float((gy * gy).mean()), float((gx * gy).mean())
    root = np.hypot(xx - yy, 2 * xy)
    return float(np.sqrt((xx + yy + root) / max(xx + yy - root, 1e-3)))


def analyze(rgb: np.ndarray, tables: dict | None = None) -> Analysis:
    height, width = rgb.shape[:2]
    ycc = cv2.cvtColor(rgb, cv2.COLOR_RGB2YCrCb).astype(np.float32)
    y = ycc[..., 0]
    scale = 800 / max(height, width)
    small = cv2.resize(y, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else y
    smooth = cv2.GaussianBlur(small, (0, 0), 0.8)
    return Analysis(
        width=width, height=height,
        brightness=float(y.mean()), p90=float(np.percentile(y, 90)),
        sharpness=float(cv2.Laplacian(smooth, cv2.CV_32F, ksize=3).var() / max(float(smooth.var()), 1.0)),
        motion=_motion(smooth), noise=_noise(y), blockiness=_blockiness(y),
        jpeg_quality=jpeg_quality(tables),
        gray=bool(np.percentile(np.abs(ycc[..., 1:] - 128), 99) <= GRAY_CHROMA),
    )


def needs(step: str, a: Analysis, min_side: int) -> str | None:
    """Motivo por el que la foto necesita el paso, o None."""
    # No se mira jpeg_quality: Facebook recomprime a ~86 fotos que ya traian artefactos
    if step == "jpeg" and a.blockiness >= BLOCKINESS_MIN:
        return f"bloques {a.blockiness:.2f}"
    if step == "denoise" and a.noise >= NOISE_MIN:
        return f"ruido {a.noise:.1f}"
    if step == "deblur" and a.sharpness < SHARPNESS_MAX and a.motion >= MOTION_MIN:
        return f"nitidez {a.sharpness:.3f}, movimiento {a.motion:.1f}"
    if step == "light" and a.brightness < DARK_MEAN and a.p90 < DARK_P90:
        return f"brillo {a.brightness:.0f}"
    if step == "upscale" and a.long_side < min_side:
        return f"{a.long_side} px < {min_side}"
    return None
