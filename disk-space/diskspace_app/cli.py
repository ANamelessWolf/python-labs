"""Opciones, navegador interactivo y main."""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path

from rich.console import Console

from . import export, report, store
from .report import human
from .scanner import Node, Progress, ScanError, ScanResult, find_node, normalize_path, rescan, scan

console = Console(highlight=False)
err = Console(stderr=True, highlight=False)

HELP = ("[bold cyan]número[/] entrar · [bold cyan]..[/] subir · [bold cyan]/[/] raíz · [bold cyan]f[/] \\[n] archivos "
        "grandes · [bold cyan]a[/] ver todas · [bold cyan]r[/] re-escanear · [bold cyan]o[/] abrir · "
        "[bold cyan]s[/] guardar · [bold cyan]e[/] errores · [bold cyan]cd[/] ruta · [bold cyan]q[/] salir")


def run_with_progress(target, label: str, quiet: bool = False):
    """Corre target(progress) en un hilo y muestra el avance. Ctrl+C cancela."""
    progress = Progress()
    box: dict = {}

    def work():
        try:
            box["result"] = target(progress)
        except BaseException as exc:  # noqa: BLE001 - se re-lanza en el hilo principal
            box["error"] = exc

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    out = err if quiet else console
    with out.status(label) as status:
        while thread.is_alive():
            thread.join(0.2)
            current = progress.current
            if len(current) > 70:
                current = "…" + current[-69:]
            status.update(f"{label} [cyan]{progress.files:,}[/] archivos · [cyan]{human(progress.bytes)}[/] "
                          f"[grey50]{current}")
    if "error" in box:
        raise box["error"]
    return box["result"]


def do_scan(path: str, quiet: bool = False) -> ScanResult:
    result = run_with_progress(lambda p: scan(path, p), "Escaneando…", quiet)
    out = err if quiet else console
    out.print(f"[green]Listo:[/] {human(result.root.size)} en {result.root.files:,} archivos "
              f"({result.seconds:,.1f} s)")
    return result


def show_files(result: ScanResult, node: Node, count: int) -> None:
    files = result.files_under(node, count)
    if not files:
        console.print("[grey50]No hay archivos grandes registrados en esta carpeta.")
        return
    console.print(report.files_table(files, node))


def show_errors(result: ScanResult, node: Node) -> None:
    prefix = node.path.rstrip("\\/").lower()
    paths = [e for e in result.error_paths if e.lower().startswith(prefix)]
    if not paths:
        console.print("[grey50]Sin errores de lectura registrados aquí.")
        return
    console.print(f"[bold yellow]Carpetas que no se pudieron leer ({len(paths)}):")
    for path in paths[:50]:
        console.print(f"  {path}")


def resolve_target(result: ScanResult, node: Node, arg: str) -> Node | None:
    """cd: ruta absoluta, ruta relativa o nombre de una subcarpeta."""
    arg = arg.strip().strip('"')
    if arg in ("..", "-"):
        return node.parent or node
    candidate = arg if os.path.isabs(arg) or (len(arg) >= 2 and arg[1] == ":") else os.path.join(node.path, arg)
    return find_node(result.root, normalize_path(candidate))


