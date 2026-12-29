"""Luz: gamma y CLAHE suave sobre la luminancia, proporcional a lo oscura que es la foto."""
from __future__ import annotations

import cv2
import numpy as np

TARGET_MEAN = 0.38     # luminancia media buscada (0-1)
MIN_GAMMA = 0.62       # tope de aclarado: una foto de noche sigue siendo de noche
CLAHE_MIX = 0.35


def apply(rgb: np.ndarray) -> np.ndarray:
    lab = cv2.cvtColor(rgb.astype(np.float32), cv2.COLOR_RGB2LAB)
    light = lab[..., 0] / 100
    mean = float(np.clip(light.mean(), 0.02, 0.98))
    gamma = float(np.clip(np.log(TARGET_MEAN) / np.log(mean), MIN_GAMMA, 1.0))
    lifted = np.power(np.clip(light, 0, 1), gamma)
    clahe = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8)).apply((lifted * 65535).astype(np.uint16))
    result = lifted + CLAHE_MIX * (clahe.astype(np.float32) / 65535 - lifted)
    # Al aclarar, el color se ve lavado: se compensa a medias
    boost = np.clip(np.sqrt(result / np.maximum(light, 0.02)), 1.0, 1.3)
    lab = np.dstack([result * 100, lab[..., 1] * boost, lab[..., 2] * boost]).astype(np.float32)
    return np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB), 0, 1)
