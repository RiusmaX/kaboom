"""Fichiers du dossier static, pour une installation sans serveur web devant (Caddy les sert sinon lui-même)."""
from urllib.parse import unquote

from . import valeurs


TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".html": "text/html; charset=utf-8", ".txt": "text/plain; charset=utf-8", ".svg": "image/svg+xml",
         ".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp", ".ico": "image/x-icon",
         ".woff2": "font/woff2"}


def dans_static(*names):
    """Le chemin static/<names…>, liens suivis ; None si la cible est hors du dossier ou le chemin impossible."""
    try:
        root = valeurs.STATIC_DIR.resolve()
        path = root.joinpath(*names).resolve()  # un nom absolu remplacerait la racine : contrôlé juste après
        return path if path.is_relative_to(root) else None
    except (OSError, ValueError):
        return None


def read(parts):
    """(contenu, type) du fichier static/<parts…> ; None s'il est absent, d'un type inconnu ou hors du dossier."""
    names = [unquote(p) for p in parts]
    if any(n.startswith(".") or "/" in n or "\\" in n or "\0" in n for n in names):
        return None
    path = dans_static(*names)
    try:
        if path is None or path.suffix not in TYPES or not path.is_file():
            return None
        return path.read_bytes(), TYPES[path.suffix]
    except OSError:  # nom trop long, droits
        return None
