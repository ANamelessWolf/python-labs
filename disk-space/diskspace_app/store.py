"""Guarda / carga un escaneo como JSON comprimido (.json.gz) para revisarlo despues sin volver a escanear.

El arbol se guarda plano (pre-orden, cada carpeta con el indice de su padre) para no depender de recursion.
"""
from __future__ import annotations

import gzip
import json
import os
from datetime import datetime
from pathlib import Path

from .scanner import DiskUsage, Node, ScanResult, aggregate

FORMAT_VERSION = 1
APP_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = APP_DIR / "cache"


def default_file(path: str) -> Path:
    """cache/C.json.gz para una unidad, cache/C_Users_migue.json.gz para una carpeta."""
    label = path.replace(":", "").strip("\\/").replace("\\", "_").replace("/", "_") or "root"
    return CACHE_DIR / f"{label}.json.gz"


def latest_file() -> Path | None:
    files = sorted(CACHE_DIR.glob("*.json.gz"), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None


def save(result: ScanResult, file: Path) -> Path:
    rows = []
    stack: list[tuple[Node, int]] = [(result.root, -1)]
    while stack:
        node, parent = stack.pop()
        index = len(rows)
        rows.append([parent, node.name, node.own, node.own_files, node.own_cloud, node.own_errors, node.links])
        stack.extend((child, index) for child in reversed(node.children))
    data = {
        "version": FORMAT_VERSION,
        "path": result.root.path,
        "scannedAt": datetime.fromtimestamp(result.started).isoformat(timespec="seconds"),
        "seconds": round(result.seconds, 2),
        "disk": vars(result.disk) if result.disk else None,
        "topFiles": result.top_files,
        "errors": result.error_paths,
        "nodes": rows,
    }
    file.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(file, "wt", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    return file


def load(file: Path) -> ScanResult:
    with gzip.open(file, "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    if data.get("version") != FORMAT_VERSION:
        raise ValueError(f"Formato de escaneo no soportado: {data.get('version')}")
    nodes: list[Node] = []
    for parent_index, name, own, own_files, own_cloud, own_errors, links in data["nodes"]:
        if parent_index < 0:
            node = Node(name, data["path"])
        else:
            parent = nodes[parent_index]
            node = Node(name, os.path.join(parent.path, name), parent)
            parent.children.append(node)
        node.own, node.own_files, node.own_cloud = own, own_files, own_cloud
        node.own_errors, node.links = own_errors, links
        nodes.append(node)
    root = nodes[0]
    aggregate(root)
    started = datetime.fromisoformat(data["scannedAt"]).timestamp()
    return ScanResult(root=root, started=started, seconds=data["seconds"],
                      top_files=[(size, path) for size, path in data["topFiles"]],
                      error_paths=data["errors"], disk=DiskUsage(**data["disk"]) if data["disk"] else None)
