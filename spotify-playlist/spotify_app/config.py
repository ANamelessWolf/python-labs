"""Configuracion: config/settings.json (se crea desde settings.example.json) y credenciales."""

import json
import os
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
SETTINGS_FILE = APP_DIR / "config" / "settings.json"
SETTINGS_EXAMPLE = APP_DIR / "config" / "settings.example.json"
# Misma app de Spotify que spotify-analysis: si existe su .env se toman de ahi las credenciales.
ANALYSIS_ENV = APP_DIR.parent / "spotify-analysis" / ".env"

YTMUSIC_DEFAULTS = {"inputs_dir": "../yt-music-playlist/Inputs", "command": "../yt-music-playlist/ytmusic-sync.bat"}


def load_settings() -> dict:
    if not SETTINGS_FILE.exists():
        SETTINGS_FILE.write_text(SETTINGS_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"Se creo config/{SETTINGS_FILE.name} a partir de {SETTINGS_EXAMPLE.name}.")
    with open(SETTINGS_FILE, encoding="utf-8") as f:
        return json.load(f)


def save_settings(settings: dict) -> None:
    SETTINGS_FILE.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def app_path(value: str) -> Path:
    """Rutas relativas en settings.json se resuelven respecto a la carpeta de la app."""
    p = Path(value)
    return p if p.is_absolute() else APP_DIR / p


def read_env_file(file: Path) -> dict:
    values = {}
    for line in file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def ensure_credentials(settings: dict, force_prompt: bool = False) -> None:
    """Completa client_id / client_secret: settings.json > variables SPOTIPY_* > spotify-analysis/.env > consola."""
    if not force_prompt and settings.get("client_id") and settings.get("client_secret"):
        return

    found, source = {}, ""
    if not force_prompt:
        if os.getenv("SPOTIPY_CLIENT_ID") and os.getenv("SPOTIPY_CLIENT_SECRET"):
            found, source = dict(os.environ), "las variables de entorno SPOTIPY_*"
        elif ANALYSIS_ENV.exists():
            found, source = read_env_file(ANALYSIS_ENV), "spotify-analysis/.env"

    if found.get("SPOTIPY_CLIENT_ID") and found.get("SPOTIPY_CLIENT_SECRET"):
        settings["client_id"] = found["SPOTIPY_CLIENT_ID"]
        settings["client_secret"] = found["SPOTIPY_CLIENT_SECRET"]
        if found.get("SPOTIPY_REDIRECT_URI"):
            settings["redirect_uri"] = found["SPOTIPY_REDIRECT_URI"]
        print(f"Credenciales de Spotify tomadas de {source}.")
    else:
        print("Faltan las credenciales de tu app de Spotify (https://developer.spotify.com/dashboard).")
        print(f"La app debe tener registrado el Redirect URI: {settings.get('redirect_uri')}")
        client_id = input("Client ID: ").strip()
        client_secret = input("Client Secret: ").strip()
        if not client_id or not client_secret:
            sys.exit("Error: se requieren Client ID y Client Secret.")
        settings["client_id"], settings["client_secret"] = client_id, client_secret
    save_settings(settings)
    print(f"Guardadas en config/{SETTINGS_FILE.name}.")
