"""Fichiers de quiz : lecture, plafond de joueurs, vérification."""
import json
import re
import sys

from . import valeurs


SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
LETTERS = "ABCD"
DEFAULT_MAX_PLAYERS = 300  # plafond d'un quiz sans champ "max_joueurs"
LIMIT_MAX_PLAYERS = 500
THEME_RE = re.compile(r"^[A-Za-z0-9-]{1,64}$")
RESERVED = ("connexion", "deconnexion", "resultats")  # pris par les routes de /ecran/
# Longueurs conseillées (avertissement de `check`, jamais un refus) : au-delà, le texte tient encore à l'écran mais en
# petit ; mesuré en 1366×768 (runs F1 de la stabilisation) : une question de 140 signes et quatre réponses de 70 signes
# restent au premier ou au deuxième palier de taille.
CONSEIL_QUESTION = 140
CONSEIL_REPONSE = 70
OBSOLETES = {"jetons_par": "la cagnotte a été retirée, le champ est ignoré"}
REFUSED = set()  # refus de quiz déjà signalés : le fichier est relu à chaque requête


def max_players(quiz):
    """Plafond de joueurs du quiz (champ facultatif "max_joueurs") ; ValueError s'il est invalide."""
    value = quiz.get("max_joueurs", DEFAULT_MAX_PLAYERS)
    if type(value) is not int or not 1 <= value <= LIMIT_MAX_PLAYERS:  # type() : true n'est pas un nombre
        raise ValueError(f"max_joueurs doit être un nombre entier de 1 à {LIMIT_MAX_PLAYERS}, "
                         f"pas {json.dumps(value, ensure_ascii=False)}")
    return value


def check_theme(name):
    """ValueError si le thème n'est pas "" (le neutre) ni le nom d'un fichier de static/themes/."""
    if name == "":
        return
    if not isinstance(name, str) or not THEME_RE.fullmatch(name):
        raise ValueError(f"theme : {json.dumps(name, ensure_ascii=False)} n'est pas un nom de thème "
                         "(lettres, chiffres et tirets)")
    if not (valeurs.STATIC_DIR / "themes" / f"{name}.css").is_file():
        raise ValueError(f"theme : le fichier static/themes/{name}.css n'existe pas")


def check_name(slug):
    """ValueError si le nom du fichier est celui d'une page : le quiz serait masqué."""
    if slug in RESERVED:
        raise ValueError(f"le nom « {slug} » est réservé à une page de l'écran formateur, renommer le fichier")


def load_quiz(slug):
    """Lit quizzes/<slug>.json ; None si absent, fermé ou mal formé."""
    if not SLUG_RE.match(slug):
        return None
    path = valeurs.QUIZ_DIR / f"{slug}.json"
    try:
        quiz = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not quiz.get("open", True) or not quiz.get("questions"):
        return None
    try:
        check_name(slug)
        max_players(quiz)
        check_theme(quiz.get("theme", ""))
    except ValueError as exc:
        message = f"quiz {slug} refusé : {exc}"
        if message not in REFUSED:
            REFUSED.add(message)
            print(message, file=sys.stderr, flush=True)
        return None
    return quiz


def check():
    """Commande `check` : une ligne par fichier de quiz ; 1 si l'un d'eux est mal formé."""
    ok = True
    for path in sorted(valeurs.QUIZ_DIR.glob("*.json")):
        try:
            quiz = json.loads(path.read_text(encoding="utf-8"))
            check_name(path.stem)
            max_players(quiz)
            check_theme(quiz.get("theme", ""))
            avis = [f"{champ} : {raison}" for champ, raison in OBSOLETES.items() if champ in quiz]
            for n, q in enumerate(quiz["questions"], 1):
                assert q["q"] and 2 <= len(q["choix"]) <= 4, f"question {n} : 2 à 4 choix"
                assert q["bonne"] in LETTERS[:len(q["choix"])], f"question {n} : bonne réponse hors choix"
                if len(q["q"]) > CONSEIL_QUESTION:
                    avis.append(f"question {n} : {len(q['q'])} signes, {CONSEIL_QUESTION} conseillés au plus "
                                "(elle s'affichera en plus petit)")
                for lettre, choix in zip(LETTERS, q["choix"]):
                    if len(str(choix)) > CONSEIL_REPONSE:
                        avis.append(f"question {n}, réponse {lettre} : {len(str(choix))} signes, "
                                    f"{CONSEIL_REPONSE} conseillés au plus")
            print(f"ok  {path.stem} · {len(quiz['questions'])} questions")
            for ligne in avis:
                print(f"    attention : {ligne}")
        except (ValueError, KeyError, AssertionError) as exc:
            ok = False
            print(f"KO  {path.stem} : {exc}")
    return 0 if ok else 1
