"""metadata.json de facebook-tagged: cruce por archivo y, si no, por el fbid del nombre."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..errors import ConfigError

FBID_IN_NAME = re.compile(r"(?:^|_)(\d{5,})$")


def read_records(path: Path) -> list[dict]:
    try:
        # parse_int=str: un fbid sin comillas no pierde digitos ni cambia de tipo
        data = json.loads(path.read_text(encoding="utf-8-sig"), parse_int=str)
    except (OSError, ValueError) as exc:
        raise ConfigError(f"No se pudo leer {path}: {exc}") from exc
    if isinstance(data, dict):
        lists = [v for v in data.values() if isinstance(v, list)]
        data = lists[0] if len(lists) == 1 else list(data.values())
    if not isinstance(data, list) or not all(isinstance(r, dict) and (r.get("fbid") or r.get("archivo")) for r in data):
        raise ConfigError(f"{path} no es una lista de fotos con 'fbid' y 'archivo'.")
    return data


class FacebookMode:
    def __init__(self, metadata: Path):
        self.records = read_records(metadata)
        self.by_file = {r["archivo"].lower(): r for r in self.records if r.get("archivo")}
        self.by_fbid = {str(r["fbid"]): r for r in self.records if r.get("fbid")}

    def find(self, source: Path) -> dict | None:
        record = self.by_file.get(source.name.lower())
        if record is None and (match := FBID_IN_NAME.search(source.stem)):
            record = self.by_fbid.get(match[1])
        return record

    def unused(self, sources: list[Path]) -> list[str]:
        used = {id(self.find(source)) for source in sources}
        return [r.get("archivo") or str(r["fbid"]) for r in self.records if id(r) not in used]
