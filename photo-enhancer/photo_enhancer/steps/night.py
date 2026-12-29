"""Fotos de noche con flash debil: quita el velo, corrige el tinte y da luz tomando la piel como referencia.

Solo son curvas y ganancias suaves: ningun pixel se redibuja, asi que los rostros no cambian de forma.
"""
from __future__ import annotations

import cv2
import numpy as np

VEIL = 0.8                        # parte del velo (humo, flash, negros lavados) que se quita
SKIN_LIGHT = 63.0                 # L* buscado en la piel
SKIN_AB = (12.5, 18.5)            # tono medio de la piel con luz neutra; solo se usa el matiz, no se iguala a nadie
TINT = 0.85                       # cuanto se corrige el tinte
MAX_TINT = 1.6
LOCAL_LIGHT = 0.4                 # cuanto se empareja la luz entre personas cercanas y lejanas al flash
MAX_GAIN = 5.0                    # tope de exposicion (lineal), para no levantar solo ruido
KEEP = 0.35                       # parte minima de cada pixel que queda al quitar el velo
SHADOW = 0.035                    # punto (lineal) bajo el que las sombras se hunden en vez de aclararse


def _linear(rgb: np.ndarray) -> np.ndarray:
    return np.where(rgb <= 0.04045, rgb / 12.92, ((np.maximum(rgb, 0) + 0.055) / 1.055) ** 2.4).astype(np.float32)


def _srgb(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055).astype(np.float32)


def _light(linear: np.ndarray) -> np.ndarray:
    return linear @ np.array([0.2126, 0.7152, 0.0722], np.float32)


def _to_linear_light(lstar: float) -> float:
    return ((lstar + 16) / 116) ** 3


def veil(linear: np.ndarray, faces: list[np.ndarray]) -> np.ndarray:
    """Luz pareja sumada a cada zona, por canal: lo mas oscuro de su entorno, muy suavizado."""
    height, width = linear.shape[:2]
    ratio = 160 / max(height, width)
    small = cv2.resize(linear, (max(round(width * ratio), 8), max(round(height * ratio), 8)),
                       interpolation=cv2.INTER_AREA)
    # Una cara grande y pareja no es velo: ahi vale lo mas oscuro de alrededor
    for points in faces:
        center, reach = points.mean(axis=0) * ratio, 1.6 * float(np.ptp(points, axis=0).max()) * ratio
        size = 2 * max(round(reach * 1.5), 1) + 1
        around = cv2.erode(small, np.ones((size, size), np.uint8), borderType=cv2.BORDER_REPLICATE)
        inside = np.zeros(small.shape[:2], np.uint8)
        cv2.circle(inside, (round(float(center[0])), round(float(center[1]))), max(round(reach), 1), 1, -1)
        small = np.where(inside[..., None] > 0, around, small)
    # Apertura y no solo minimo: donde el humo cambia rapido, el minimo se queda corto
    kernel = np.ones((21, 21), np.uint8)
    low = cv2.dilate(cv2.erode(small, kernel, borderType=cv2.BORDER_REPLICATE), kernel, borderType=cv2.BORDER_REPLICATE)
    low = cv2.GaussianBlur(low, (0, 0), 9, borderType=cv2.BORDER_REPLICATE)
    return np.clip(cv2.resize(low, (width, height), interpolation=cv2.INTER_CUBIC), 0, None)


def skin(linear: np.ndarray, faces: list[np.ndarray]) -> list[tuple[np.ndarray, np.ndarray]]:
    """(puntos, color mediano entre ojos y boca) de cada cara de 5 puntos."""
    colors = []
    for points in faces:
        center = points.mean(axis=0)
        hull = cv2.convexHull((center + (points - center) * 0.85).astype(np.float32)).astype(np.int32)
        mask = np.zeros(linear.shape[:2], np.uint8)
        cv2.fillConvexPoly(mask, hull, 1)
        pixels = linear[mask > 0]
        if len(pixels) >= 12:
            light = _light(pixels)
            # Sin brillos ni sombras (cejas, labios, fosas)
            keep = pixels[(light >= np.percentile(light, 35)) & (light <= np.percentile(light, 90))]
            colors.append((points, np.median(keep, axis=0)))
    return colors


def tint(color: np.ndarray) -> np.ndarray:
    """Ganancia por canal que lleva una piel a un matiz natural sin cambiar su claridad."""
    target = cv2.cvtColor(np.array([[[SKIN_LIGHT, *SKIN_AB]]], np.float32), cv2.COLOR_LAB2RGB)
    target = _linear(target)[0, 0]
    ratio = target / np.maximum(color, 1e-4) / (_light(target) / max(float(_light(color)), 1e-4))
    return np.clip(ratio ** TINT, 1 / MAX_TINT, MAX_TINT).astype(np.float32)


