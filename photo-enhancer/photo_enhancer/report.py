"""report.json: que se le hizo a cada foto. Se acumula entre corridas."""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path


class Report:
    def __init__(self, path: Path):
        self.path = path
        self.photos: dict[str, dict] = {}
        try:
            self.photos = json.loads(path.read_text(encoding="utf-8"))["photos"]
        except (OSError, ValueError, KeyError, TypeError):
            pass  # primera corrida, o reporte dañado: se rehace

    def signature(self, key: str) -> str | None:
        return self.photos.get(key, {}).get("settings")

    def add(self, key: str, **data) -> None:
        self.photos[key] = data

    def save(self, summary: dict, settings: dict) -> None:
        data = {"updated": datetime.now().astimezone().isoformat(timespec="seconds"),
                "lastRun": {"summary": summary, "settings": settings},
                "photos": dict(sorted(self.photos.items()))}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        os.replace(temporary, self.path)
