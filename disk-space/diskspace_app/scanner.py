"""Escaneo de carpetas: arma un arbol en memoria con el tamano de cada carpeta.

Solo se guardan carpetas (no archivos) para que un disco completo quepa en memoria; de los archivos se guarda
un ranking de los mas grandes. Los enlaces simbolicos y las junctions no se siguen (si no, se contarian dos veces).

Los tamanos son "tamano en disco":
- Archivos solo en la nube (OneDrive "disponible en linea") no ocupan disco: se cuentan aparte en `cloud`.
- Archivos dispersos (sparse, p. ej. discos de emuladores) y comprimidos por NTFS se miden con
  GetCompressedFileSizeW, que regresa lo que de verdad ocupan.
"""
from __future__ import annotations

import heapq
import os
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

TOP_FILES = 500          # archivos grandes que se recuerdan por escaneo
MAX_ERRORS = 200         # rutas con error que se recuerdan
SCAN_WORKERS = 8

# Atributos de archivo de Windows (st_file_attributes)
ATTR_SPARSE = 0x200
ATTR_COMPRESSED = 0x800
ATTR_OFFLINE = 0x1000
ATTR_RECALL_ON_DATA_ACCESS = 0x400000      # placeholder de OneDrive / archivos a pedido
ATTR_CLOUD = ATTR_OFFLINE | ATTR_RECALL_ON_DATA_ACCESS
ATTR_REAL_SIZE = ATTR_SPARSE | ATTR_COMPRESSED


class Node:
    __slots__ = ("name", "path", "parent", "children", "own", "own_files", "own_cloud", "own_errors", "links",
                 "size", "files", "dirs", "cloud", "errors")

    def __init__(self, name: str, path: str, parent: Node | None = None):
        self.name = name
        self.path = path
        self.parent = parent
        self.children: list[Node] = []
        # Solo de esta carpeta (archivos que estan directamente en ella)
        self.own = 0          # bytes en disco
        self.own_files = 0
        self.own_cloud = 0    # bytes de archivos que solo estan en la nube
        self.own_errors = 0   # carpetas/archivos que no se pudieron leer
        self.links = 0        # enlaces/junctions omitidos
        # De todo el subarbol (lo calcula aggregate)
        self.size = 0
        self.files = 0
        self.dirs = 0
        self.cloud = 0
        self.errors = 0

    def sorted_children(self) -> list[Node]:
        return sorted(self.children, key=lambda n: n.size, reverse=True)


@dataclass
class DiskUsage:
    total: int
    used: int
    free: int


@dataclass
class ScanResult:
    root: Node
    started: float
    seconds: float
    top_files: list[tuple[int, str]] = field(default_factory=list)   # (bytes, ruta), de mayor a menor
    error_paths: list[str] = field(default_factory=list)
    disk: DiskUsage | None = None

    def files_under(self, node: Node, limit: int) -> list[tuple[int, str]]:
        prefix = node.path.rstrip("\\/").lower() + os.sep
        return [f for f in self.top_files if f[1].lower().startswith(prefix)][:limit]

    def unaccounted(self) -> int | None:
        """Usado en la unidad - encontrado por el escaneo (solo si se escaneo la raiz de la unidad).

        Positivo: espacio que el escaneo no ve (sistema, sin permiso, puntos de restauracion).
        Negativo: el escaneo cuenta de mas (hard links, p. ej. C:\\Windows\\WinSxS).
        """
        if self.disk is None or not is_drive_root(self.root.path):
            return None
        return self.disk.used - self.root.size


class Progress:
    """Contadores compartidos entre hilos; solo se usan para mostrar avance (no necesitan ser exactos)."""

    def __init__(self):
        self.files = 0
        self.dirs = 0
        self.bytes = 0
        self.current = ""


class ScanError(Exception):
    pass


def normalize_path(raw: str) -> str:
    raw = raw.strip().strip('"')
    if len(raw) == 2 and raw[1] == ":":       # "C:" es la carpeta actual de C:, no la raiz
        raw += "\\"
    return os.path.abspath(raw)


def is_drive_root(path: str) -> bool:
    p = Path(path)
    return p.parent == p


def disk_usage(path: str) -> DiskUsage | None:
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return None
    return DiskUsage(usage.total, usage.used, usage.free)


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _get_compressed = _kernel32.GetCompressedFileSizeW
    _get_compressed.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    _get_compressed.restype = wintypes.DWORD

    def allocated_size(path: str) -> int | None:
        """Bytes que de verdad ocupa un archivo disperso o comprimido; None si no se pudo leer."""
        if len(path) >= 260 and not path.startswith("\\\\?\\"):
            path = "\\\\?\\" + path
        high = wintypes.DWORD(0)
        ctypes.set_last_error(0)
        low = _get_compressed(path, ctypes.byref(high))
        if low == 0xFFFFFFFF and ctypes.get_last_error() != 0:
            return None
        return (high.value << 32) + low
else:
    def allocated_size(path: str) -> int | None:
        try:
            return os.stat(path, follow_symlinks=False).st_blocks * 512
        except (OSError, AttributeError):
            return None


def file_sizes(entry: os.DirEntry) -> tuple[int, int]:
    """(bytes en disco, bytes solo en la nube) de un archivo."""
    st = entry.stat(follow_symlinks=False)
    attrs = getattr(st, "st_file_attributes", 0)
    if attrs & ATTR_CLOUD:
        return 0, st.st_size
    if attrs & ATTR_REAL_SIZE:
        real = allocated_size(entry.path)
        if real is not None:
            return real, 0
    return st.st_size, 0


