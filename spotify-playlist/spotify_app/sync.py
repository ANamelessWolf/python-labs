"""Operaciones contra la cuenta: sincronizar, listar, bajar y copiar a yt-music-playlist."""

import html
import re
import subprocess
from pathlib import Path

import spotipy

from .api import SpotifyClient, playlist_total
from .config import YTMUSIC_DEFAULTS, app_path
from .finder import TrackFinder, artist_names
from .local import inputs_dir, save_local_playlist

PLAYLIST_ID_RE = re.compile(r"(?:playlist[/:])([A-Za-z0-9]{22})")


# ---------------------------------------------------------------------------
# Local -> Spotify
# ---------------------------------------------------------------------------

def find_owned_playlist(client: SpotifyClient, name: str, playlist_id: str | None = None) -> dict | None:
    """Busca entre las playlists propias por id (spotifyId del JSON) y si no, por nombre."""
    owned = [p for p in client.my_playlists() if client.is_owned(p)]
    if playlist_id:
        for p in owned:
            if p.get("id") == playlist_id:
                return p
    target = name.strip().lower()
    for p in owned:
        if (p.get("name") or "").strip().lower() == target:
            return p
    return None


def sync_playlist(client: SpotifyClient, finder: TrackFinder, playlist: dict, settings: dict) -> None:
    name = playlist["name"].strip()
    print(f"\n=== {name} ({len(playlist['songs'])} canciones) ===")

    uris, missing = [], []
    for i, song in enumerate(playlist["songs"], 1):
        label = f"{song['title']} - {song['artist']}"
        try:
            track_id, info = finder.find(song)
        except Exception as e:  # errores de red puntuales no deben abortar toda la playlist
            track_id, info = None, f"error: {getattr(e, 'msg', e)}"
        if track_id:
            uris.append(f"spotify:track:{track_id}")
            print(f"  {i:>3}. OK   {label}  ->  {info}")
        else:
            missing.append(label)
            print(f"  {i:>3}. FALTA {label}  ({info})")
    finder.save_cache()

    description = playlist.get("description", "")
    public = (playlist.get("privacy") or settings.get("default_privacy", "PRIVATE")) == "PUBLIC"
    remote = find_owned_playlist(client, name, playlist.get("spotifyId"))

    if remote is None:
        print("  Creando playlist en Spotify...")
        playlist_id = client.create_playlist(name, description, public)
    else:
        playlist_id = remote["id"]
        print(f"  Playlist existente: reemplazando {playlist_total(remote) or 0} canciones...")
        if description:
            client.change_details(playlist_id, description=description)

    client.replace_items(playlist_id, uris)
    print(f"  Listo: {len(uris)} agregadas, {len(missing)} no encontradas.")
    print(f"  https://open.spotify.com/playlist/{playlist_id}")


def sync_many(client: SpotifyClient, playlists: list[dict], settings: dict) -> None:
    finder = TrackFinder(client, settings)
    for p in playlists:
        try:
            sync_playlist(client, finder, p, settings)
        except Exception as e:
            print(f"  [!] Error sincronizando '{p['name']}': {e}")


# ---------------------------------------------------------------------------
# Spotify -> local
# ---------------------------------------------------------------------------

def list_remote_playlists(client: SpotifyClient, playlists: list[dict]) -> None:
    if not playlists:
        print("No hay playlists en tu cuenta.")
        return
    print()
    for i, p in enumerate(playlists, 1):
        total = playlist_total(p)
        total = f"{total:>4} canciones" if total is not None else " " * 14
        owner = "" if client.is_owned(p) else f"  [de {(p.get('owner') or {}).get('display_name', '?')}]"
        print(f"  {i:>2}. {p.get('name', ''):<35} {total}   ({p.get('id')}){owner}")
    print()


def pick_remote_playlist(playlists: list[dict], query: str) -> dict | None:
    """Acepta el numero de --list --remote, el nombre, el id o la URL/URI de la playlist."""
    q = query.strip()
    if q.isdigit() and 1 <= int(q) <= len(playlists):
        return playlists[int(q) - 1]
    m = PLAYLIST_ID_RE.search(q)
    wanted_id = m.group(1) if m else q
    for p in playlists:
        if p.get("id") == wanted_id or q.lower() == (p.get("name") or "").strip().lower():
            return p
    return None


def download_playlist(client: SpotifyClient, settings: dict, query: str) -> Path | None:
    """Baja una playlist de la cuenta a Inputs/ con el formato local (incluye spotifyId)."""
    remote = pick_remote_playlist(client.my_playlists(), query)
    if not remote:
        print(f"No se encontro la playlist '{query}' en tu cuenta. Usa --list --remote.")
        return None
    try:
        tracks = client.playlist_tracks(remote["id"])
    except spotipy.SpotifyException as e:
        if e.http_status == 403:
            print("Spotify solo permite leer las canciones de playlists propias o colaborativas "
                  "(apps en Development Mode).")
            return None
        raise

    songs = []
    for t in tracks:
        song = {"title": t.get("name") or "", "artist": artist_names(t) or "Desconocido"}
        album = (t.get("album") or {}).get("name")
        if album:
            song["album"] = album
        if t.get("id"):  # los archivos locales de Spotify no tienen id
            song["spotifyId"] = t["id"]
        if song["title"]:
            songs.append(song)

    data = {"name": remote.get("name") or query, "spotifyId": remote["id"]}
    if remote.get("description"):
        data["description"] = html.unescape(remote["description"])
    data["privacy"] = "PUBLIC" if remote.get("public") else "PRIVATE"
    data["songs"] = songs
    print(f"'{data['name']}': {len(songs)} canciones.")
    return save_local_playlist(settings, data)


# ---------------------------------------------------------------------------
# Spotify -> YouTube Music
# ---------------------------------------------------------------------------

def copy_to_ytmusic(settings: dict, playlist: dict) -> int:
    """Copia el JSON a Inputs/ de yt-music-playlist y ejecuta 'ytmusic-sync --sync <name>'."""
    target = {**YTMUSIC_DEFAULTS, **(settings.get("ytmusic") or {})}
    src = inputs_dir(settings) / playlist["_file"]
    dest_dir = app_path(target["inputs_dir"])
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / playlist["_file"]
    dest.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"Copiado: {src} -> {dest}")

    command = app_path(target["command"])
    if not command.exists():
        print(f"[!] No existe {command}: ajusta ytmusic.command en config/settings.json y ejecuta 'ytmusic-sync --sync'.")
        return 1
    print(f"Ejecutando: {command.name} --sync \"{playlist['name']}\"\n", flush=True)
    return subprocess.run([str(command), "--sync", playlist["name"]]).returncode
