"""Navegacion por Facebook en un Chrome ya abierto por el usuario.

Solo lectura. Los unicos clics son: la pestaña "Fotos en las que apareces", "Ver más" de la descripcion, el menu
de opciones de la foto y su elemento "Descargar". No se leen contraseñas ni cookies.
Los elementos se buscan por texto visible, rol o aria-label: las clases CSS estan ofuscadas y cambian.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page, Response
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from . import links
from .dates import parse_fb_date

# Solo el dueño del perfil ve estos textos; en el perfil de otra persona la pestaña dice "Fotos de <nombre>"
OWN_TAB = re.compile(r"^\s*(fotos en las que apareces|photos of you)\s*$", re.I)
MENU_BUTTON = re.compile(r"^\s*(acciones para esta publicación|acciones de esta publicación|actions for this post"
                         r"|opciones de la foto|photo options|más opciones|more options)\s*$", re.I)
DOWNLOAD_ITEM = re.compile(r"^\s*(descargar|download)( foto| photo)?\s*$", re.I)
UNAVAILABLE = re.compile(r"este contenido no está disponible|this content isn't available"
                         r"|esta página no está disponible|this page isn't available", re.I)

BLOCK_PATHS = re.compile(r"^/(checkpoint|login|recover|two_step_verification|two_factor|captcha)\b", re.I)
BLOCK_TEXTS = re.compile(
    r"yendo demasiado rápido|going too fast|bloqueó temporalmente|bloqueado temporalmente|temporarily blocked"
    r"|confirma que eres (una persona|humano)|confirm (that )?you('|’)?re (a )?human"
    r"|security check|control de seguridad|verificación de seguridad"
    r"|sesión (ha )?(caducó|caducado|expiró|expirado)|session (has )?expired", re.I)

IMAGE_HOST = r"^https?://[^/]*scontent[^/]*/"
MIN_IMAGE_SIDE = 100  # descarta avatares e iconos
IDLE_SCROLLS = 3
SCROLL_WAIT = 8.0
PHOTO_WAIT = 20_000


class StopRun(Exception):
    """Hay que detenerse y avisar al usuario (bloqueo, captcha, sesion cerrada...)."""


class PhotoError(Exception):
    """Fallo de una sola foto: se anota y se sigue."""


@dataclass
class PhotoInfo:
    author: str | None = None
    fecha: str | None = None
    description: str | None = None


# Funciones comunes a los scripts que leen el panel derecho de la foto (autor, fecha, descripcion y comentarios).
# "limit" es el primer elemento posterior a la descripcion: las reacciones o el boton Me gusta.
_JS_PANEL = r"""
const LIKE = '[role=button][aria-label="Me gusta"], [role=button][aria-label="Like"]';
const panels = [...document.querySelectorAll('[role=complementary]')];
const panel = panels.find(p => p.querySelector(LIKE)) || panels.find(p => p.querySelector('h2, h3, h4'))
    || panels[0] || null;
const limit = panel && panel.querySelector('[role=toolbar], ' + LIKE + ', [role=article]');
const before = (a, b) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
const inHeader = el => !limit || before(el, limit);
const authorLink = panel && [...panel.querySelectorAll('h2 a, h3 a, h4 a, strong a, a')]
    .find(a => inHeader(a) && a.innerText.trim() && (a.closest('h2, h3, h4, strong') || a.querySelector('strong')));
"""

_JS_HEADER = "() => {" + _JS_PANEL + r"""
if (!panel) return {author: null, links: []};
const links = [...panel.querySelectorAll('a')].filter(a =>
    inHeader(a) && a !== authorLink && !(a.getAttribute('href') || '').includes('comment_id'));
document.querySelectorAll('[data-fbt-link]').forEach(el => el.removeAttribute('data-fbt-link'));
links.forEach((a, i) => a.setAttribute('data-fbt-link', i));
return {
    author: authorLink ? authorLink.innerText.trim() : null,
    links: links.map(a => ({aria: a.getAttribute('aria-label'), text: a.innerText})),
};
}"""

# Marca el "Ver más" de la descripcion (nunca los de los comentarios)
_JS_MARK_MORE = "() => {" + _JS_PANEL + r"""
if (!panel || !limit) return false;
const more = [...panel.querySelectorAll('[role=button]')].find(b =>
    inHeader(b) && /^(ver más|see more)$/i.test(b.innerText.trim()));
