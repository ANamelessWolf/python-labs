"""El mismo reporte como JSON (para --json)."""
from __future__ import annotations

from datetime import datetime

from .report import human, percent
from .scanner import Node, ScanResult


def node_json(node: Node, parent_size: int) -> dict:
    return {
        "name": node.name,
        "path": node.path,
        "sizeBytes": node.size,
        "size": human(node.size),
        "percent": round(percent(node.size, parent_size), 2),
        "files": node.files,
        "folders": node.dirs,
        "cloudBytes": node.cloud,
        "errors": node.errors,
    }


def build(result: ScanResult, node: Node, limit: int | None, files: int) -> dict:
    children = node.sorted_children()
    shown = children if limit is None else children[:limit]
    disk = result.disk
    unaccounted = result.unaccounted()
    return {
        "path": node.path,
        "scannedAt": datetime.fromtimestamp(result.started).isoformat(timespec="seconds"),
        "seconds": round(result.seconds, 2),
        "sizeBytes": node.size,
        "size": human(node.size),
        "files": node.files,
        "folders": node.dirs,
        "cloudBytes": node.cloud,
        "cloud": human(node.cloud),
        "errors": node.errors,
        "looseFilesBytes": node.own,
        "looseFiles": node.own_files,
        "disk": None if disk is None else {
            "totalBytes": disk.total, "usedBytes": disk.used, "freeBytes": disk.free,
            "total": human(disk.total), "used": human(disk.used), "free": human(disk.free),
            "unaccountedBytes": unaccounted,
            "unaccounted": None if unaccounted is None else ("-" if unaccounted < 0 else "") + human(abs(unaccounted)),
        },
        "children": [node_json(c, node.size) for c in shown],
        "hiddenChildren": len(children) - len(shown),
        "largestFiles": [{"path": path, "sizeBytes": size, "size": human(size)}
                         for size, path in result.files_under(node, files)],
    }
