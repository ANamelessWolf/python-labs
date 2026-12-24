"""Opciones y flujo principal."""
from __future__ import annotations

import argparse
import os
import random
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright

from . import browser, exif, links
from .browser import PhotoError, StopRun
from .images import to_jpeg
from .store import Metadata, State, StoreError, find_existing

APP_DIR = Path(__file__).resolve().parent.parent
STATE_FILE = APP_DIR / "state.json"
CDP_URL = "http://127.0.0.1:9222"

PAUSE = (3, 8)
LONG_PAUSE = (60, 120)
LONG_PAUSE_EVERY = 50
MAX_CONSECUTIVE_FAILURES = 5


@dataclass
class Summary:
    found: int = 0
    downloaded: int = 0
    skipped: int = 0
    failed: int = 0


def positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("debe ser 1 o más")
    return value


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="fb_tagged", description="Descarga tus fotos etiquetadas de Facebook.")
    parser.add_argument("--profile", required=True, metavar="URL", help="URL de tu perfil de Facebook")
    parser.add_argument("--out", type=Path, default=APP_DIR / "downloads", help="carpeta de salida (default: downloads)")
    parser.add_argument("--limit", type=positive_int, metavar="N", help="procesa como máximo N fotos")
    parser.add_argument("--dry-run", action="store_true", help="solo lista las fotos encontradas y cuántas faltan")
    parser.add_argument("--write-metadata", action="store_true", help="escribe fecha, descripción y persona con ExifTool")
    parser.add_argument("--me", metavar="NOMBRE", help="tu nombre, para PersonInImage (con --write-metadata)")
    args = parser.parse_args(argv)
    if args.write_metadata and not (args.me and args.me.strip()):
        parser.error('--write-metadata necesita --me "Nombre Apellido"')
    try:
        links.profile_tab_url(args.profile, "photos_of")
    except ValueError as exc:
        parser.error(str(exc))
    return args


def pause(seconds_range: tuple[float, float]) -> None:
    seconds = random.uniform(*seconds_range)
    if seconds >= 60:
        print(f"  Pausa larga de {seconds:.0f} s…")
    time.sleep(seconds)


def write_missing_metadata(exiftool: str, out: Path, state: State, metadata: Metadata, me: str) -> None:
    """Completa las fotos ya descargadas que aun no tienen los metadatos dentro del archivo."""
    todo = [(fbid, out / done["archivo"], metadata.records[fbid]) for fbid, done in state.done.items()
            if not done["metadatos_escritos"] and fbid in metadata.records and (out / done["archivo"]).exists()]
    if todo:
        print(f"Escribiendo metadatos en {len(todo)} foto(s) ya descargadas…")
    for fbid, path, record in todo:
        write_file_metadata(exiftool, path, record, me, state)


def write_file_metadata(exiftool: str, path: Path, record: dict, me: str, state: State) -> None:
    try:
        exif.write_metadata(exiftool, path, record, me)
        state.mark_metadata_written(record["fbid"])
    except exif.ExifToolError as exc:
        # La foto ya esta a salvo; se reintenta en la siguiente ejecucion con --write-metadata
        print(f"  Aviso: no se pudieron escribir los metadatos de {path.name}: {exc}", file=sys.stderr)