if (more) more.setAttribute('data-fbt-more', '1');
return !!more;
}"""

# Primer bloque de texto entre la fecha (o el autor) y las reacciones que no sea un aviso ni un contador
_JS_DESCRIPTION = "dateIndex => {" + _JS_PANEL + r"""
if (!panel || !limit) return null;
const dateLink = dateIndex === null ? null : panel.querySelector(`[data-fbt-link="${dateIndex}"]`);
const start = dateLink || authorLink;
if (!start) return null;
const NOISE = new RegExp('^(·|esta foto es de una publicación\\.?( ver publicación)?|ver publicación'
    + '|this photo is from a post\\.?( view post)?|view post|todas las reacciones:?|all reactions:?'
    + '|[\\d.,]+ ?(mil|k|m)? (comentarios?|comments?|veces compartid[oa]|vez compartid[oa]|shares?))$', 'i');
const textOf = node => {
    if (node.nodeType === Node.TEXT_NODE) return node.data;
    if (node.nodeType !== Node.ELEMENT_NODE) return '';
    if (node.tagName === 'BR') return '\n';
    if (node.tagName === 'IMG') return node.alt || '';   // los emojis son imagenes
    if (node.getAttribute('role') === 'button') return '';
    const inner = [...node.childNodes].map(textOf).join('');
    return /^(DIV|P)$/.test(node.tagName) ? '\n' + inner + '\n' : inner;
};
// La linea de la fecha cuando no se pudo leer: solo un enlace y "·" (un hashtag o una URL si son descripcion)
const isDateLine = el => {
    const link = el.querySelector('a[data-fbt-link]');
    if (!link || /^(#|https?:|www\.)/i.test(link.innerText.trim())) return false;
    return !el.innerText.replace(link.innerText, '').replace(/[·\s]/g, '');
};
for (const el of panel.querySelectorAll('[dir=auto]')) {
    if (!inHeader(el) || el.contains(limit) || !before(start, el) || start.contains(el) || el.contains(start)) continue;
    if (el.closest('a, [role=button], h2, h3, h4') || el.parentElement.closest('[data-fbt-skip]')) continue;
    const text = textOf(el).replace(/[ \t\u00a0]+/g, ' ').replace(/ ?\n ?/g, '\n').replace(/\n{2,}/g, '\n').trim();
    if (!text || isDateLine(el) || NOISE.test(text.replace(/\s+/g, ' '))) { el.setAttribute('data-fbt-skip', '1'); continue; }
    return text;
}
return null;
}"""

# La <img> de scontent mas grande, sin contar las del panel de comentarios
_JS_MAIN_IMAGE = r"""([host, minSide]) => {
const re = new RegExp(host);
const images = [...document.images].filter(i => re.test(i.currentSrc || i.src) && !i.closest('[role=complementary]')
    && i.naturalWidth >= minSide && i.naturalHeight >= minSide);
images.sort((a, b) => b.naturalWidth * b.naturalHeight - a.naturalWidth * a.naturalHeight);
return images.length ? (images[0].currentSrc || images[0].src) : null;
}"""

_JS_BLOCK_SIGNS = r"""() => {
const visible = el => !!el && el.getClientRects().length > 0;
const texts = [...document.querySelectorAll('[role=dialog], [role=alertdialog], [role=alert]')]
    .filter(visible).map(el => el.innerText);
texts.push(document.body ? document.body.innerText : '');
return {
    login: visible(document.querySelector('input[type=password]')),
    captcha: [...document.querySelectorAll('iframe')].some(f => visible(f) && /captcha/i.test(f.src)),
    // Las paginas y avisos de bloqueo son cortos; en un texto largo la frase puede venir de un comentario
    texts: texts.filter(t => t.length < 1500),
};
}"""


def check_blocked(page: Page, response: Response | None = None) -> None:
    """Lanza StopRun si Facebook pide verificacion, limita el ritmo o cerro la sesion."""
    if response is not None and response.status == 429:
        raise StopRun("Facebook respondió 429 (demasiadas solicitudes).")
    if BLOCK_PATHS.search(urlsplit(page.url).path):
        raise StopRun(f"Facebook pide iniciar sesión o verificar la cuenta: {page.url.split('?')[0]}")
    signs = page.evaluate(_JS_BLOCK_SIGNS)
    if signs["login"]:
        raise StopRun("La sesión de Facebook está cerrada (aparece el formulario de inicio de sesión).")
    if signs["captcha"]:
        raise StopRun("Facebook muestra un captcha.")
    for text in signs["texts"]:
        if match := BLOCK_TEXTS.search(text):
            raise StopRun(f"Facebook muestra un aviso de bloqueo o verificación: «{match[0]}».")


def goto(page: Page, url: str) -> None:
    response = page.goto(url, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(1500)  # los avisos y redirecciones aparecen poco despues de cargar
    check_blocked(page, response)


# --- Listado ---------------------------------------------------------------------------------------------------

def _find_own_tab(page: Page) -> Locator | None:
    tab = page.get_by_role("tab", name=OWN_TAB).or_(page.get_by_role("link", name=OWN_TAB)).first
    try:
        tab.wait_for(state="visible", timeout=12_000)
        return tab
    except PlaywrightTimeout:
        check_blocked(page)
        return None


def open_tagged_tab(page: Page, profile: str) -> None:
    for section in ("photos_of", "photos"):
        goto(page, links.profile_tab_url(profile, section))
        tab = _find_own_tab(page)
        if tab is None:
            continue
        if tab.get_attribute("aria-selected") != "true":
            tab.click()
            page.wait_for_timeout(3000)
            check_blocked(page)
        return
    seen = [t.strip() for t in page.get_by_role("tab").all_inner_texts() if t.strip()]
    raise StopRun("No encontré la pestaña «Fotos en las que apareces» / «Photos of You». Comprueba que --profile es "
                  "tu propio perfil y que Facebook está en español o inglés. "
                  f"Pestañas visibles: {', '.join(seen) or 'ninguna'}.")


def collect_fbids(page: Page, enough=lambda fbids: False, progress=lambda count: None) -> tuple[list[str], int]:
    """Hace scroll hasta el final (o hasta que enough(fbids)). Devuelve los fbids y cuantos enlaces ajenos descarto."""
    found: dict[str, None] = {}  # dict: sin duplicados y en orden
    discarded: set[str] = set()

    def harvest() -> bool:
        before = len(found)
        for href in page.eval_on_selector_all("a[href*='fbid=']", "els => els.map(a => a.href)"):
            fbid = links.extract_fbid(href)
            if fbid and links.is_tagged_link(href):
                found[fbid] = None
            elif fbid:
                discarded.add(fbid)
        return len(found) > before

    harvest()
    idle = 0
    while idle < IDLE_SCROLLS and not enough(list(found)):
        page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        deadline = time.monotonic() + SCROLL_WAIT
        grew = False
        while not grew and time.monotonic() < deadline:
            page.wait_for_timeout(1000)
            grew = harvest()
        idle = 0 if grew else idle + 1
        check_blocked(page)
        progress(len(found))
        if grew:
            page.wait_for_timeout(1000)
    return list(found), len(discarded - set(found))


# --- Foto ------------------------------------------------------------------------------------------------------

def open_photo(page: Page, fbid: str) -> None:
    goto(page, links.photo_url(fbid))
    try:
        page.wait_for_function(f"args => !!({_JS_MAIN_IMAGE})(args)", arg=[IMAGE_HOST, MIN_IMAGE_SIDE],
                               timeout=PHOTO_WAIT)
    except PlaywrightTimeout:
        check_blocked(page)
        if UNAVAILABLE.search(page.inner_text("body")):
            raise PhotoError("el contenido ya no está disponible") from None
        raise PhotoError("no apareció la imagen de la foto") from None
    current = links.extract_fbid(page.url)
    if current != fbid:
        raise PhotoError(f"Facebook redirigió a otra página: {page.url}")


def _tooltip_date(page: Page, index: int) -> str | None:
    """Fecha completa que Facebook muestra al pasar el raton sobre la fecha."""
    try:
        page.locator(f'[data-fbt-link="{index}"]').hover(timeout=3000)
        tooltip = page.get_by_role("tooltip").first
        tooltip.wait_for(state="visible", timeout=2500)
        return parse_fb_date(tooltip.inner_text())
    except PlaywrightTimeout:
        return None
    finally:
        page.mouse.move(0, 0)
        page.wait_for_timeout(300)


def _read_date(page: Page, header_links: list[dict]) -> tuple[str | None, int | None]:
    """Fecha y numero de su enlace. Prefiere la que trae hora: aria-label, luego tooltip, luego texto visible."""
    fallback: tuple[str | None, int | None] = (None, None)
    for index, link in enumerate(header_links):
        fecha = parse_fb_date(link["aria"]) or parse_fb_date(link["text"])
        if fecha and "T" in fecha:
            return fecha, index
        if fecha and fallback[0] is None:
            fallback = fecha, index
    # Con fecha sin hora basta mirar ese enlace; sin fecha (texto ofuscado o "3 d") se prueban los primeros
    candidates = [fallback[1]] if fallback[1] is not None else range(min(len(header_links), 4))
    for index in candidates:
        if fecha := _tooltip_date(page, index):
            return fecha, index
    return fallback


def read_info(page: Page) -> PhotoInfo:
    """Autor, fecha y descripcion, los que esten visibles. Que falte alguno no es un error."""
    try:
        page.locator("[role=complementary] a").first.wait_for(state="visible", timeout=8000)
    except PlaywrightTimeout:
        return PhotoInfo()
    header = page.evaluate(_JS_HEADER)
    fecha, date_index = _read_date(page, header["links"])
    if page.evaluate(_JS_MARK_MORE):
        try:
            page.locator("[data-fbt-more]").first.click(timeout=3000)
            page.wait_for_timeout(500)
        except PlaywrightTimeout:
            pass  # queda la descripcion recortada
    return PhotoInfo(header["author"], fecha, page.evaluate(_JS_DESCRIPTION, date_index))


def _download_from_menu(page: Page, temp: Path) -> bytes | None:
    """Menu de opciones -> Descargar. None si no esta disponible."""
    try:
        button = page.locator('[aria-haspopup="menu"]').and_(page.get_by_role("button", name=MENU_BUTTON)).first
        if not button.is_visible():
            return None
        button.click(timeout=5000)
        item = page.get_by_role("menuitem", name=DOWNLOAD_ITEM).first
        try:
            item.wait_for(state="visible", timeout=4000)
            with page.expect_download(timeout=20_000) as pending:
                item.click(timeout=5000)
            pending.value.save_as(temp)
            return temp.read_bytes()
        except PlaywrightTimeout:
            page.keyboard.press("Escape")
            return None
    except (PlaywrightError, OSError):
        if page.is_closed():
            raise
        return None  # se usa el respaldo
    finally:
        temp.unlink(missing_ok=True)


def _download_from_image(page: Page) -> bytes:
    src = page.evaluate(_JS_MAIN_IMAGE, [IMAGE_HOST, MIN_IMAGE_SIDE])
    if not src:
        raise PhotoError("no encontré la imagen principal")
    response = page.context.request.get(src, timeout=60_000)
    if response.status == 429:
        raise StopRun("Facebook respondió 429 (demasiadas solicitudes) al descargar la imagen.")
    if not response.ok:
        raise PhotoError(f"la descarga de la imagen respondió {response.status}")
    return response.body()


def download_photo(page: Page, temp: Path) -> tuple[bytes, str]:
    """Bytes de la foto y de donde salieron ("menú" o "visor")."""
    data = _download_from_menu(page, temp)
    if data:
        return data, "menú"
    check_blocked(page)
    return _download_from_image(page), "visor"
