"""Opciones, comandos (cmd_*) y main."""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

from rich.console import Console
from rich.markup import escape
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeRemainingColumn
from rich.table import Table

from . import export, files, models
from .errors import ConfigError
from .metadata import ExifTool
from .modes.facebook import FacebookMode
from .modes.generic import GenericMode
from .pipeline import edit, make_plan, required_models, write
from .report import Report
from .settings import CASES, DEFAULTS, STEPS, Settings

console = Console(highlight=False)
err = Console(stderr=True, highlight=False)

LABELS = {"jpeg": "artefactos", "denoise": "ruido", "deblur": "movimiento", "light": "luz", "night": "noche",
          "upscale": "escalado", "face": "caras", "finish": "acabado"}
DEFAULT_VARIANTS = "faces,faces-soft,old,dark,upscale"


# --- argumentos ---

def _range(kind, low, high):
    def parse(text):
        value = kind(text)
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f"tiene que estar entre {low} y {high}")
        return value
    parse.__name__ = "número"
    return parse


def _tz(text: str) -> str:
    if not re.fullmatch(r"[+-](0\d|1[0-4]):[0-5]\d", text):
        raise argparse.ArgumentTypeError("usa el formato -06:00")
    return text


def _options() -> argparse.ArgumentParser:
    """Opciones comunes. Los defaults van en Settings y en el caso: aqui solo llega lo que escribio el usuario."""
    p = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    p.add_argument("target", nargs="?", type=Path, default=None, metavar="RUTA", help="Carpeta o foto")
    p.add_argument("--path", type=Path, help="Lo mismo que RUTA")

    g = p.add_argument_group("entrada y salida")
    g.add_argument("--output", type=Path, help="Carpeta de salida (default: enhanced junto a las fotos)")
    g.add_argument("--recursive", action="store_true", help="Incluir subcarpetas")
    g.add_argument("--limit", type=_range(int, 1, 10**9), help="Máximo de fotos a procesar")
    g.add_argument("--overwrite", action="store_true", help="Rehacer salidas existentes")
    g.add_argument("--dry-run", action="store_true", help="Solo mostrar el plan")
    g.add_argument("--compare", action="store_true", help="Guardar antes y después en compare\\")
    g.add_argument("--report", type=Path, help="Reporte JSON (default report.json en la salida)")

    g = p.add_argument_group("pasos")
    g.add_argument("--steps", help=f"auto, none o lista: {','.join(STEPS)}")
    g.add_argument("--force", action="store_true", help="Aplicar los pasos elegidos aunque la foto no los necesite")
    g.add_argument("--strength", type=_range(float, 0, 1), help="Mezcla de artefactos, ruido, movimiento y escalado "
                                                               "con el original (default 0.8)")
    g.add_argument("--detail", type=_range(float, 0, 1),
                   help="Textura original que se conserva al quitar ruido y escalar (default 0, 0.4 en night)")
    g.add_argument("--color", type=_range(float, 0, 2), help="Color del acabado; 1 = sin cambio (default 1.4)")
    g.add_argument("--grain", type=_range(float, 0, 5), help="Grano fino del acabado; 0 = sin grano (default 1.2)")
    g.add_argument("--scale", choices=("auto", "1", "2"), help="1 = no escalar, 2 = escalar siempre (default auto)")
    g.add_argument("--min-side", type=_range(int, 1, 20000), help="Escalar si el lado largo es menor (default 1500)")
    g.add_argument("--max-side", type=_range(int, 0, 20000),
                   help="Reducir las fotos con el lado largo mayor; 0 = no (default 0, 1600 en night)")

    g = p.add_argument_group("caras")
    g.add_argument("--face-model", choices=("codeformer", "gfpgan", "none"), help="Default codeformer")
    g.add_argument("--fidelity", type=_range(float, 0, 1), help="CodeFormer: más alto, más fiel (default 0.8)")
    g.add_argument("--face-strength", type=_range(float, 0, 1), help="Mezcla de la cara restaurada (default 0.5)")
    g.add_argument("--texture", type=_range(float, 0, 1), help="Textura original recuperada (default 0.3)")
    g.add_argument("--min-face", type=_range(int, 16, 2000), help="No restaurar caras más angostas, en px (default 64)")
    g.add_argument("--protect-face", type=_range(int, 0, 2000),
                   help="El escalado no redibuja caras más angostas (px) ni borrosas; 0 = sin protección (default 100)")

    g = p.add_argument_group("JPG y metadatos")
    g.add_argument("--quality", type=_range(int, 75, 100), help="Calidad JPG (default 90)")
    g.add_argument("--max-size-kb", type=_range(int, 1, 10**7), help="Bajar la calidad hasta cumplir, mínimo 75")
    g.add_argument("--mode", choices=("generic", "facebook"), help="Default generic")
    g.add_argument("--metadata", type=Path, help="JSON del modo facebook (default: metadata.json junto a las fotos)")
    g.add_argument("--tz", type=_tz, help="Zona de 'fecha' (default -06:00)")
    g.add_argument("--set-file-dates", action="store_true", help="Fecha del archivo igual a la de la foto")
    g.add_argument("--no-people", action="store_true", help="Sin nombres, descripción, URL ni GPS")
    g.add_argument("--author", help="Campo autor")
    g.add_argument("--copyright", help="Campo copyright")

    g = p.add_argument_group("equipo")
    g.add_argument("--tile", type=_range(int, 128, 4096), help="Tamaño de tile para limitar VRAM (default 512)")
    g.add_argument("--device", choices=("cuda", "cpu"), help="Default cuda")
    return p


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="PHOTO", description="Mejora fotos con modelos de IA locales sin tocar los originales. "
                                  "RUTA puede ser una carpeta o una sola foto.")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMANDO")
    common = [_options()]
    sub.add_parser("run", parents=common, help="Automático: a cada foto, solo lo que necesita")
    for name, case in CASES.items():
        sub.add_parser(name, parents=common, help=case.help, description=case.help)
    variants = sub.add_parser("variants", parents=common, help="Aplica varios casos a la misma foto y los pone juntos")
    variants.add_argument("--cases", default=DEFAULT_VARIANTS, help=f"Casos a comparar (default {DEFAULT_VARIANTS})")
    sub.add_parser("analyze", parents=common, help="Medidas de cada foto y pasos que necesita; no escribe nada")
    sub.add_parser("cases", help="Lista los casos y sus ajustes")
    sub.add_parser("download-models", help="Descarga los modelos y verifica su SHA-256")
    return parser


