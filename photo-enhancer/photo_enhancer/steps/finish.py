"""Acabado: quita el velo que quedo, da contraste local y color, y pone un grano fino parejo.

El grano va al final a proposito: une las zonas que los modelos dejaron lisas con las que conservan textura.
"""
from __future__ import annotations

import cv2
import numpy as np

from . import night

HAZE = 0.6          # parte del velo restante que se quita
CLARITY = 0.35      # contraste local; en las caras, la mitad para no endurecer los rasgos
SHARPEN = 0.6
VIVID = 70.0        # croma a partir del cual ya no se sube el color: evita saturar luces y ropa


def _calm(shape: tuple[int, int], faces: list[np.ndarray]) -> np.ndarray:
    """1 en la foto y 0.5 en las caras, con borde suave."""
    height, width = shape
    mask = np.ones(shape, np.float32)
    ys, xs = np.ogrid[:height, :width]
    for points in faces:
        x, y = points.mean(axis=0)
        reach = 1.5 * max(float(np.ptp(points, axis=0).max()), 1.0)
        distance = np.sqrt((xs - x) ** 2 + (ys - y) ** 2) / reach
        mask = np.minimum(mask, 0.5 + 0.5 * np.clip(distance - 1, 0, 1))
    return mask


def apply(rgb: np.ndarray, faces: list[np.ndarray], color: float, grain: float) -> np.ndarray:
    """rgb: float 0-1. faces: puntos de las caras en px de rgb. grain: desviacion en L*."""
    size = max(rgb.shape[:2])
    linear = night._linear(rgb)
    lab = cv2.cvtColor(night._srgb(np.maximum(linear - HAZE * night.veil(linear, faces), linear * night.KEEP)),
                       cv2.COLOR_RGB2LAB)
    light = lab[..., 0].copy()
    calm = _calm(light.shape, faces)
    base = night._guided(light / 100, light / 100, max(size // 60, 2), 1e-2) * 100
    out = light + calm * (CLARITY * (light - base)
                          + SHARPEN * (light - cv2.GaussianBlur(light, (0, 0), max(size / 1000, 0.6))))
    if grain:
        # Semilla fija: la misma foto da siempre el mismo resultado
        noise = np.random.default_rng(0).standard_normal(light.shape, np.float32)
        noise = cv2.GaussianBlur(noise, (0, 0), 0.7)
        # Menos grano en negros y blancos, como en una foto real
        out += grain * noise / noise.std() * np.clip(light / 25, 0.25, 1) * np.clip((100 - light) / 30, 0, 1)
    chroma = np.hypot(lab[..., 1], lab[..., 2])
    lab[..., 1:] *= (1 + (color - 1) * calm * np.clip(1 - chroma / VIVID, 0, 1))[..., None]
    lab[..., 0] = np.clip(out, 0, 100)
    return np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB), 0, 1)
