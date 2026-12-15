r"""DISKSPACE: calcula cuanto ocupa una unidad o carpeta y navega sus subcarpetas para encontrar donde se va el espacio.

Uso:
    python diskspace.py C:                 escanea C:\ y abre el navegador interactivo
    python diskspace.py "D:\Juegos" -n 40  muestra hasta 40 subcarpetas
    python diskspace.py C: --save          escanea y guarda el resultado en cache/C.json.gz
    python diskspace.py --load             abre el ultimo escaneo guardado (sin volver a escanear)
    python diskspace.py --load C:\Users    abre el ultimo escaneo guardado directamente en C:\Users
    python diskspace.py C:\Users --json    resultado en JSON
"""
import sys

from diskspace_app.cli import main

if __name__ == "__main__":
    sys.exit(main())