def resolve_target(args) -> Path:
    given = [p for p in (getattr(args, "target", None), getattr(args, "path", None)) if p]
    if len(given) != 1:
        raise ConfigError("Indica una carpeta o una foto (RUTA o --path, no ambas).")
    return given[0].resolve()


def make_settings(args, case: str | None = None) -> Settings:
    """Prioridad: lo escrito por el usuario, el caso, los defaults."""
    chosen = {k: v for k, v in vars(args).items() if k in DEFAULTS}
    settings = Settings(**{**DEFAULTS, **(CASES[case].options if case else {}), **chosen})
    settings.step_list()  # valida
    if settings.force and settings.steps == "auto":
        raise ConfigError("--force necesita --steps o un caso: con auto aplicaría todo a todas las fotos.")
    return settings


def make_mode(settings: Settings, target: Path):
    if settings.mode != "facebook":
        if settings.metadata:
            raise ConfigError("--metadata solo se usa con --mode facebook.")
        return GenericMode()
    path = settings.metadata or (target if target.is_dir() else target.parent) / "metadata.json"
    if not path.is_file():
        raise ConfigError(f"El modo facebook necesita --metadata: no existe {path}")
    return FacebookMode(path)


def make_engine(settings: Settings):
    keys = required_models(settings)
    if not keys:
        return None
    models.require(keys)
    with err.status("Iniciando la GPU…" if settings.device == "cuda" else "Cargando torch…"):
        from .engine import Engine  # importar torch tarda: solo si hace falta
        return Engine(settings.device, settings.tile)


# --- comandos ---

def _progress() -> Progress:
    return Progress(TextColumn("{task.description}"), BarColumn(), MofNCompleteColumn(), TimeRemainingColumn(),
                    console=err, transient=True)


