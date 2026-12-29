"""Sin metadatos externos: solo se conservan los de la foto."""
from __future__ import annotations

from pathlib import Path


class GenericMode:
    def find(self, source: Path) -> dict | None:
        return None

    def unused(self, sources: list[Path]) -> list[str]:
        return []
