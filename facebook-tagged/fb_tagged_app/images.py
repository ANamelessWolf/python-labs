"""Validacion y conversion a JPG de los bytes descargados."""
from __future__ import annotations

import io

from PIL import Image


def to_jpeg(data: bytes) -> bytes:
    """Los JPG se devuelven intactos; PNG, WebP, etc. se convierten. ValueError si no es una imagen."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            if image.format == "JPEG":
                return data
            if image.has_transparency_data:
                rgba = image.convert("RGBA")
                rgb = Image.new("RGB", image.size, "white")
                rgb.paste(rgba, mask=rgba.getchannel("A"))
            else:
                rgb = image.convert("RGB")
            buffer = io.BytesIO()
            rgb.save(buffer, "JPEG", quality=95, subsampling=0)
            return buffer.getvalue()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError(f"lo descargado no es una imagen válida ({exc})") from exc