def _steps_text(plan) -> str:
    text = " · ".join(f"[cyan]{LABELS[s]}[/] [bright_black]({escape(why)})[/]" for s, why in plan.steps.items())
    note = f" [bright_black]caras omitidas: {plan.face_note}[/]" if plan.face_note else ""
    if plan.guarded:
        note += f" [bright_black]caras protegidas: {len(plan.guarded)}[/]"
    return (text or "[bright_black]nada[/]") + note


def _names(names: list[str], limit: int = 5) -> str:
    return escape(", ".join(names[:limit])) + (f" y {len(names) - limit} más" if len(names) > limit else "")


def process(args, settings: Settings, target: Path, output: Path) -> int:
    dry_run, overwrite = getattr(args, "dry_run", False), getattr(args, "overwrite", False)
    compare, limit = getattr(args, "compare", False), getattr(args, "limit", None)
    jobs = files.find_jobs(target, output, getattr(args, "recursive", False))
    if not jobs:
        raise ConfigError(f"No hay fotos en {target}")
    mode = make_mode(settings, target)
    report_path = getattr(args, "report", None) or Path("report.json")
    report = Report(output / report_path)  # una ruta absoluta reemplaza a output
    signature = settings.signature()

    def key(job):
        return job.output.relative_to(output).as_posix()

    pending = [j for j in jobs if overwrite or not j.output.exists()]
    done = [j for j in jobs if not overwrite and j.output.exists()]
    other = [j.output.name for j in done if report.signature(key(j)) not in (None, signature)]
    selected = pending[:limit]
    totals: Counter = Counter(omitidas=len(done))
    steps_count: Counter = Counter()
    missing, failed, interrupted = [], [], False

    if settings.mode == "facebook":
        missing = [j.source.name for j in jobs if mode.find(j.source) is None]
    if selected:
        engine = make_engine(settings)
        with ExifTool() as exiftool, _progress() as bar:
            task = bar.add_task("", total=len(selected))
            for job in selected:
                name = str(job.source.relative_to(target)) if target.is_dir() else job.source.name
                bar.update(task, description=escape(name))
                try:
                    photo = files.load(job.source, settings.max_side)
                    plan = make_plan(photo, settings, engine)
                    if dry_run:
                        result = None
                    else:
                        rgb = edit(photo, plan, settings, engine)
                        result = write(job, photo, plan, rgb, settings, mode.find(job.source), exiftool)
                        if compare:
                            export.save_sheet(job.compare, [("Original", photo.rgb), ("Resultado", rgb)])
                except KeyboardInterrupt:
                    interrupted = True
                    break
                except Exception as exc:  # noqa: BLE001 - una foto dañada no detiene el lote
                    failed.append(name)
                    message = f"{type(exc).__name__}: {exc}"
                    console.print(f"[red]✗ {escape(name)}[/]  {escape(message)}")
                    if not dry_run and not job.output.exists():
                        report.add(key(job), source=str(job.source), status="error", error=message)
                else:
                    totals["procesadas"] += 1
                    steps_count.update(list(plan.steps))
                    line = f"[green]{'·' if dry_run else '✓'}[/] {escape(name)}  {_steps_text(plan)}"
                    if result:
                        line += f"  [bright_black]{result.size[0]}x{result.size[1]}, {result.kb} KB[/]"
                        line += "".join(f" [yellow]{escape(w)}[/]" for w in result.warnings)
                        report.add(key(job), source=str(job.source), status="ok", settings=signature,
                                   steps=plan.steps, facesSkipped=plan.face_note or None,
                                   facesProtected=len(plan.guarded), processing=result.processing,
                                   quality=result.quality, width=result.size[0], height=result.size[1],
                                   sizeKb=result.kb, analysis=plan.analysis.as_dict(), warnings=result.warnings,
                                   metadata=mode.find(job.source) is not None if settings.mode == "facebook" else None)
                    console.print(line, soft_wrap=True)
                bar.advance(task)

    if compare and not dry_run and not interrupted:
        # Salidas de una corrida anterior sin --compare: se arma la comparacion sin reprocesar
        for job in done:
            if not job.compare.exists():
                try:
                    export.save_sheet(job.compare, [("Original", files.load(job.source).rgb),
                                                    ("Resultado", files.load(job.output).rgb)])
                except Exception as exc:  # noqa: BLE001
                    err.print(f"[yellow]Sin comparación de {escape(job.source.name)}: {escape(str(exc))}[/]")

    totals["errores"] = len(failed)
    left = len(pending) - totals["procesadas"] - len(failed)
    if selected and not dry_run:
        report.save({**totals, "pendientes": left, "steps": dict(steps_count)}, asdict(settings))

    console.print(f"\n[bold]{'Se procesarían' if dry_run else 'Procesadas'}:[/] {totals['procesadas']}"
                  f"  ya hechas: {totals['omitidas']}  errores: {len(failed)}  pendientes: {left}")
    if steps_count:
        console.print("Pasos: " + ", ".join(f"{LABELS[s]} {steps_count[s]}" for s in STEPS if steps_count[s]))
    if settings.steps not in ("auto", "none") and not settings.force and totals["procesadas"] and not steps_count:
        console.print("Ninguna foto necesitaba estos pasos. Usa --force para aplicarlos de todos modos.")
    if not dry_run:
        console.print(f"Salida: {escape(str(output))}", soft_wrap=True)
    if other:
        err.print(f"[yellow]{len(other)} salidas se hicieron con otros ajustes y no se tocaron: {_names(other)}. "
                  "Usa --overwrite para rehacerlas.[/]", soft_wrap=True)
    if missing:
        err.print(f"[yellow]{len(missing)} fotos sin entrada en el JSON: {_names(missing)}[/]", soft_wrap=True)
    if target.is_dir() and (unused := mode.unused([j.source for j in jobs])):
        err.print(f"[yellow]{len(unused)} entradas del JSON sin foto: {_names(unused)}[/]", soft_wrap=True)
    if interrupted:
        err.print("[yellow]Interrumpido. Repite el comando para continuar.[/]")
        return 130
    return 2 if failed else 0


