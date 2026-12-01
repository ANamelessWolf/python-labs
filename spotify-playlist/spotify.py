"""
spotify.py
----------
Sincroniza playlists locales (JSON en Inputs/, mismo formato que yt-music-playlist) con tu cuenta de Spotify.

Uso:
    python spotify.py                          # menu interactivo
    python spotify.py --list                   # playlists de Inputs
    python spotify.py --list --remote          # playlists de la cuenta
    python spotify.py --sync Radiohead         # Inputs -> Spotify
    python spotify.py --sync-all
    python spotify.py --download Radiohead     # Spotify -> Inputs/Radiohead.json
    python spotify.py --copy youtube Radiohead # Inputs -> yt-music-playlist + ytmusic-sync --sync
    python spotify.py --setup-auth             # credenciales + login
"""

from spotify_app.cli import main

if __name__ == "__main__":
    main()
