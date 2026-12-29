"""Errores que se muestran al usuario sin traza."""


class ConfigError(Exception):
    """Opciones, modelos o archivos incorrectos: se detiene antes de empezar."""


class PhotoError(Exception):
    """Falla una foto: se anota y el lote sigue."""
