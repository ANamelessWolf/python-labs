"""PHOTO: mejora fotos (una carpeta o un archivo) con modelos de IA locales. Ver README.md.

    python -m photo_enhancer download-models
    python -m photo_enhancer run "D:\\fotos" --dry-run
    python -m photo_enhancer faces "D:\\fotos\\foto.jpg" --compare
"""
import sys

from photo_enhancer.cli import main

if __name__ == "__main__":
    sys.exit(main())
