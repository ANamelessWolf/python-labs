"""JPG de salida y comparacion lado a lado."""
from __future__ import annotations

import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

MIN_QUALITY = 75


def encode(rgb: np.ndarray, quality: int, icc: bytes | None = None) -> bytes:
    buffer = io.BytesIO()
    Image.fromarray(rgb).save(buffer, "JPEG", quality=quality, optimize=True, progressive=True,
                              subsampling="4:4:4" if quality >= 90 else "4:2:0", icc_profile=icc)
    return buffer.getvalue()


def encode_within(rgb: np.ndarray, quality: int, max_bytes: int | None, icc: bytes | None = None) -> tuple[bytes, int]:
    """Baja la calidad hasta entrar en max_bytes, sin pasar de MIN_QUALITY. Devuelve bytes y calidad usada."""
    data = encode(rgb, quality, icc)
    if max_bytes is None or len(data) <= max_bytes or quality <= MIN_QUALITY:
        return data, quality
    low, high = MIN_QUALITY, quality - 1
    best = encode(rgb, low, icc), low
    while low < high:
        middle = (low + high + 1) // 2
        data = encode(rgb, middle, icc)
        if len(data) <= max_bytes:
            best, low = (data, middle), middle
        else:
            high = middle - 1
    return best


def side_by_side(panels: list[tuple[str, np.ndarray]], max_height: int = 1200, columns: int = 0) -> Image.Image:
    """Mismo alto para todos: el antes se amplia para comparar el mismo encuadre."""
    columns = columns or len(panels)
    height = min(max_height, max(rgb.shape[0] for _, rgb in panels))
    images = []
    for label, rgb in panels:
        image = Image.fromarray(rgb)
        image = image.resize((max(1, round(image.width * height / image.height)), height), Image.Resampling.LANCZOS)
        size = max(14, height // 40)
        ImageDraw.Draw(image).text((size // 2, size // 2), label, fill="white", font=ImageFont.load_default(size),
                                   stroke_width=max(1, size // 10), stroke_fill="black")
        images.append(image)
    width = max(image.width for image in images)
    rows = -(-len(images) // columns)
    sheet = Image.new("RGB", (columns * width + (columns - 1) * 8, rows * height + (rows - 1) * 8), "white")
    for n, image in enumerate(images):
        sheet.paste(image, (n % columns * (width + 8), n // columns * (height + 8)))
    return sheet


def save_sheet(path: Path, panels: list[tuple[str, np.ndarray]], columns: int = 0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    side_by_side(panels, columns=columns).save(path, "JPEG", quality=90)
