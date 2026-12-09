"""Mode "motdepasse" : empreinte du mot de passe dans data/, sessions de l'écran formateur en mémoire."""
import hashlib
import hmac
import json
import os
import secrets
import time

from . import valeurs


COOKIE = "quiz_formateur"
DUREE = 12 * 3600
SESSIONS = {}  # jeton de session -> (heure de fin, mot de passe en vigueur) ; un redémarrage déconnecte tout le monde
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # sans i, l, o, 0 ni 1 : se recopie sans hésiter
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}  # ~16 Mo et quelques dizaines de ms par essai
MINIMUM = 10


def fichier():
    return valeurs.DATA_DIR / "formateur.json"


def fichier_initial():
    """Le mot de passe du premier lancement sans terminal, en clair jusqu'à la première connexion."""
    return valeurs.DATA_DIR / "motdepasse-initial.txt"


def ecrire_prive(chemin, texte):
    """Fichier neuf, lisible du seul compte qui fait tourner le service."""
    chemin.unlink(missing_ok=True)
    with os.fdopen(os.open(chemin, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        f.write(texte)


def tirer():
    """Quatre groupes de quatre signes, environ 79 bits."""
    return "-".join("".join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(4))


def empreinte(mot, sel):
    return hashlib.scrypt(mot.encode("utf-8", "replace"), salt=sel, **SCRYPT)


def enregistrer(mot):
    """Ne garde que le sel et l'empreinte, lisibles du seul compte qui fait tourner le service.

    Efface le mot de passe initial, qui ne vaut plus.
    """
    valeurs.DATA_DIR.mkdir(parents=True, exist_ok=True)
    sel = secrets.token_bytes(16)
    tmp = fichier().with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    ecrire_prive(tmp, json.dumps({"sel": sel.hex(), "empreinte": empreinte(mot, sel).hex()}))
    tmp.replace(fichier())
    fichier_initial().unlink(missing_ok=True)


def lire():
    """(sel, empreinte), None si aucun mot de passe ; ValueError si le fichier est abîmé."""
    try:
        texte = fichier().read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        data = json.loads(texte)
        return bytes.fromhex(data["sel"]), bytes.fromhex(data["empreinte"])
    except (KeyError, TypeError):
        raise ValueError("empreinte illisible")


def verifier(mot):
    try:
        connu = lire()
    except (OSError, ValueError):
        return False
    return bool(connu) and hmac.compare_digest(empreinte(mot, connu[0]), connu[1])


def signature():
    """Change avec le mot de passe : les sessions ouvertes avant tombent."""
    try:
        return fichier().read_bytes()
    except OSError:
        return b""


def ouvrir():
    now = time.time()
    for jeton in [j for j, (fin, _) in list(SESSIONS.items()) if fin <= now]:
        del SESSIONS[jeton]
    jeton = secrets.token_urlsafe(32)
    SESSIONS[jeton] = (now + DUREE, signature())
    return jeton


def jetons(headers):
    for part in (headers.get("Cookie") or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE:
            yield value


def connecte(headers):
    for jeton in jetons(headers):
        session = SESSIONS.get(jeton)
        if session and session[0] > time.time() and session[1] == signature():
            return True
    return False


def fermer(headers):
    for jeton in jetons(headers):
        SESSIONS.pop(jeton, None)


def temoin(jeton, https):
    """L'en-tête Set-Cookie ; jeton vide : le navigateur efface le témoin."""
    secure = "; Secure" if https else ""
    return f"{COOKIE}={jeton}; Path=/; Max-Age={DUREE if jeton else 0}; HttpOnly{secure}; SameSite=Strict"