def _is_link(entry: os.DirEntry) -> bool:
    if entry.is_symlink():
        return True
    is_junction = getattr(entry, "is_junction", None)   # Python 3.12+
    return bool(is_junction and is_junction())


def _read_dir(node: Node, progress: Progress, top: list[tuple[int, str]], errors: list[str],
              lock: threading.Lock) -> list[Node]:
    """Lee una carpeta: suma sus archivos en node y regresa sus subcarpetas (ya agregadas a node.children)."""
    progress.current = node.path
    try:
        it = os.scandir(node.path)
    except OSError as exc:
        node.own_errors += 1
        with lock:
            if len(errors) < MAX_ERRORS:
                errors.append(f"{node.path}  ({exc.strerror or exc})")
        return []
    subdirs: list[Node] = []
    with it:
        for entry in it:
            try:
                if _is_link(entry):
                    node.links += 1
                    continue
                if entry.is_dir(follow_symlinks=False):
                    subdirs.append(Node(entry.name, entry.path, node))
                    continue
                size, cloud = file_sizes(entry)
            except OSError:
                node.own_errors += 1
                continue
            node.own += size
            node.own_cloud += cloud
            node.own_files += 1
            progress.files += 1
            progress.bytes += size
            if len(top) < TOP_FILES:
                heapq.heappush(top, (size, entry.path))
            elif size > top[0][0]:
                heapq.heapreplace(top, (size, entry.path))
    node.children.extend(subdirs)
    progress.dirs += len(subdirs)
    return subdirs


def _scan_subtree(start: Node, progress: Progress, errors: list[str], lock: threading.Lock) -> list[tuple[int, str]]:
    """Recorre start de forma iterativa y regresa sus archivos mas grandes (heap de minimos)."""
    top: list[tuple[int, str]] = []
    stack = [start]
    while stack:
        stack.extend(_read_dir(stack.pop(), progress, top, errors, lock))
    return top


def aggregate_one(node: Node) -> None:
    """Recalcula los totales de este nodo (sus hijos ya estan al dia)."""
    children = node.children
    node.size = node.own + sum(c.size for c in children)
    node.files = node.own_files + sum(c.files for c in children)
    node.dirs = len(children) + sum(c.dirs for c in children)
    node.cloud = node.own_cloud + sum(c.cloud for c in children)
    node.errors = node.own_errors + sum(c.errors for c in children)


def aggregate(root: Node) -> None:
    """Calcula los totales de todo el arbol (post-orden, sin recursion)."""
    order: list[Node] = []
    stack = [root]
    while stack:
        node = stack.pop()
        order.append(node)
        stack.extend(node.children)
    for node in reversed(order):           # los hijos siempre se procesan antes que su padre
        aggregate_one(node)


def scan(path: str, progress: Progress | None = None, workers: int = SCAN_WORKERS) -> ScanResult:
    """Escanea path. Las subcarpetas de primer nivel se reparten entre varios hilos."""
    progress = progress or Progress()
    started = time.time()
    t0 = time.perf_counter()
    if not os.path.isdir(path):
        raise ScanError(f"'{path}' no es una carpeta.")
    name = path if is_drive_root(path) else os.path.basename(path.rstrip("\\/"))
    root = Node(name, path)
    errors: list[str] = []
    lock = threading.Lock()
    top: list[tuple[int, str]] = []

    subdirs = _read_dir(root, progress, top, errors, lock)
    if root.own_errors and not subdirs and not root.own_files:
        raise ScanError(f"No se pudo leer '{path}': {errors[0] if errors else 'sin acceso'}")

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        heaps = list(pool.map(lambda child: _scan_subtree(child, progress, errors, lock), subdirs))
    for heap in heaps:
        top.extend(heap)
    top.sort(key=lambda f: f[0], reverse=True)
    aggregate(root)
    return ScanResult(root=root, started=started, seconds=time.perf_counter() - t0, top_files=top[:TOP_FILES],
                      error_paths=errors, disk=disk_usage(path))


def rescan(result: ScanResult, node: Node, progress: Progress | None = None) -> Node:
    """Vuelve a escanear una carpeta y la reemplaza en el arbol, ajustando el tamano de sus ancestros."""
    fresh = scan(node.path, progress)
    new = fresh.root
    new.name = node.name
    new.parent = node.parent
    if node.parent is None:
        result.root = new
        result.disk, result.seconds, result.started = fresh.disk, fresh.seconds, fresh.started
    else:
        siblings = node.parent.children
        siblings[siblings.index(node)] = new
        parent = node.parent
        while parent is not None:
            aggregate_one(parent)
            parent = parent.parent
    prefix = node.path.rstrip("\\/").lower() + os.sep
    kept = [f for f in result.top_files if not f[1].lower().startswith(prefix)]
    result.top_files = sorted(kept + fresh.top_files, key=lambda f: f[0], reverse=True)[:TOP_FILES]
    result.error_paths = [e for e in result.error_paths if not e.lower().startswith(prefix)] + fresh.error_paths
    return new


def find_node(root: Node, path: str) -> Node | None:
    """Busca la carpeta path dentro del arbol (sin distinguir mayusculas)."""
    target = os.path.normcase(os.path.abspath(path)).rstrip("\\/")
    base = os.path.normcase(root.path).rstrip("\\/")
    if target == base:
        return root
    if not target.startswith(base + os.sep):
        return None
    node = root
    for part in target[len(base) + 1:].split(os.sep):
        match = next((c for c in node.children if c.name.lower() == part.lower()), None)
        if match is None:
            return None
        node = match
    return node