def process_photo(page: Page, fbid: str, out: Path, metadata: Metadata) -> tuple[Path, str]:
    browser.open_photo(page, fbid)
    info = browser.read_info(page)
    temp = out / f"{fbid}.part"
    data, source = browser.download_photo(page, temp)
    try:
        jpeg = to_jpeg(data)
    except ValueError as exc:
        raise PhotoError(str(exc)) from exc

    path = out / links.photo_filename(fbid, info.fecha)
    # Primero el registro y al final el archivo: si se corta en medio, la foto se repite en vez de quedar sin datos
    metadata.put({
        "fbid": fbid,
        "url": links.photo_url(fbid),
        "archivo": path.name,
        "fecha": info.fecha,
        "quien_publica": info.author,
        "descripcion": info.description,
        "descargado_en": datetime.now().astimezone().isoformat(timespec="seconds"),
    })
    try:
        temp.write_bytes(jpeg)
        if path.exists():
            raise PhotoError(f"{path.name} ya existe y no se sobrescribe")
        os.rename(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return path, source


def download_all(page: Page, pending: list[str], args: argparse.Namespace, state: State, metadata: Metadata,
                 exiftool: str | None, summary: Summary) -> None:
    visited = consecutive = 0
    for number, fbid in enumerate(pending, 1):
        label = f"[{number}/{len(pending)}] {fbid}"
        if existing := find_existing(args.out, fbid):
            state.mark_done(fbid, existing.name)
            summary.skipped += 1
            print(f"{label}  ya existe: {existing.name}")
            continue

        pause(LONG_PAUSE if visited and visited % LONG_PAUSE_EVERY == 0 else PAUSE)
        visited += 1
        try:
            path, source = process_photo(page, fbid, args.out, metadata)
        except (PhotoError, PlaywrightError) as exc:
            if page.is_closed():
                raise StopRun("Se cerró la pestaña o Chrome.") from exc
            browser.check_blocked(page)  # un bloqueo no es un fallo de la foto
            error = str(exc).splitlines()[0]
            state.mark_failed(fbid, error)
            summary.failed += 1
            consecutive += 1
            print(f"{label}  FALLÓ: {error}")
            if consecutive == MAX_CONSECUTIVE_FAILURES:
                raise StopRun(f"{consecutive} fotos seguidas fallaron: puede ser un bloqueo o un cambio en la página.")
            continue
        consecutive = 0
        state.mark_done(fbid, path.name)
        summary.downloaded += 1
        print(f"{label}  {path.name}  ({source})")
        if exiftool:
            write_file_metadata(exiftool, path, metadata.records[fbid], args.me, state)


def run(page: Page, args: argparse.Namespace, state: State, metadata: Metadata, exiftool: str | None,
        summary: Summary) -> None:
    print("Buscando tus fotos etiquetadas…")
    browser.open_tagged_tab(page, args.profile)

    # Con --limit (y sin --dry-run) no hace falta recorrer toda la lista
    partial = args.limit is not None and not args.dry_run
    fbids, discarded = browser.collect_fbids(
        page,
        enough=lambda found: partial and len(state.pending(found)) >= args.limit,
        progress=lambda count: print(f"  {count} fotos…"),
    )
    pending = state.pending(fbids)
    summary.found = len(fbids)
    summary.skipped = len(fbids) - len(pending)
    if discarded:
        print(f"Descartados {discarded} enlaces a fotos que no son de esa pestaña (portada, perfil…).")
    if not fbids:
        raise StopRun("No encontré ninguna foto en la pestaña.")

    if args.dry_run:
        for fbid in fbids:
            print(f"{fbid}  {'hecha' if fbid in state.done else 'falta'}")
        print(f"\nEncontradas: {len(fbids)} · Faltan: {len(pending)}")
        return
    download_all(page, pending[:args.limit], args, state, metadata, exiftool, summary)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    args = parse_args(argv)
    args.out = args.out.resolve()

    exiftool = None
    if args.write_metadata and not args.dry_run:
        exiftool = exif.find_exiftool()
        if not exiftool:
            print("Error: --write-metadata necesita ExifTool en el PATH (https://exiftool.org).", file=sys.stderr)
            return 1
    try:
        state = State(STATE_FILE)
        metadata = Metadata(args.out / "metadata.json")
    except StoreError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if not args.dry_run:
        args.out.mkdir(parents=True, exist_ok=True)

    summary = Summary()
    stopped: str | None = None
    try:
        if exiftool:
            write_missing_metadata(exiftool, args.out, state, metadata, args.me)
        with sync_playwright() as playwright:
            try:
                chrome = playwright.chromium.connect_over_cdp(CDP_URL, timeout=15_000)
            except PlaywrightError:
                print(f"Error: no hay un Chrome con depuración remota en {CDP_URL}. Ábrelo con el comando del README.",
                      file=sys.stderr)
                return 1
            page = chrome.contexts[0].new_page()
            try:
                run(page, args, state, metadata, exiftool, summary)
                page.close()  # solo la pestaña del script; si hay un aviso, se deja abierta para que lo veas
            except StopRun as exc:
                stopped = str(exc)
            except PlaywrightError as exc:
                stopped = f"Se perdió la conexión con Chrome o la página no respondió: {str(exc).splitlines()[0]}"
    except KeyboardInterrupt:
        stopped = "Interrumpido con Ctrl+C."

    if stopped:
        print(f"\nDETENIDO: {stopped}\nEl progreso está guardado; al volver a ejecutar continúa donde quedó.",
              file=sys.stderr)
    if not args.dry_run:
        print(f"\nEncontradas: {summary.found} · Descargadas: {summary.downloaded} · "
              f"Saltadas: {summary.skipped} · Fallidas: {summary.failed}")
    return 2 if stopped else 0
