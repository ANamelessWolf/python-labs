"""Playlists locales en Inputs/ (mismo formato JSON que yt-music-playlist)."""

import json
import re
from pathlib import Path

from .config import app_path

PRIVACY_VALUES = ("PRIVATE", "UNLISTED", "PUBLIC")
INVALID_FILENAME_CHARS = r'[<>:"/\\|?*]'


def inputs_dir(settings: dict) -> Path:
    path = app_path(settings.get("inputs_dir", "Inputs"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_local_playlists(settings: dict) -> list[dict]:
    playlists = []
    for file in sorted(inputs_dir(settings).glob("*.json")):
        try:
            with open(file, encoding="utf-8") as f:
                data = json.load(f)
        except json.JSONDecodeError as e:
            print(f"[!] {file.name}: JSON invalido ({e}), se omite.")
            continue
        errors = validate_playlist(data)
        if errors:
            print(f"[!] {file.name}: " + "; ".join(errors) + " -> se omite.")
            continue
        data["_file"] = file.name
        playlists.append(data)
    return playlists


def validate_playlist(data: dict) -> list[str]:
    errors = []
    if not isinstance(data, dict):
        return ["la raiz debe ser un objeto"]
    if not str(data.get("name", "")).strip():
        errors.append("falta 'name'")
    if data.get("privacy") and data["privacy"] not in PRIVACY_VALUES:
        errors.append(f"'privacy' debe ser uno de {PRIVACY_VALUES}")
    songs = data.get("songs")
    if not isinstance(songs, list):
        errors.append("'songs' debe ser una lista")
        return errors
    for i, s in enumerate(songs, 1):
        if not str(s.get("title", "")).strip() or not str(s.get("artist", "")).strip():
            errors.append(f"cancion #{i} requiere 'title' y 'artist'")
    return errors


def list_local_playlists(playlists: list[dict]) -> None:
    if not playlists:
        print("No hay playlists en Inputs/. Usa Assets/playlist.example.json como plantilla.")
        return
    print()
    for i, p in enumerate(playlists, 1):
        print(f"  {i:>2}. {p['name']:<35} {len(p['songs']):>4} canciones   ({p['_file']})")
    print()


def pick_playlist(playlists: list[dict], query: str) -> dict | None:
    """Acepta el numero de la lista, el nombre de la playlist o el nombre del archivo."""
    q = query.strip().lower()
    if q.isdigit() and 1 <= int(q) <= len(playlists):
        return playlists[int(q) - 1]
    for p in playlists:
        if q in (p["name"].strip().lower(), p["_file"].lower(), Path(p["_file"]).stem.lower()):
            return p
    return None


def safe_filename(name: str) -> str:
    return re.sub(INVALID_FILENAME_CHARS, "_", name).strip().rstrip(".") or "playlist"


def save_local_playlist(settings: dict, data: dict) -> Path:
    """Guarda en Inputs/. Si ya hay un archivo con una playlist del mismo nombre, lo sobrescribe."""
    target = inputs_dir(settings) / (safe_filename(data["name"]) + ".json")
    for p in load_local_playlists(settings):
        if p["name"].strip().lower() == data["name"].strip().lower():
            target = target.parent / p["_file"]
            break
    existed = target.exists()
    target.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{'Sobrescrito' if existed else 'Creado'}: {target}")
    return target
