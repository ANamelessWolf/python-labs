"""Pais de -c/--country: acepta el codigo ISO (MX) o el nombre en ingles o español (Mexico, México, Estados Unidos).

La lista de paises sale de /search/countries de la API y se guarda en cache/countries.json (no caduca)."""
import json
from pathlib import Path

from .api import Client, SetlistFMError, normalize

LANGUAGES = ("en", "es")


def load(client: Client, path: Path) -> dict[str, list[str]]:
    """{'MX': ['Mexico', 'México'], ...}: de la cache, o de la API la primera vez."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    names: dict[str, list[str]] = {}
    for language in LANGUAGES:
        for country in client.countries(language):
            names.setdefault(country["code"], [])
            if country["name"] not in names[country["code"]]:
                names[country["code"]].append(country["name"])
    if names:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(names, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return names


def resolve(client: Client, path: Path, text: str) -> tuple[str, str]:
    """'mexico' -> ('MX', 'Mexico'). Busca por codigo, nombre exacto y, si no, por nombre que contiene el texto
    (solo si hay uno)."""
    names = load(client, path)
    key = normalize(text)
    if len(key) == 2 and key.upper() in names:
        code = key.upper()
        return code, names[code][0]
    exact = [code for code, ns in names.items() if any(normalize(n) == key for n in ns)]
    partial = exact or [code for code, ns in names.items() if any(key in normalize(n) for n in ns)]
    if len(partial) == 1:
        return partial[0], names[partial[0]][0]
    if not partial:
        raise SetlistFMError(f"País desconocido '{text}': usa el nombre (Mexico, México) o el código ISO (MX).")
    options = ", ".join(f"{names[c][0]} ({c})" for c in sorted(partial)[:10])
    raise SetlistFMError(f"'{text}' coincide con varios países: {options}. Sé más específico o usa el código.")
