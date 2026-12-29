"""Deteccion y restauracion de caras.

La cara restaurada nunca se pega tal cual: se calcula la diferencia con el recorte original, se le quita el cambio de
tono y parte del detalle fino, y se suma a la foto con una mascara suave. Asi la intensidad es ajustable y se conserva
el detalle del original por encima de los 512 px del modelo.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
import torch

SIZE = 512
# Ojos, nariz y comisuras en el recorte alineado de FFHQ a 512 px
TEMPLATE = np.array([[192.98138, 239.94708], [318.90277, 240.1936], [256.63416, 314.01935],
                     [201.26117, 371.41043], [313.08905, 371.15118]], np.float32)
DETECT_SIDE = 1600
CONFIDENCE = 0.9       # para restaurar
GUARD_CONFIDENCE = 0.5 # para proteger: mejor proteger de mas que deformar una cara dudosa
DETAIL_MIN = 7.0       # detalle real de la cara (ver detail); por debajo, los modelos inventan los rasgos
DETAIL_FULL = 12.0
MAX_YAW = 0.35         # desvio de la nariz respecto al centro de los ojos, en distancias entre ojos
MIN_EYES = 0.55        # distancia entre ojos / distancia ojos-boca; menor en caras de perfil
MAX_FACE = 400         # px; a partir de aqui la cara ya tiene mas detalle que el modelo
# Clases de ParseNet que se restauran: piel, cejas, ojos, lentes, nariz, orejas, boca y labios, no pelo ni ropa
FACE_CLASSES = [0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0]


@dataclass(frozen=True)
class Face:
    size: float            # ancho en px de la foto original
    points: np.ndarray     # 5 x 2
    skip: str | None       # motivo para no tocarla
    box: tuple[float, float, float, float] = (0, 0, 0, 0)
    score: float = 1.0
    detail: float = DETAIL_FULL


def skip_reason(size: float, points: np.ndarray, min_face: int, force: bool = False) -> str | None:
    if size < min_face:
        return "pequeña"
    left, right, nose, mouth_l, mouth_r = points
    eyes = float(np.linalg.norm(right - left))
    middle, mouth = (left + right) / 2, (mouth_l + mouth_r) / 2
    axis = (right - left) / max(eyes, 1e-3)
    if abs(float(np.dot(nose - middle, axis))) / max(eyes, 1e-3) > MAX_YAW \
            or eyes / max(float(np.linalg.norm(mouth - middle)), 1e-3) < MIN_EYES:
        return "de perfil"
    if size > MAX_FACE and not force:
        return "ya tiene detalle"
    return None


def detail(rgb: np.ndarray, box) -> float:
    """Detalle real de una cara: proporcion de bordes finos por su ancho. Baja si es pequeña y tambien si es borrosa."""
    x1, y1, x2, y2 = (int(max(v, 0)) for v in box)
    crop = rgb[y1:y2, x1:x2]
    if min(crop.shape[:2]) < 8:
        return 0.0
    y = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY).astype(np.float32)
    fine = float((y - cv2.GaussianBlur(y, (0, 0), 1.0)).std())
    return fine / max(float(y.std()), 4.0) * (box[2] - box[0])


@torch.inference_mode()
def detect(engine, rgb: np.ndarray, min_face: int, force: bool = False, protect: int = 0) -> list[Face]:
    """rgb: uint8 original. Incluye caras dudosas (score < CONFIDENCE), que solo sirven para proteger."""
    longest = max(rgb.shape[:2])
    scale = min(2.0, DETECT_SIDE / longest)  # ampliar las fotos chicas ayuda a encontrar caras lejanas
    image = cv2.resize(rgb, None, fx=scale, fy=scale,
                       interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC) if scale != 1 else rgb
    found = engine.model("detect").detect_faces(image[..., ::-1].astype(np.float32), GUARD_CONFIDENCE)
    faces = []
    for row in np.asarray(found, np.float32).reshape(-1, 15):
        box, points = tuple(float(v) / scale for v in row[:4]), row[5:].reshape(5, 2) / scale
        size, amount = box[2] - box[0], detail(rgb, box)
        skip = skip_reason(size, points, min_face, force)
        if skip is None and protect and amount < DETAIL_MIN:
            skip = "borrosa"
        faces.append(Face(size, points, skip, box, float(row[4]), amount))
    return faces


def trust(face: Face, protect: int) -> float:
    """Cuanto se deja actuar a los modelos que redibujan: 0 en caras pequeñas o borrosas, 1 en las que tienen detalle."""
    if not protect:
        return 1.0
    by_size = (face.size / protect - 0.64) / 0.36
    by_detail = (face.detail - DETAIL_MIN) / (DETAIL_FULL - DETAIL_MIN)
    return float(np.clip(min(by_size, by_detail), 0, 1))


def guard(shape: tuple[int, int], faces: list[Face], protect: int, scale: float = 1.0) -> np.ndarray | float:
    """Mascara 0-1 (alto x ancho x 1) por la que se multiplica la intensidad del modelo; 1 si no hay nada que proteger."""
    weak = [(f, trust(f, protect)) for f in faces]
    weak = [(f, t) for f, t in weak if t < 1]
    if not weak:
        return 1.0
    mask = np.ones(shape, np.float32)
    ys, xs = np.ogrid[:shape[0], :shape[1]]
    for face, value in weak:
        x1, y1, x2, y2 = (v * scale for v in face.box)
        # Elipse con toda la cabeza dentro y un borde suave: asi no se nota el cambio en medio de la cara
        rx, ry = max((x2 - x1) * 0.6, 1), max((y2 - y1) * 0.6, 1)
        distance = np.sqrt(((xs - (x1 + x2) / 2) / rx) ** 2 + ((ys - (y1 + y2) / 2) / ry) ** 2)
        edge = np.clip((distance - 1) / 0.5, 0, 1)
        mask = np.minimum(mask, value + (1 - value) * edge * edge * (3 - 2 * edge))
    return mask[..., None].astype(np.float32)


def blend_delta(crop: np.ndarray, restored: np.ndarray, strength: float, texture: float) -> np.ndarray:
    """Cambio a sumar a la foto, sin deriva de luz ni color y con la textura original que se pida."""
    delta = restored - crop
    delta = delta - cv2.GaussianBlur(delta, (0, 0), 24)
    fine = delta - cv2.GaussianBlur(delta, (0, 0), 1.5)
    return strength * (delta - texture * fine)


@torch.inference_mode()
def _restore(engine, crop: np.ndarray, model: str, fidelity: float) -> tuple[np.ndarray, np.ndarray]:
    """Cara restaurada y mascara de la zona de la cara, ambas de 512 px."""
    # Estos modelos trabajan en [-1, 1], no en el [0, 1] que asume spandrel: se llama a la red directamente
    net = engine.model(model).model
    x = engine.tensor(crop) * 2 - 1
    out = net(x, weight=fidelity)[0] if model == "codeformer" else net(x)[0]
    out = out.clamp(-1, 1)
    labels = engine.model("parse")(out)[0].argmax(dim=1)[0]
    mask = torch.tensor(FACE_CLASSES, dtype=torch.float32, device=labels.device)[labels].cpu().numpy()
    mask = cv2.GaussianBlur(cv2.erode(mask, np.ones((9, 9), np.uint8)), (0, 0), 11)
    border = np.zeros_like(mask)
    border[24:-24, 24:-24] = 1
    return engine.array((out + 1) / 2), mask * cv2.GaussianBlur(border, (0, 0), 8)


def apply(engine, rgb: np.ndarray, faces: list[Face], scale: float, model: str, fidelity: float, strength: float,
          texture: float) -> np.ndarray:
    """scale: cuanto crecio la foto desde la deteccion."""
    result = rgb.copy()
    height, width = rgb.shape[:2]
    for face in faces:
        matrix, _ = cv2.estimateAffinePartial2D(face.points * scale, TEMPLATE, method=cv2.LMEDS)
        if matrix is None:
            continue
        shrink = np.hypot(matrix[0, 0], matrix[0, 1])
        # Al reducir una cara grande, suavizar antes evita aliasing
        source = cv2.GaussianBlur(rgb, (0, 0), 0.5 / shrink) if shrink < 0.8 else rgb
        crop = cv2.warpAffine(source, matrix, (SIZE, SIZE), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT_101)
        crop = np.clip(crop, 0, 1)
        restored, mask = _restore(engine, crop, model, fidelity)
        delta = blend_delta(crop, restored, strength, texture) * mask[..., None]
        result += cv2.warpAffine(delta, matrix, (width, height), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    return np.clip(result, 0, 1)