def cmd_run(args) -> int:
    case = args.command if args.command in CASES else None
    settings = make_settings(args, case)
    target = resolve_target(args)
    output = getattr(args, "output", None)
    if output is None:
        # Cada caso en su carpeta: si no, el segundo caso encontraria la salida del primero y no haria nada
        output = files.default_output(target)
        name = "-".join(filter(None, [case, "share" if settings.no_people and case != "share" else None]))
        output = output / name if name else output
    return process(args, settings, target, output.resolve())


def cmd_variants(args) -> int:
    names = [n.strip() for n in args.cases.split(",") if n.strip()]
    unknown = [n for n in names if n not in CASES]
    if unknown or not names:
        raise ConfigError(f"Casos no válidos: {', '.join(unknown) or 'ninguno'}. Disponibles: {', '.join(CASES)}")
    target = resolve_target(args)
    root = (getattr(args, "output", None) or files.default_output(target) / "variants").resolve()
    # Se fuerzan los pasos: la idea es ver el efecto de cada caso
    variants = {n: make_settings(args, n) for n in names}
    variants = {n: replace(s, force=s.steps not in ("auto", "none")) for n, s in variants.items()}
    jobs = files.find_jobs(target, root, getattr(args, "recursive", False))[:getattr(args, "limit", None)]
    if not jobs:
        raise ConfigError(f"No hay fotos en {target}")
    if getattr(args, "dry_run", False):
        for job in jobs:
            console.print(f"{escape(job.source.name)}  → {', '.join(names)}")
        return 0
    modes = {n: make_mode(s, target) for n, s in variants.items()}
    needed = {key: None for s in variants.values() for key in required_models(s)}
    models.require(list(needed))
    # Un solo motor para todos los casos: los modelos se cargan una vez
    engine = make_engine(next((s for s in variants.values() if required_models(s)), variants[names[0]]))
    failed = 0
    with ExifTool() as exiftool:
        for job in jobs:
            relative = job.output.relative_to(root)
            sheet = root / relative
            if sheet.exists() and not getattr(args, "overwrite", False):
                console.print(f"[bright_black]- {escape(job.source.name)}  ya estaba (--overwrite para rehacer)[/]")
                continue
            try:
                full = files.load(job.source)
                panels = [("original", full.rgb)]
                for name, settings in variants.items():
                    photo = files.load(job.source, settings.max_side) if settings.max_side else full
                    plan = make_plan(photo, settings, engine)
                    rgb = edit(photo, plan, settings, engine)
                    write(files.Job(job.source, root / name / relative), photo, plan, rgb, settings,
                          modes[name].find(job.source), exiftool)
                    panels.append((name if plan.steps else f"{name} (sin cambios)", rgb))
                    console.print(f"[green]✓[/] {escape(job.source.name)}  [bold]{name}[/]  {_steps_text(plan)}",
                                  soft_wrap=True)
                export.save_sheet(sheet, panels, columns=min(3, len(panels)))
                console.print(f"  Comparación: {escape(str(sheet))}", soft_wrap=True)
            except Exception as exc:  # noqa: BLE001
                failed += 1
                console.print(f"[red]✗ {escape(job.source.name)}[/]  {type(exc).__name__}: {escape(str(exc))}")
    return 2 if failed else 0


