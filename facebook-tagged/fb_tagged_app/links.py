"""URLs de Facebook y nombres de archivo."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urljoin, urlsplit

BASE_URL = "https://www.facebook.com"


def is_facebook(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host == "facebook.com" or host.endswith(".facebook.com")


def extract_fbid(url: str) -> str | None:
    """fbid de un enlace /photo/?fbid=... o /photo.php?fbid=... (absoluto o relativo); None si no es una foto."""
    url = urljoin(BASE_URL, url)
    parts = urlsplit(url)
    if not is_facebook(url) or parts.path.rstrip("/") not in ("/photo", "/photo.php"):
        return None
    fbid = parse_qs(parts.query).get("fbid", [""])[0]
    return fbid if re.fullmatch(r"[0-9]+", fbid) else None


def is_tagged_link(url: str) -> bool:
    """Los enlaces de "Fotos en las que apareces" llevan set=t.<usuario>.

    La portada y la foto de perfil, que salen en la misma pagina, llevan set=a.<album>: se descartan.
    Un enlace sin "set" se acepta.
    """
    values = parse_qs(urlsplit(url).query).get("set")
    return not values or values[0].startswith("t.")


def photo_url(fbid: str) -> str:
    return f"{BASE_URL}/photo/?fbid={fbid}"


def profile_tab_url(profile: str, tab: str) -> str:
    """URL de una pestaña ("photos_of", "photos") del perfil. ValueError si no es la URL de un perfil."""
    if "://" not in profile:
        profile = "https://" + profile
    parts = urlsplit(profile)
    segments = [s for s in parts.path.split("/") if s]
    if not is_facebook(profile) or not segments:
        raise ValueError(f"No es la URL de un perfil de Facebook: {profile}")

    user_id = None
    if segments[0] == "profile.php":
        user_id = parse_qs(parts.query).get("id", [""])[0]
    elif segments[0] == "people" and len(segments) >= 3:
        user_id = segments[2]
    if user_id is not None:
        if not re.fullmatch(r"[0-9]+", user_id):
            raise ValueError(f"La URL del perfil no tiene un id válido: {profile}")
        return f"{BASE_URL}/profile.php?id={user_id}&sk={tab}"
    return f"{BASE_URL}/{segments[0]}/{tab}"


def photo_filename(fbid: str, fecha: str | None) -> str:
    """<YYYYMMDD o sin-fecha>_<fbid>.jpg, a partir de la fecha ISO."""
    return f"{fecha[:10].replace('-', '') if fecha else 'sin-fecha'}_{fbid}.jpg"
