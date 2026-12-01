"""Busqueda de canciones en el catalogo de Spotify a partir de titulo + artista + album."""

import difflib
import json
import re
import unicodedata

from .api import SpotifyClient
from .config import APP_DIR

CACHE_FILE = APP_DIR / "cache" / "search_cache.json"
ARTIST_SEPARATORS = r",|&|\bfeat\.?|\bft\.?|\bx\b|\bwith\b"


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    text = text.lower()
    text = re.sub(r"[\(\[].*?[\)\]]", " ", text)  # (Remastered), [Live]...
    text = re.sub(r"\s+-\s+.*$", " ", text)       # "Song - 2011 Remaster"
    text = re.sub(r"\b(official|video|audio|lyrics?|remaster(ed)?|hd|hq|4k)\b", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def similarity(a: str, b: str) -> float:
    a, b = normalize(a), normalize(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.9
    return difflib.SequenceMatcher(None, a, b).ratio()


def split_artists(artist: str) -> list[str]:
    """'A, B feat. C' -> ['A', 'B', 'C'] (los JSON bajados de YT Music juntan artistas con ', ')."""
    return [a.strip() for a in re.split(ARTIST_SEPARATORS, artist, flags=re.IGNORECASE) if a.strip()]


def artist_names(track: dict) -> str:
    return ", ".join(a.get("name", "") for a in track.get("artists") or [] if a.get("name"))


def artist_matches(track: dict, artist: str) -> bool:
    names = normalize(artist_names(track))
    wanted = [normalize(a) for a in split_artists(artist)] or [normalize(artist)]
    return any(w and (w in names or similarity(w, names) >= 0.7) for w in wanted)


def describe(track: dict) -> str:
    album = (track.get("album") or {}).get("name")
    return f"{track.get('name')} - {artist_names(track)}" + (f" ({album})" if album else "")


def quoted(value: str) -> str:
    return value.replace('"', " ").strip()


class TrackFinder:
    def __init__(self, client: SpotifyClient, settings: dict):
        self.client = client
        self.min_sim = float(settings.get("min_title_similarity", 0.6))
        self.use_cache = bool(settings.get("use_search_cache", True))
        self.cache = {}
        if self.use_cache and CACHE_FILE.exists():
            try:
                self.cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self.cache = {}

    def save_cache(self) -> None:
        if self.use_cache:
            CACHE_FILE.parent.mkdir(exist_ok=True)
            CACHE_FILE.write_text(json.dumps(self.cache, indent=2, ensure_ascii=False), encoding="utf-8")

    def find(self, song: dict) -> tuple[str | None, str]:
        """Devuelve (track id, descripcion del resultado)."""
        if song.get("spotifyId"):
            return song["spotifyId"], "spotifyId definido en el JSON"

        title, artist, album = song["title"].strip(), song["artist"].strip(), (song.get("album") or "").strip()
        key = f"{normalize(title)}|{normalize(artist)}|{normalize(album)}"
        if key in self.cache:
            hit = self.cache[key]
            return hit["id"], hit["label"] + " (cache)"

        track_id, label = self._search(title, artist, album)
        if track_id:
            self.cache[key] = {"id": track_id, "label": label}
        return track_id, label

    def _search(self, title: str, artist: str, album: str) -> tuple[str | None, str]:
        main_artist = (split_artists(artist) or [artist])[0]
        t, a, al = quoted(title), quoted(main_artist), quoted(album)
        queries = [f'track:"{t}" artist:"{a}" album:"{al}"'] if album else []
        queries += [f'track:"{t}" artist:"{a}"', f"{t} {a}"]
        for query in queries:
            best = self._best(self.client.search_tracks(query), title, artist, album)
            if best:
                return best["id"], describe(best)
        return None, "no encontrada"

    def _best(self, results: list[dict], title: str, artist: str, album: str) -> dict | None:
        best, best_score = None, 0.0
        for r in results:
            if not artist_matches(r, artist):
                continue
            title_sim = similarity(r.get("name", ""), title)
            if title_sim < self.min_sim:
                continue
            score = title_sim
            # Desempate: titulo literal igual (evita "Creep - Acoustic" si se pidio "Creep")
            if r.get("name", "").strip().lower() == title.lower():
                score += 0.1
            if album:
                result_album = (r.get("album") or {}).get("name", "")
                if normalize(result_album) == normalize(album):
                    score += 0.5
                elif similarity(result_album, album) >= 0.8:
                    score += 0.3
            if score > best_score:
                best, best_score = r, score
        return best
