"""
Cliente de la Spotify Web API.

spotipy se usa solo para el login (OAuth + token en cache) y para las peticiones HTTP.
Los endpoints se llaman directo porque spotipy 2.25 todavia usa rutas que Spotify elimino
en febrero de 2026 para apps en Development Mode (/playlists/{id}/tracks, /users/{id}/playlists):
https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide
"""

import sys

import spotipy
from spotipy.cache_handler import CacheFileHandler
from spotipy.oauth2 import SpotifyOAuth

from .config import app_path, ensure_credentials

SCOPES = ("playlist-read-private playlist-read-collaborative playlist-modify-private playlist-modify-public "
          "user-library-read")
PAGE_SIZE = 50
ITEMS_BATCH = 100   # maximo de uris por peticion al agregar / reemplazar
SEARCH_LIMIT = 10   # maximo de /search en Development Mode


class SpotifyClient:
    def __init__(self, settings: dict):
        ensure_credentials(settings)
        cache = app_path(settings.get("token_cache", "cache/token_cache.json"))
        cache.parent.mkdir(parents=True, exist_ok=True)
        self.auth = SpotifyOAuth(
            client_id=settings["client_id"],
            client_secret=settings["client_secret"],
            redirect_uri=settings.get("redirect_uri", "http://127.0.0.1:8888/callback"),
            scope=SCOPES,
            cache_handler=CacheFileHandler(cache_path=str(cache)),
            open_browser=True,
        )
        self.sp = spotipy.Spotify(auth_manager=self.auth, requests_timeout=20)
        self.market = settings.get("market") or None
        self._me = None

    # -- usuario ---------------------------------------------------------------

    def me(self) -> dict:
        if self._me is None:
            try:
                self._me = self.sp._get("me")
            except spotipy.SpotifyOauthError as e:
                sys.exit(f"Error de autenticacion con Spotify: {e}\nRevisa client_id/client_secret/redirect_uri "
                         "en config/settings.json o ejecuta --setup-auth.")
        return self._me

    # -- playlists -------------------------------------------------------------

    def _paged(self, url: str, args: dict | None = None) -> list[dict]:
        items, page = [], self.sp._get(url, args=args)
        while page:
            items.extend(page.get("items") or [])
            page = self.sp._get(page["next"]) if page.get("next") else None
        return items

    def my_playlists(self) -> list[dict]:
        """Playlists de la biblioteca del usuario (propias y seguidas)."""
        self.me()
        return [p for p in self._paged("me/playlists", {"limit": PAGE_SIZE}) if p]

    def is_owned(self, playlist: dict) -> bool:
        return (playlist.get("owner") or {}).get("id") == self.me().get("id")

    def playlist(self, playlist_id: str) -> dict:
        return self.sp._get(f"playlists/{playlist_id}")

    def playlist_tracks(self, playlist_id: str) -> list[dict]:
        """Tracks de una playlist (solo propias o colaborativas en Development Mode)."""
        tracks = []
        for entry in self._paged(f"playlists/{playlist_id}/items", {"limit": PAGE_SIZE}):
            track = entry.get("item") or entry.get("track")  # 'track' se renombro a 'item' en 2026
            if track and track.get("type", "track") == "track":
                tracks.append(track)
        return tracks

    def saved_tracks(self) -> list[dict]:
        """'Canciones que te gustan' (biblioteca del usuario)."""
        return [e["track"] for e in self._paged("me/tracks", {"limit": PAGE_SIZE})
                if e.get("track") and e["track"].get("type", "track") == "track"]

    def create_playlist(self, name: str, description: str, public: bool) -> str:
        res = self.sp._post("me/playlists", payload={"name": name, "description": description, "public": public})
        return res["id"]

    def change_details(self, playlist_id: str, **fields) -> None:
        self.sp._put(f"playlists/{playlist_id}", payload=fields)

    def replace_items(self, playlist_id: str, uris: list[str]) -> None:
        """Reemplaza todo el contenido: PUT con las primeras 100 y POST con el resto."""
        self.sp._put(f"playlists/{playlist_id}/items", payload={"uris": uris[:ITEMS_BATCH]})
        for i in range(ITEMS_BATCH, len(uris), ITEMS_BATCH):
            self.sp._post(f"playlists/{playlist_id}/items", payload={"uris": uris[i:i + ITEMS_BATCH]})

    # -- busqueda --------------------------------------------------------------

    def search_tracks(self, query: str) -> list[dict]:
        args = {"q": query, "type": "track", "limit": SEARCH_LIMIT}
        if self.market:
            args["market"] = self.market
        res = self.sp._get("search", args=args)
        return [t for t in (res.get("tracks") or {}).get("items") or [] if t and t.get("id")]


def playlist_total(playlist: dict) -> int | None:
    """Numero de canciones de un objeto playlist simplificado ('tracks' se renombro a 'items')."""
    for key in ("items", "tracks"):
        value = playlist.get(key)
        if isinstance(value, dict) and value.get("total") is not None:
            return value["total"]
    return None
