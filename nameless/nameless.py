"""nameless: guia de los comandos disponibles en cada proyecto de python-labs.

Uso:
    python nameless.py               comandos de todos los proyectos
    python nameless.py TMDB spotify  solo esos proyectos (comando o carpeta, acepta parte del nombre)
    python nameless.py --json        la guia en JSON

Los comandos se documentan en commands.json.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.text import Text

APP_DIR = Path(__file__).resolve().parent
LABS_DIR = APP_DIR.parent
CATALOG = APP_DIR / "commands.json"


def find_projects(catalog: list[dict], query: str) -> list[dict]:
    """Coincidencia exacta con el comando o la carpeta; si no hay, por parte del nombre."""
    query = query.lower()
    names = [(project, (project["name"].lower(), project["lab"].lower())) for project in catalog]
    return ([p for p, keys in names if query in keys]
            or [p for p, keys in names if any(query in key for key in keys)])


def undocumented_labs(catalog: list[dict]) -> list[str]:
    """Carpetas del repo con README que todavia no estan en commands.json."""
    known = {project["lab"] for project in catalog}
    return sorted(readme.parent.name for readme in LABS_DIR.glob("*/README.md") if readme.parent.name not in known)


def render(console: Console, projects: list[dict]) -> None:
    # Mismo ancho de columna en todos los proyectos para que las descripciones queden alineadas
    longest = max(len(usage) for project in projects for usage, _ in project["commands"])
    width = min(longest, console.width // 2)
    for project in projects:
        title = Text(project["name"], style="bold magenta")
        title.append(f"  {project['description']}", style="default not bold")
        console.print(title)

        location = str(LABS_DIR / project["lab"])
        if project.get("env"):
            location += f"  (conda activate {project['env']})"
        console.print(Text(location, style="bright_black"), soft_wrap=True)

        table = Table(box=None, show_header=False, padding=(0, 2, 0, 0))
        table.add_column(width=width, overflow="fold")
        table.add_column(overflow="fold")
        for usage, description in project["commands"]:
            table.add_row(Text(usage, style="cyan"), Text(description))
        console.print(table)
        console.print()


def to_json(projects: list[dict]) -> dict:
    return {"projects": [{
        "name": project["name"],
        "lab": project["lab"],
        "path": str(LABS_DIR / project["lab"]),
        "description": project["description"],
        "env": project.get("env"),
        "commands": [{"usage": usage, "description": description} for usage, description in project["commands"]],
    } for project in projects]}


def main() -> int:
    parser = argparse.ArgumentParser(prog="nameless", description="Guía de los comandos de python-labs.")
    parser.add_argument("projects", nargs="*", metavar="PROYECTO",
                        help="mostrar solo estos proyectos (comando o carpeta; acepta parte del nombre)")
    parser.add_argument("--json", action="store_true", help="imprime la guía como JSON")
    args = parser.parse_args()

    console = Console(highlight=False)
    err = Console(stderr=True, highlight=False)
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))

    projects = [] if args.projects else catalog
    for query in args.projects:
        found = find_projects(catalog, query)
        if not found:
            err.print(Text(f"Error: no existe el proyecto '{query}'. Disponibles: "
                           + ", ".join(project["name"] for project in catalog), style="red"))
            return 1
        projects += [project for project in found if project not in projects]

    if args.json:
        print(json.dumps(to_json(projects), ensure_ascii=False, indent=2))
    else:
        render(console, projects)

    if not args.projects:
        missing = undocumented_labs(catalog)
        if missing:
            err.print(Text(f"Sin documentar en commands.json: {', '.join(missing)}", style="yellow"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
