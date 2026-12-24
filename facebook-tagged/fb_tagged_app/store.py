"""Archivos de progreso (state.json) y de datos (metadata.json)."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path


class StoreError(Exception):
    """El archivo existe pero no se puede leer: no se toca para no perder el progreso."""


def _load(path: Path, kind: type):
    if not path.exists():
        return kind()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise StoreError(f"No se pudo leer {path}: {exc}") from exc
    if not isinstance(data, kind):
        raise StoreError(f"{path} no tiene el formato esperado")
    return data


def _save(path: Path, data) -> None:
    """Escribe en un temporal y lo renombra: un corte a la mitad nunca deja el JSON a medias."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    for attempt in range(5):
        try:
            os.replace(temp, path)
            return
        except PermissionError:  # Windows: otro programa (editor, antivirus) lo tiene abierto un momento
            if attempt == 4:
                raise
            time.sleep(0.5)


class State:
    """Fotos hechas y fallidas. Las fallidas se reintentan en la siguiente ejecucion."""

    def __init__(self, path: Path):
        self.path = path
        data = _load(path, dict)
        self.done: dict[str, dict] = data.get("hechos", {})
        self.failed: dict[str, dict] = data.get("fallidos", {})

    def save(self) -> None:
        _save(self.path, {"hechos": self.done, "fallidos": self.failed})

    def pending(self, fbids: list[str]) -> list[str]:
        """Las que faltan; las que ya fallaron van al final para que no frenen a las nuevas."""
        return sorted((fbid for fbid in fbids if fbid not in self.done), key=lambda fbid: fbid in self.failed)

    def mark_done(self, fbid: str, archivo: str) -> None:
        self.done[fbid] = {"archivo": archivo, "metadatos_escritos": False}
        self.failed.pop(fbid, None)
        self.save()

    def mark_failed(self, fbid: str, error: str) -> None:
        self.failed[fbid] = {"error": error, "en": datetime.now().isoformat(timespec="seconds")}
        self.save()

    def mark_metadata_written(self, fbid: str) -> None:
        self.done[fbid]["metadatos_escritos"] = True
        self.save()


class Metadata:
    """Lista de registros de metadata.json, uno por fbid."""

    def __init__(self, path: Path):
        self.path = path
        self.records: dict[str, dict] = {record["fbid"]: record for record in _load(path, list)}

    def put(self, record: dict) -> None:
        self.records[record["fbid"]] = record
        _save(self.path, list(self.records.values()))


def find_existing(out: Path, fbid: str) -> Path | None:
    """Archivo ya descargado de esa foto, con cualquier fecha en el nombre."""
    return next(iter(sorted(out.glob(f"*_{fbid}.jpg"))), None)
