"""Escalado x2 con Real-ESRGAN, mezclado con Lanczos para no dejar la piel plastica."""
from __future__ import annotations

import cv2
import numpy as np


def apply(engine, rgb: np.ndarray, strength: float | np.ndarray) -> np.ndarray:
    result = engine.run("upscale", rgb)
    plain = cv2.resize(rgb, result.shape[1::-1], interpolation=cv2.INTER_LANCZOS4)
    return np.clip(plain + strength * (result - plain), 0, 1)
