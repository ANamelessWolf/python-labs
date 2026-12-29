"""Plan y proceso de una foto."""
from __future__ import annotations

import os
from collections import Counter
from dataclasses import dataclass, field

import cv2
import numpy as np

from . import export, metadata
from .analyze import Analysis, analyze, needs
from .files import Job, Photo
from .models import CATALOG
from .settings import Settings

# Si recomprimir no ahorra al menos esto, se deja el JPG original
MIN_SAVING = 0.10
# Pasos que redibujan: deforman las caras con pocos pixeles o borrosas
REDRAWS = ("deblur", "upscale")
# Piel mas oscura (L*) o mas verde que esto: la foto necesita el paso night
DARK_SKIN = 54
GREEN_SKIN = 1.2


@dataclass
class Plan:
    analysis: Analysis
    steps: dict[str, str]              # paso -> motivo
    faces: list = field(default_factory=list)
    face_note: str = ""
    skin: list = field(default_factory=list)      # puntos de las caras que guian el paso night
    guarded: list = field(default_factory=list)   # caras donde los pasos de REDRAWS actuan menos

    @property
    def usable_faces(self) -> list:
        return [f for f in self.faces if f.skip is None]


@dataclass
class Result:
    steps: dict[str, str]
    processing: str
    quality: int | None                # None: bytes originales
    size: tuple[int, int]
    kb: int
    warnings: list[str]


def required_models(settings: Settings) -> list[str]:
    keys = []
    for step in settings.step_list():
        if step == "face":
            keys += [settings.face_model, "detect", "parse"]
        elif step == "night":
            keys.append("detect")
        elif step not in ("light", "finish"):
            keys.append(step)
            if step == "denoise" and settings.detail:
                keys.append("jpeg")
            if step in REDRAWS and settings.protect_face:
                keys.append("detect")
    return list(dict.fromkeys(keys))


def make_plan(photo: Photo, settings: Settings, engine) -> Plan:
    analysis = analyze(photo.rgb, photo.tables)
    plan = Plan(analysis, {})
    found = None
    for step in settings.step_list():
        if step == "face":
            from .steps import face
            if found is None:
                found = face.detect(engine, photo.rgb, settings.min_face, settings.force, settings.protect_face)
            plan.faces = [f for f in found if f.score >= face.CONFIDENCE]
            skipped = Counter(f.skip for f in plan.faces if f.skip)
            plan.face_note = ", ".join(f"{n} {reason}" for reason, n in skipped.items())
            if plan.usable_faces:
                plan.steps[step] = f"{len(plan.usable_faces)} de {len(plan.faces)}"
            continue
        if step == "night":
            from .steps import face, night
            found = face.detect(engine, photo.rgb, settings.min_face, settings.force, settings.protect_face)
            plan.skin = [f.points for f in found if f.score >= 0.8 and f.size >= 20]
            measured = night.measure(photo.rgb, plan.skin)
            if measured is None:
                reason = needs("light", analysis, settings.min_side)
            else:
                light, green = measured
                reason = f"piel oscura {light:.0f}" if light < DARK_SKIN else \
                    f"tinte verde {green:.2f}" if green > GREEN_SKIN else None
            if reason or settings.force:
                if "denoise" in settings.step_list():
                    # El ruido que hoy no se nota se ve al aclarar
                    plan.steps.setdefault("denoise", "antes de aclarar")
                plan.steps[step] = reason or "forzado"
            continue
        if step == "finish":
            # Junto con night, solo acaba las fotos que night cambio
            if "night" not in settings.step_list() or "night" in plan.steps:
                if found is None:
                    from .steps import face
                    found = face.detect(engine, photo.rgb, settings.min_face, settings.force, settings.protect_face)
                    plan.skin = [f.points for f in found if f.score >= 0.8 and f.size >= 20]
                plan.steps[step] = f"color {settings.color:g}, grano {settings.grain:g}"
            continue
        reason = needs(step, analysis, settings.min_side)
        if step == "upscale":
            # --force no escala fotos que ya son grandes; --scale 2 si
            reason = "--scale 2" if settings.scale == "2" else reason
        elif reason is None and settings.force:
            reason = "forzado"
        if reason:
            plan.steps[step] = reason
    if settings.protect_face and any(step in plan.steps for step in REDRAWS):
        from .steps import face
        if found is None:
            found = face.detect(engine, photo.rgb, settings.min_face, settings.force, settings.protect_face)
        plan.guarded = [f for f in found if face.trust(f, settings.protect_face) < 1]
    return plan


