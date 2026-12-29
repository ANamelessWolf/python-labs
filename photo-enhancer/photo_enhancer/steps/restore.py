"""Artefactos JPG (FBCNN), ruido (SCUNet) y movimiento (NAFNet): el modelo mezclado con el original."""
from __future__ import annotations

import numpy as np


LUMA = np.array([0.299, 0.587, 0.114], np.float32)


def apply(engine, key: str, rgb: np.ndarray, strength: float | np.ndarray, detail: float = 0) -> np.ndarray:
    """detail: parte de la textura original que se devuelve a la luminancia; el color queda limpio."""
    result = rgb + strength * (engine.run(key, rgb) - rgb)
    if detail:
        # La textura se toma sin bloques de JPG: si no, volverian con ella
        texture = (engine.run("jpeg", rgb) - result) @ LUMA
        result = result + detail * texture[..., None]
    return result