def spread(shape: tuple[int, int], faces: list[np.ndarray], gains: np.ndarray) -> np.ndarray:
    """Mapa suave de ganancias: la de cada cara cerca de ella y la mediana lejos. El humo y el flash no son parejos."""
    height, width = shape
    step = max(max(shape) / 160, 1)
    ys, xs = np.mgrid[0:max(round(height / step), 2), 0:max(round(width / step), 2)].astype(np.float32) * step
    total = np.full((*ys.shape, 1), 0.3, np.float32)
    field = total * np.median(gains, axis=0)
    for points, gain in zip(faces, gains):
        center = points.mean(axis=0)
        reach = 5 * max(float(np.linalg.norm(points[1] - points[0])), float(np.ptp(points[:, 1])), max(shape) / 60)
        weight = np.exp(-((xs - center[0]) ** 2 + (ys - center[1]) ** 2) / (2 * reach * reach))[..., None]
        total, field = total + weight, field + weight * gain
    return cv2.resize((field / total).astype(np.float32), (width, height), interpolation=cv2.INTER_CUBIC)


def _without_veil(linear: np.ndarray, faces: list[np.ndarray]) -> np.ndarray:
    return np.maximum(linear - VEIL * veil(linear, faces), linear * KEEP)


def measure(rgb: np.ndarray, faces: list[np.ndarray]) -> tuple[float, float] | None:
    """(L*, exceso de verde) de la piel mediana de una foto uint8, sin contar el velo; None si no hay caras medibles.

    El exceso es la correccion rojo/verde que pide la piel: 1 = matiz natural.
    """
    colors = skin(_without_veil(_linear(rgb.astype(np.float32) / 255), faces), faces)
    if not colors:
        return None
    gain = np.median([tint(c) for _, c in colors], axis=0)
    return float(116 * np.cbrt(np.median([_light(c) for _, c in colors])) - 16), float(gain[0] / gain[1])


def apply(rgb: np.ndarray, faces: list[np.ndarray]) -> np.ndarray:
    """rgb: float 0-1. faces: puntos de las caras en px de rgb."""
    linear = _without_veil(_linear(rgb), faces)
    colors = skin(linear, faces)
    if colors:
        gains = np.array([tint(c) for _, c in colors])
        lights = np.array([float(_light(c * g)) for (_, c), g in zip(colors, gains)])
        reference = float(np.median(lights))
        gains = gains * np.clip((reference / np.maximum(lights, 1e-4)) ** LOCAL_LIGHT, 0.6, 1.6)[:, None]
        gain = spread(linear.shape[:2], [p for p, _ in colors], gains)
        goal = _to_linear_light(SKIN_LIGHT)
    else:
        # Sin caras: grises medios a medias y las luces como referencia
        mean = linear.mean(axis=(0, 1))
        gain = np.clip((mean.mean() / np.maximum(mean, 1e-4)) ** 0.4, 0.8, 1.25).astype(np.float32)
        reference, goal = float(np.percentile(_light(linear * gain), 92)), 0.25
    linear = linear * gain
    light = np.maximum(_light(linear), 1e-5)
    # Curva con pie y hombro que pasa por reference -> goal
    exposure = float(np.clip(goal / max(reference, 1e-4), 1.0, MAX_GAIN))
    shadow = SHADOW / exposure
    wanted = min(goal, reference * exposure)
    # Inversa del hombro en el punto buscado
    b = 1 - wanted
    lifted = 2.2 / 2 * (-b + np.sqrt(b * b + 4 * wanted / 2.2))
    scale = lifted / max(reference * reference / (reference + shadow), 1e-6)
    lifted = light * light / (light + shadow) * scale
    curved = lifted * (1 + lifted / 2.2) / (1 + lifted)
    out = linear * (curved / light)[..., None]
    # Lo que se sale de rango pierde color en vez de cambiar de tono
    peak = out.max(axis=2, keepdims=True)
    gray = np.clip(curved, 0, 1)[..., None]
    mix = np.clip((peak - 1) / np.maximum(peak - gray, 1e-4), 0, 1)
    out = _srgb(out + (gray - out) * mix)

    lab = cv2.cvtColor(out, cv2.COLOR_RGB2LAB)
    # El ruido de color crece al aclarar: se suaviza solo el color, siguiendo los bordes de la luminancia
    size = max(out.shape[:2])
    for channel in (1, 2):
        lab[..., channel] = _guided(lab[..., 0] / 100, lab[..., channel], max(size // 200, 2), 2e-3)
    # Contraste local muy suave
    lab[..., 0] += 0.25 * (lab[..., 0] - cv2.GaussianBlur(lab[..., 0], (0, 0), size / 400))
    return np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB), 0, 1)


def _guided(guide: np.ndarray, source: np.ndarray, radius: int, eps: float) -> np.ndarray:
    def box(x):
        return cv2.blur(x, (2 * radius + 1, 2 * radius + 1))

    mean_g, mean_s = box(guide), box(source)
    a = (box(guide * source) - mean_g * mean_s) / (box(guide * guide) - mean_g * mean_g + eps)
    b = mean_s - a * mean_g
    return box(a) * guide + box(b)