def describe(plan: Plan, settings: Settings) -> str:
    parts = []
    for step in plan.steps:
        if step == "light":
            parts.append("luz (CLAHE + gamma)")
        elif step == "night":
            parts.append("noche (velo, tinte y curva)")
        elif step == "finish":
            parts.append(f"acabado (color {settings.color:g}, grano {settings.grain:g})")
        elif step == "face":
            fidelity = f"fidelidad {settings.fidelity:g}, " if settings.face_model == "codeformer" else ""
            parts.append(f"{CATALOG[settings.face_model].label} ({fidelity}fuerza {settings.face_strength:g}, "
                         f"textura {settings.texture:g})")
        else:
            parts.append(f"{CATALOG[step].label} ({settings.strength:g})")
    return "; ".join(parts) or "sin cambios en la imagen"


def edit(photo: Photo, plan: Plan, settings: Settings, engine) -> np.ndarray:
    """Aplica los pasos del plan. Devuelve RGB uint8."""
    if not plan.steps:
        return photo.rgb
    rgb = photo.rgb.astype(np.float32) / 255
    for step in plan.steps:
        if step in ("jpeg", "denoise", "deblur"):
            from .steps import restore
            amount = settings.strength
            if step in REDRAWS and plan.guarded:
                from .steps import face
                amount = amount * face.guard(rgb.shape[:2], plan.guarded, settings.protect_face)
            detail = settings.detail if step == "denoise" else 0
            rgb = restore.apply(engine, step, rgb, amount, detail)
        elif step == "light":
            from .steps import light
            rgb = light.apply(np.clip(rgb, 0, 1))
        elif step == "night":
            from .steps import night
            rgb = night.apply(np.clip(rgb, 0, 1), plan.skin)
        elif step == "upscale":
            from .steps import upscale
            amount = settings.strength * (1 - settings.detail)
            if plan.guarded:
                from .steps import face
                height, width = rgb.shape[:2]
                amount = amount * face.guard((height * 2, width * 2), plan.guarded, settings.protect_face, 2)
            rgb = upscale.apply(engine, np.clip(rgb, 0, 1), amount)
        elif step == "face":
            from .steps import face
            rgb = face.apply(engine, np.clip(rgb, 0, 1), plan.usable_faces, rgb.shape[1] / photo.rgb.shape[1],
                             settings.face_model, settings.fidelity, settings.face_strength, settings.texture)
        elif step == "finish":
            from .steps import finish
            scale = rgb.shape[1] / photo.rgb.shape[1]
            rgb = finish.apply(np.clip(rgb, 0, 1).astype(np.float32), [p * scale for p in plan.skin], settings.color,
                               settings.grain)
    if plan.analysis.gray:
        # Los modelos pueden teñir una foto en blanco y negro
        rgb = np.repeat(cv2.cvtColor(rgb.astype(np.float32), cv2.COLOR_RGB2GRAY)[..., None], 3, axis=2)
    return (np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8)


def write(job: Job, photo: Photo, plan: Plan, rgb: np.ndarray, settings: Settings, record: dict | None,
          exiftool: metadata.ExifTool) -> Result:
    """Escribe JPG y metadatos en un temporal y lo renombra: una salida con su nombre final siempre esta completa."""
    limit = settings.max_size_kb * 1024 if settings.max_size_kb else None
    data, quality = export.encode_within(rgb, settings.quality, limit, photo.icc)
    warnings = []
    reused = False
    if not plan.steps and photo.reusable:
        original = job.source.read_bytes()
        fits = limit is None or len(original) <= limit
        if fits and len(data) > len(original) * (1 - MIN_SAVING):
            data, quality, reused = original, None, True

    processing = describe(plan, settings)
    job.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = job.output.with_name(f".{job.output.stem}.tmp.jpg")
    try:
        def save():
            temporary.write_bytes(data)
            exiftool.run(metadata.build_args(job.source, temporary, reused, settings, record, processing,
                                             photo.icc is not None))
            return temporary.stat().st_size

        size = save()
        if limit and size > limit and (reused or quality > export.MIN_QUALITY):
            # Los metadatos tambien pesan: se repite descontando lo que ocuparon
            start = settings.quality if reused else quality
            data, quality = export.encode_within(rgb, start, limit - (size - len(data)) - 1024, photo.icc)
            reused = False
            size = save()
        if limit and size > limit:
            warnings.append(f"no cabe en {settings.max_size_kb} KB ni con calidad {quality}")
        os.replace(temporary, job.output)
    finally:
        temporary.unlink(missing_ok=True)
    if settings.set_file_dates:
        exiftool.run(metadata.file_date_args(job.output))
    return Result(plan.steps, processing, quality, (rgb.shape[1], rgb.shape[0]),
                  round(job.output.stat().st_size / 1024), warnings)
