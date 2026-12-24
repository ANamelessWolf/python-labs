"""fb_tagged: descarga las fotos de Facebook en las que apareces etiquetado.

Uso (con Chrome ya abierto en modo depuracion y la sesion iniciada a mano, ver README.md):
    python fb_tagged.py --profile https://www.facebook.com/tu.perfil --dry-run
    python fb_tagged.py --profile https://www.facebook.com/tu.perfil --limit 3
    python fb_tagged.py --profile https://www.facebook.com/tu.perfil
    python fb_tagged.py --profile https://www.facebook.com/tu.perfil --write-metadata --me "Nombre Apellido"
"""
import sys

from fb_tagged_app.cli import main

if __name__ == "__main__":
    sys.exit(main())