def navigate(result: ScanResult, start: Node, limit: int, files: int, save_to: Path | None) -> None:
    node = start
    show_all = False
    message = ""
    while True:
        console.clear()
        shown = report.print_view(console, result, node, None if show_all else limit)
        if message:
            console.print(message)
            message = ""
        console.print(HELP)
        try:
            answer = console.input("[bold]> [/]").strip()
        except (EOFError, KeyboardInterrupt):
            console.print()
            return
        if not answer:
            continue
        cmd, _, rest = answer.partition(" ")
        lower = cmd.lower()

        if lower in ("q", "quit", "exit", "salir"):
            return
        if answer.isdigit():
            index = int(answer)
            if 1 <= index <= len(shown):
                node, show_all = shown[index - 1], False
            else:
                message = f"[yellow]No hay carpeta {index}."
        elif lower in ("..", "b", "-", "up"):
            node = node.parent or node
            show_all = False
        elif lower == "/":
            node, show_all = result.root, False
        elif lower == "a":
            show_all = not show_all
        elif lower == "f":
            count = int(rest) if rest.strip().isdigit() else files
            console.clear()
            show_files(result, node, count)
            console.input("[grey50]Enter para continuar…")
        elif lower == "e":
            console.clear()
            show_errors(result, node)
            console.input("[grey50]Enter para continuar…")
        elif lower == "r":
            try:
                node = run_with_progress(lambda p: rescan(result, node, p), f"Re-escaneando {node.path}…")
                message = "[green]Carpeta re-escaneada."
            except ScanError as exc:
                message = f"[red]{exc}"
        elif lower == "o":
            try:
                os.startfile(node.path)  # type: ignore[attr-defined]  (solo Windows)
            except (OSError, AttributeError) as exc:
                message = f"[red]No se pudo abrir: {exc}"
        elif lower == "s":
            target = Path(rest.strip().strip('"')) if rest.strip() else (save_to or store.default_file(result.root.path))
            message = f"[green]Guardado en {store.save(result, target)}"
        elif lower == "cd" and rest:
            found = resolve_target(result, node, rest)
            if found is None:
                message = f"[yellow]No encontré '{rest}' dentro del escaneo."
            else:
                node, show_all = found, False
        else:
            # Nombre de una subcarpeta (o su inicio)
            matches = [c for c in node.children if c.name.lower() == answer.lower()] or \
                      [c for c in node.children if c.name.lower().startswith(answer.lower())]
            if len(matches) == 1:
                node, show_all = matches[0], False
            elif matches:
                message = f"[yellow]'{answer}' coincide con {len(matches)} carpetas; usa el número."
            else:
                message = f"[yellow]Comando no reconocido: {answer}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="DISKSPACE",
        description="Calcula cuánto ocupa una unidad o carpeta y te deja navegar sus subcarpetas para encontrar "
                    "dónde se va el espacio.")
    parser.add_argument("path", nargs="?", help="Unidad o carpeta a escanear (C:, D:\\Juegos…). Default: la actual. "
                                                "Con --load, la subcarpeta del escaneo guardado donde empezar.")
    parser.add_argument("-n", "--top", type=int, default=25, help="Subcarpetas a mostrar (default 25)")
    parser.add_argument("-f", "--files", type=int, default=20, help="Archivos grandes a mostrar con f / --json "
                                                                    "(default 20)")
    parser.add_argument("--save", nargs="?", const="", metavar="ARCHIVO",
                        help="Guarda el escaneo (.json.gz). Sin archivo: cache/<ruta>.json.gz")
    parser.add_argument("--load", nargs="?", const="", metavar="ARCHIVO",
                        help="Abre un escaneo guardado en vez de escanear. Sin archivo: el más reciente de cache/")
    parser.add_argument("--json", action="store_true", help="Imprime el resultado como JSON (sin navegador)")
    parser.add_argument("--no-nav", action="store_true", help="Solo imprime el reporte, sin navegador interactivo")
    return parser


def load_or_scan(args) -> tuple[ScanResult, Node]:
    if args.load is not None:
        file = Path(args.load) if args.load else store.latest_file()
        if file is None or not file.exists():
            raise ScanError(f"No hay escaneo guardado{f' en {file}' if file else ' en cache/'}.")
        result = run_with_progress(lambda _p: store.load(file), f"Cargando {file.name}…", quiet=args.json)
        start = result.root
        if args.path:
            start = find_node(result.root, normalize_path(args.path))
            if start is None:
                raise ScanError(f"'{args.path}' no está dentro del escaneo de {result.root.path}.")
        return result, start

    path = normalize_path(args.path or os.getcwd())
    if not os.path.isdir(path):
        raise ScanError(f"'{path}' no es una carpeta.")
    result = do_scan(path, quiet=args.json)
    return result, result.root


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result, start = load_or_scan(args)
    except ScanError as exc:
        err.print(f"[red]Error:[/] {exc}")
        return 1
    except KeyboardInterrupt:
        err.print("[yellow]Cancelado.")
        return 130

    save_to: Path | None = None
    if args.save is not None:
        save_to = Path(args.save) if args.save else store.default_file(result.root.path)
        saved = store.save(result, save_to)
        (err if args.json else console).print(f"[green]Escaneo guardado en {saved}")

    if args.json:
        data = export.build(result, start, args.top, args.files)
        sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        return 0

    if args.no_nav or not sys.stdin.isatty():
        report.print_view(console, result, start, args.top)
        return 0

    navigate(result, start, args.top, args.files, save_to)
    return 0