def cmd_analyze(args) -> int:
    settings = make_settings(args)
    target = resolve_target(args)
    jobs = files.find_jobs(target, files.default_output(target), getattr(args, "recursive", False))
    if not jobs:
        raise ConfigError(f"No hay fotos en {target}")
    engine = make_engine(settings)
    table = Table(box=None, padding=(0, 2, 0, 0))
    for column in ("Foto", "Tamaño", "Brillo", "Nitidez", "Mov.", "Ruido", "Bloques", "Necesita"):
        table.add_column(column, overflow="fold")
    failed = 0
    with _progress() as bar:
        for job in bar.track(jobs[:getattr(args, "limit", None)], description="Analizando"):
            try:
                plan = make_plan(files.load(job.source, settings.max_side), settings, engine)
            except Exception as exc:  # noqa: BLE001
                failed += 1
                table.add_row(escape(job.source.name), *[""] * 6, f"[red]{escape(str(exc))}[/]")
                continue
            a = plan.analysis
            steps = ", ".join(LABELS[s] + (f" ({plan.steps[s]})" if s == "face" else "") for s in plan.steps)
            table.add_row(escape(job.source.name), f"{a.width}x{a.height}", f"{a.brightness:.0f}",
                          f"{a.sharpness:.3f}", f"{a.motion:.2f}", f"{a.noise:.1f}", f"{a.blockiness:.2f}",
                          steps or "[bright_black]nada[/]")
    console.print(table)
    return 2 if failed else 0


def cmd_cases(_args) -> int:
    table = Table(box=None, padding=(0, 2, 0, 0))
    for column in ("Caso", "Para qué", "Ajustes"):
        table.add_column(column)
    for name, case in CASES.items():
        options = " ".join(f"--{k.replace('_', '-')}" + ("" if v is True else f" {v}") for k, v in case.options.items())
        table.add_row(f"[cyan]{name}[/]", escape(case.help), f"[bright_black]{escape(options)}[/]")
    console.print(table)
    return 0


def cmd_download(_args) -> int:
    def done(model, state, error):
        if error:
            console.print(f"[red]✗ {model.label}[/]  {escape(str(error))}\n  {escape(model.url)}", soft_wrap=True)
        else:
            console.print(f"[green]✓[/] {model.label}  {state}  [bright_black]licencia {model.license}[/]")

    with err.status("Verificando y descargando (1.6 GB en total)…"):
        failed = models.download_all(done)
    return 1 if failed else 0


COMMANDS = {"variants": cmd_variants, "analyze": cmd_analyze, "cases": cmd_cases, "download-models": cmd_download}


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--tz" in argv[:-1]:
        # argparse toma "-06:00" por una opcion
        i = argv.index("--tz")
        argv[i:i + 2] = [f"--tz={argv[i + 1]}"]
    args = build_parser().parse_args(argv)
    try:
        return COMMANDS.get(args.command, cmd_run)(args)
    except ConfigError as exc:
        err.print(f"[red]Error:[/] {escape(str(exc))}", soft_wrap=True)
        return 1
    except KeyboardInterrupt:
        err.print("[yellow]Cancelado.[/]")
        return 130
