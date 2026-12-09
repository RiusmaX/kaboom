"""Réglages d'une installation : le fichier quiz.toml, contrôlé puis recopié dans `valeurs`.

Sans fichier, les valeurs par défaut s'appliquent. Une clé inconnue est refusée : une faute de frappe ne doit pas
laisser croire qu'un réglage est actif.
"""
import re
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

from . import valeurs
from .fichiers import check_theme
from .statiques import dans_static


FICHIER = valeurs.RACINE / "quiz.toml"
CLES = ("adresse_publique", "dossier_quiz", "dossier_donnees", "protection", "marque")
CLES_MARQUE = ("nom", "logo", "mention", "theme", "icone", "icone_telephone")
PROTECTIONS = ("motdepasse", "proxy")
HOTE_RE = re.compile(r"^(\[[0-9a-fA-F:.]+\]|[A-Za-z0-9_.-]+)(:[0-9]{1,5})?$")


class Erreur(Exception):
    """Réglage illisible ou invalide ; le message est destiné au formateur."""


def charger(chemin=None):
    """Applique le fichier donné, ou quiz.toml à côté de app/ s'il existe. Lève Erreur."""
    chemin = Path(chemin) if chemin else (FICHIER if FICHIER.exists() else None)
    contenu = {}
    if chemin:
        try:
            with open(chemin, "rb") as f:
                contenu = tomllib.load(f)
        except OSError as exc:
            raise Erreur(f"{chemin} : fichier illisible ({exc.strerror}).")
        except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
            raise Erreur(f"{chemin} : ce n'est pas du TOML valide ({exc}).")
    try:
        appliquer(contenu, chemin.resolve().parent if chemin else valeurs.RACINE)
    except Erreur as exc:
        raise Erreur(f"{chemin} : {exc}")


def appliquer(contenu, base):
    """Contrôle tout, puis écrit : un fichier refusé ne laisse rien à moitié réglé."""
    inconnues(contenu, CLES, "")
    marque = contenu.get("marque", {})
    if not isinstance(marque, dict):
        raise Erreur("marque doit être une section [marque].")
    inconnues(marque, CLES_MARQUE, "marque.")
    adresse = adresse_publique(texte(contenu, "adresse_publique", ""))
    protection = texte(contenu, "protection", "motdepasse")
    if protection not in PROTECTIONS:
        raise Erreur(f'protection : "{protection}" n\'existe pas (valeurs possibles : "motdepasse", "proxy").')
    dossiers = [base / Path(texte(contenu, cle, "") or valeurs.RACINE / defaut).expanduser()
                for cle, defaut in (("dossier_quiz", "quizzes"), ("dossier_donnees", "data"))]
    nom = texte(marque, "nom", valeurs.NOM_DEFAUT, "marque.")
    if not nom.strip():
        raise Erreur("marque.nom ne peut pas être vide.")
    logo = texte(marque, "logo", "", "marque.")
    if logo and (not logo.startswith("/static/") or ".." in logo or dans_static(logo.removeprefix("/static/")) is None):
        raise Erreur('marque.logo doit désigner un fichier du dossier static, par exemple "/static/logo.png".')
    mention = texte(marque, "mention", valeurs.MENTION_DEFAUT, "marque.")
    theme = texte(marque, "theme", "", "marque.")
    icone = fichier_icone(marque, "icone", (".png", ".svg", ".ico")) or valeurs.ICONE_DEFAUT
    # les téléphones veulent un PNG : sans réglage propre, l'icône posée si c'en est un, sinon la neutre
    icone_tel = (fichier_icone(marque, "icone_telephone", (".png",))
                 or (icone if icone.endswith(".png") else valeurs.ICONE_TEL_DEFAUT))
    try:
        check_theme(theme)
    except ValueError as exc:
        raise Erreur(f"marque.{exc}.")

    valeurs.ADRESSE, valeurs.PROTECTION = adresse, protection
    valeurs.QUIZ_DIR, valeurs.DATA_DIR = dossiers
    valeurs.MARQUE_NOM, valeurs.MARQUE_LOGO, valeurs.MARQUE_MENTION = nom, logo, mention
    valeurs.THEME = theme
    valeurs.ICONE, valeurs.ICONE_TEL = icone, icone_tel


def fichier_icone(marque, cle, types):
    """Un fichier présent dans static/, d'un des types donnés ; "" si le réglage n'est pas posé."""
    valeur = texte(marque, cle, "", "marque.")
    if not valeur:
        return ""
    chemin = dans_static(valeur.removeprefix("/static/"))
    if (not valeur.startswith("/static/") or ".." in valeur or not valeur.endswith(types)
            or chemin is None or not chemin.is_file()):
        raise Erreur(f'marque.{cle} : "{valeur}" doit être un fichier {" ou ".join(types)} présent dans le dossier static, '
                     f'par exemple "/static/mon-icone.png".')
    return valeur


def inconnues(table, permises, prefixe):
    for cle in table:
        if cle not in permises:
            raise Erreur(f"réglage inconnu : {prefixe}{cle} (possibles : {', '.join(permises)}).")


def texte(table, cle, defaut, prefixe=""):
    valeur = table.get(cle, defaut)
    if not isinstance(valeur, str):
        raise Erreur(f"{prefixe}{cle} doit être un texte entre guillemets.")
    return valeur


def adresse_publique(valeur):
    """"https://quiz.exemple.fr" (sans chemin), ou "" si non posée."""
    if not valeur:
        return ""
    refus = f'adresse_publique : "{valeur}" n\'est pas une adresse comme "https://quiz.exemple.fr".'
    try:
        url = urlsplit(valeur.rstrip("/"))
    except ValueError:
        raise Erreur(refus)
    if url.scheme not in ("http", "https") or not HOTE_RE.match(url.netloc) or url.path or url.query or url.fragment:
        raise Erreur(refus)
    # le navigateur écrit l'origine en minuscules et sans le port habituel
    netloc = url.netloc.lower().removesuffix(":443" if url.scheme == "https" else ":80")
    return f"{url.scheme}://{netloc}"
