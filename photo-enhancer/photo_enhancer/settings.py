"""Opciones de una corrida y casos de edicion predefinidos."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .errors import ConfigError

STEPS = ("jpeg", "denoise", "deblur", "light", "night", "upscale", "face", "finish")  # en orden de aplicacion
AUTO = tuple(s for s in STEPS if s not in ("night", "finish"))  # cambian el ambiente de la foto: solo si se piden


@dataclass(frozen=True)
class Settings:
    mode: str = "generic"
    metadata: Path | None = None
    steps: str = "auto"
    force: bool = False
    face_model: str = "codeformer"
    fidelity: float = 0.8
    face_strength: float = 0.5
    texture: float = 0.3
    min_face: int = 64
    protect_face: int = 100
    strength: float = 0.8
    detail: float = 0.0
    color: float = 1.4
    grain: float = 1.2
    scale: str = "auto"
    min_side: int = 1500
    max_side: int = 0
    quality: int = 90
    max_size_kb: int | None = None
    tz: str = "-06:00"
    set_file_dates: bool = False
    no_people: bool = False
    author: str | None = None
    copyright: str | None = None
    tile: int = 512
    device: str = "cuda"

    def step_list(self) -> tuple[str, ...]:
        if self.steps == "none":
            return ()
        names = AUTO if self.steps == "auto" else [s.strip() for s in self.steps.split(",") if s.strip()]
        unknown = [s for s in names if s not in STEPS]
        if unknown or not names:
            raise ConfigError(f"--steps no válido: {', '.join(unknown) or 'vacío'}. Usa auto, none o: {','.join(STEPS)}")
        skip = {"face"} if self.face_model == "none" else set()
        if self.scale == "1":
            skip.add("upscale")
        return tuple(s for s in STEPS if s in names and s not in skip)

    def signature(self) -> str:
        """Identifica los ajustes que cambian el resultado, para avisar si una salida se hizo con otros."""
        data = {k: str(v) for k, v in asdict(self).items() if k not in ("tile", "device", "metadata")}
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:12]


DEFAULTS = {f.name: f.default for f in fields(Settings)}


@dataclass(frozen=True)
class Case:
    help: str
    options: dict


CASES = {
    "faces": Case("Retratos: limpia el JPG y restaura caras", {"steps": "jpeg,face"}),
    "faces-soft": Case("Caras conservadoras: máxima fidelidad y más textura",
                       {"steps": "face", "fidelity": 0.9, "face_strength": 0.35, "texture": 0.5}),
    "old": Case("Fotos viejas o escaneadas: ruido, luz, escalado y caras",
                {"steps": "jpeg,denoise,light,upscale,face", "fidelity": 0.9, "face_strength": 0.4, "texture": 0.4}),
    "dark": Case("Fotos oscuras: quita ruido y sube la luz", {"steps": "denoise,light"}),
    "night": Case("Noche o fiesta con flash débil: quita velo, tinte y ruido, y da luz según la piel",
                  {"steps": "denoise,night,upscale,face,finish", "max_side": 1600, "fidelity": 1.0, "strength": 0.9,
                   "detail": 0.4}),
    "blurry": Case("Fotos movidas: desenfoque por movimiento", {"steps": "deblur"}),
    "compressed": Case("Artefactos de compresión JPG", {"steps": "jpeg"}),
    "upscale": Case("Solo escalar x2 las que no llegan a --min-side", {"steps": "upscale"}),
    "optimize": Case("Sin IA: optimiza el JPG y escribe metadatos", {"steps": "none"}),
    "facebook": Case("Todo automático, con el metadata.json de facebook-tagged", {"mode": "facebook"}),
    "share": Case("Para compartir: automático, sin nombres, descripción, URL ni GPS", {"no_people": True}),
}
