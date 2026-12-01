"""Argumentos de consola y menu interactivo."""

import argparse
import sys
from pathlib import Path

from .api import SpotifyClient
from .config import ensure_credentials, load_settings
from .local import list_local_playlists, load_local_playlists, pick_playlist
from .sync import copy_to_ytmusic, download_playlist, list_remote_playlists, sync_many

COPY_TARGETS = ("youtube", "ytmusic", "yt")


def setup_auth(settings: dict) -> None:
    """Pide (o vuelve a pedir) las credenciales y abre el login de Spotify en el navegador."""
    if settings.get("client_id"):
        answer = input("Ya hay credenciales en config/settings.json. Cambiarlas? [s/N]: ").strip().lower()
        if answer in ("s", "si", "y", "yes"):
            ensure_credentials(settings, force_prompt=True)
    client = SpotifyClient(settings)
    token_file = client.auth.cache_handler.cache_path
    Path(token_file).unlink(missing_ok=True)  # fuerza un login nuevo
    print("Se abrira el navegador para iniciar sesion en Spotify...")
    me = client.me()
    print(f"\nOK: conectado como {me.get('display_name') or me.get('id')}. Token guardado en {token_file}")


def menu(settings: dict) -> None:
    client = None
    while True:
        print("\n==== Spotify Playlist Sync ====")
        print("  1. Listar playlists de Inputs")
        print("  2. Seleccionar playlist a subir")
        print("  3. Sincronizar todas las playlists")
        print("  4. Listar playlists de la cuenta")
        print("  5. Bajar playlist de la cuenta")
        print("  6. Copiar playlist a YouTube Music")
        print("  7. Salir")
        choice = input("Opcion: ").strip().lstrip("﻿")

        if choice == "7":
            return
        if choice not in ("1", "2", "3", "4", "5", "6"):
            print("Opcion invalida.")
            continue

        if choice in ("4", "5"):
            client = client or SpotifyClient(settings)
            remote = client.my_playlists()
            list_remote_playlists(client, remote)
            if choice == "5" and remote:
                download_playlist(client, settings, input("Numero o nombre de la playlist: "))
            continue

        playlists = load_local_playlists(settings)
        if choice == "1" or not playlists:
            list_local_playlists(playlists)
            continue
        if choice == "3":
            client = client or SpotifyClient(settings)
            sync_many(client, playlists, settings)
            continue

        list_local_playlists(playlists)
        selected = pick_playlist(playlists, input("Numero o nombre de la playlist: "))
        if not selected:
            print("No se encontro esa playlist.")
        elif choice == "2":
            client = client or SpotifyClient(settings)
            sync_many(client, [selected], settings)
        else:
            copy_to_ytmusic(settings, selected)


def main() -> None:
    parser = argparse.ArgumentParser(prog="spotify-pl", description="Sincroniza playlists JSON con Spotify.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--list", action="store_true", help="Lista las playlists de Inputs (con --remote: las de la cuenta)")
    group.add_argument("--sync", metavar="NOMBRE", help="Sube una playlist de Inputs a Spotify (nombre, archivo o numero)")
    group.add_argument("--sync-all", action="store_true", help="Sube todas las playlists de Inputs")
    group.add_argument("--download", metavar="NOMBRE",
                       help="Baja una playlist de la cuenta a Inputs/ (nombre, numero de --list --remote, id o URL)")
    group.add_argument("--copy", nargs=2, metavar=("DESTINO", "NOMBRE"),
                       help="Copia una playlist de Inputs a otro servicio y la sincroniza (DESTINO: youtube)")
    group.add_argument("--setup-auth", action="store_true", help="Configura credenciales e inicia sesion en Spotify")
    parser.add_argument("--remote", action="store_true", help="Con --list: lista las playlists de la cuenta")
    args = parser.parse_args()
    if args.remote and not args.list:
        parser.error("--remote solo se usa junto con --list")

    settings = load_settings()
    if args.setup_auth:
        setup_auth(settings)
    elif args.list and args.remote:
        client = SpotifyClient(settings)
        list_remote_playlists(client, client.my_playlists())
    elif args.list:
        list_local_playlists(load_local_playlists(settings))
    elif args.sync:
        selected = pick_playlist(load_local_playlists(settings), args.sync)
        if not selected:
            sys.exit(f"Error: no se encontro la playlist '{args.sync}' en Inputs/.")
        sync_many(SpotifyClient(settings), [selected], settings)
    elif args.sync_all:
        sync_many(SpotifyClient(settings), load_local_playlists(settings), settings)
    elif args.download:
        if not download_playlist(SpotifyClient(settings), settings, args.download):
            sys.exit(1)
    elif args.copy:
        target, name = args.copy
        if target.lower() not in COPY_TARGETS:
            parser.error(f"destino desconocido '{target}' (usa: youtube)")
        selected = pick_playlist(load_local_playlists(settings), name)
        if not selected:
            sys.exit(f"Error: no se encontro la playlist '{name}' en Inputs/.")
        sys.exit(copy_to_ytmusic(settings, selected))
    else:
        try:
            menu(settings)
        except (KeyboardInterrupt, EOFError):
            print()
