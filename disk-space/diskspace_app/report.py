"""Reporte en consola (rich): resumen de la carpeta y sus subcarpetas ordenadas por tamano."""
from __future__ import annotations

from datetime import datetime

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .scanner import Node, ScanResult

BAR_WIDTH = 24
OWN_FILES_LABEL = "[archivos sueltos]"


def human(size: int | float) -> str:
    """Tamano en unidades binarias (como el Explorador de Windows): 1.82 TB, 512.0 MB."""
    size = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:,.0f} {unit}" if unit == "B" else f"{size:,.2f} {unit}"
        size /= 1024
    return f"{size:,.2f} PB"


def percent(part: int, whole: int) -> float:
    return part * 100 / whole if whole else 0.0


def bar(pct: float, width: int = BAR_WIDTH) -> Text:
    filled = round(pct * width / 100)
    color = "red" if pct >= 40 else "yellow" if pct >= 15 else "green"
    return Text("█" * filled, style=color) + Text("░" * (width - filled), style="grey35")


def summary_panel(result: ScanResult, node: Node) -> Panel:
    lines = Text()
    lines.append("En disco: ", style="bold")
    lines.append(human(node.size), style="bold cyan")
    lines.append(f"   ({node.size:,} bytes)\n", style="grey50")
    lines.append("Contenido: ", style="bold")
    lines.append(f"{node.files:,} archivos · {node.dirs:,} carpetas\n")

    root = result.root
    if node is not root:
        lines.append("Del escaneo: ", style="bold")
        lines.append(f"{percent(node.size, root.size):.1f}% de {human(root.size)}\n")

    unaccounted = result.unaccounted()
    if result.disk and node is root:
        disk = result.disk
        lines.append("Unidad:   ", style="bold")
        lines.append(f"{human(disk.used)} usados de {human(disk.total)} · {human(disk.free)} libres "
                     f"({percent(disk.used, disk.total):.1f}% lleno)\n")
        if unaccounted is not None and unaccounted >= 0:
            style = "bold red" if percent(unaccounted, disk.used) >= 5 else "grey50"
            lines.append("Sin contabilizar: ", style="bold")
            lines.append(human(unaccounted), style=style)
            lines.append("  (archivos de sistema, puntos de restauración, carpetas sin permiso…)\n", style="grey50")
        elif unaccounted is not None:
            lines.append("Contado de más: ", style="bold")
            lines.append(human(-unaccounted), style="grey50")
            lines.append("  (hard links, p. ej. Windows\\WinSxS, se cuentan más de una vez)\n", style="grey50")

    if node.cloud:
        lines.append("Solo en la nube: ", style="bold")
        lines.append(human(node.cloud), style="magenta")
        lines.append("  (OneDrive \"disponible en línea\": no ocupa disco, no se suma al tamaño)\n", style="grey50")

    if node.errors:
        lines.append("Sin acceso: ", style="bold yellow")
        lines.append(f"{node.errors:,} elementos no se pudieron leer (corre como administrador para incluirlos)\n",
                     style="yellow")
    scanned = datetime.fromtimestamp(result.started).strftime("%Y-%m-%d %H:%M")
    lines.append(f"Escaneado {scanned} en {result.seconds:,.1f} s", style="grey50")
    return Panel(lines, title=f"[bold]{node.path}", title_align="left", border_style="cyan")


def folder_table(node: Node, limit: int | None) -> tuple[Table, list[Node]]:
    """Tabla de subcarpetas de node. Regresa la tabla y la lista de carpetas en el orden numerado."""
    children = node.sorted_children()
    shown = children if limit is None else children[:limit]
    table = Table(show_edge=False, header_style="bold", pad_edge=False, expand=False)
    table.add_column("#", justify="right", style="bold cyan")
    table.add_column("Carpeta", overflow="ellipsis", no_wrap=True, max_width=60)
    table.add_column("Tamaño", justify="right")
    table.add_column("%", justify="right")
    table.add_column("", no_wrap=True)
    table.add_column("Archivos", justify="right", style="grey62")
    with_cloud = node.cloud > 0
    if with_cloud:
        table.add_column("En la nube", justify="right", style="magenta")

    rows = [(i, Text(c.name + ("  ⚠" if c.errors else "")), c.size, c.files, c.cloud)
            for i, c in enumerate(shown, start=1)]
    if node.own_files:
        rows.append((0, Text(OWN_FILES_LABEL, style="italic grey70"), node.own, node.own_files, node.own_cloud))
        rows.sort(key=lambda r: r[2], reverse=True)

    for index, name, size, files, cloud in rows:
        pct = percent(size, node.size)
        cells = [str(index) if index else "", name, human(size), f"{pct:.1f}", bar(pct), f"{files:,}"]
        if with_cloud:
            cells.append(human(cloud) if cloud else "")
        table.add_row(*cells)

    hidden = children[len(shown):]
    if hidden:
        hidden_size = sum(c.size for c in hidden)
        cells = ["", Text(f"… {len(hidden):,} carpetas más", style="grey50"), human(hidden_size),
                 f"{percent(hidden_size, node.size):.1f}", "", ""]
        if with_cloud:
            cells.append("")
        table.add_row(*cells)
    return table, shown


def files_table(files: list[tuple[int, str]], node: Node) -> Table:
    table = Table(show_edge=False, header_style="bold", pad_edge=False, title=f"Archivos más grandes en {node.path}",
                  title_justify="left", title_style="bold")
    table.add_column("Tamaño", justify="right", style="cyan")
    table.add_column("Archivo", overflow="fold")
    prefix_len = len(node.path.rstrip("\\/")) + 1
    for size, path in files:
        table.add_row(human(size), path[prefix_len:])
    return table


def print_view(console: Console, result: ScanResult, node: Node, limit: int | None) -> list[Node]:
    console.print(summary_panel(result, node))
    if not node.children and not node.own_files:
        console.print("[grey50](carpeta vacía)")
        return []
    table, shown = folder_table(node, limit)
    console.print(table)
    return shown
