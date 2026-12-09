"""Parties en mémoire et sur disque : reprise après redémarrage, archive des résultats."""
import json
import threading
from datetime import datetime

from . import valeurs
from .fichiers import load_quiz
from .partie import NEIGHBOURS, Game


LOCK = threading.Lock()
GAMES = {}  # slug -> Game
NOT_ARCHIVED = NEIGHBOURS + ("rang_precedent", "points_question", "arrivee")  # le bilan sur disque ne change pas


def save(game):
    """Archive le classement final puis recopie l'état sur disque (écriture atomique).

    L'archive passe d'abord pour que le fichier de partie porte « archived » : après un redémarrage en
    phase fin, rien n'est archivé deux fois. Si l'archive échoue, l'état est écrit quand même.
    """
    try:
        if game.phase == "fin" and not game.archived:
            archive_results(game)
            game.archived = True
    finally:
        write_state(game)


def write_state(game):
    folder = valeurs.DATA_DIR / "parties"
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f"{game.slug}.json.tmp"
    tmp.write_text(json.dumps(game.dump(), ensure_ascii=False), encoding="utf-8")
    tmp.replace(folder / f"{game.slug}.json")


def archive_results(game):
    archive = valeurs.DATA_DIR / "resultats"
    archive.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(valeurs.PARIS).strftime("%Y-%m-%d-%H%M")
    rows = [{k: v for k, v in r.items() if k not in NOT_ARCHIVED} for r in game.ranking()]
    # Par question : quelles équipes ont trouvé (sert aux rappels et à la rétrospective)
    detail = []
    for i, q in enumerate(game.questions):
        answers = game.answers.get(str(i), {})
        detail.append({"numero": i + 1, "texte": q["q"], "bonne": q["bonne"],
                       "justes": sorted(game.teams[t] for t, l in answers.items() if l == q["bonne"] and t in game.teams)})
    (archive / f"{game.slug}-{stamp}.json").write_text(
        json.dumps({"quiz": game.slug, "titre": game.quiz.get("titre", ""), "date": stamp, "equipes": len(game.teams),
                    "classement": rows, "questions": detail}, ensure_ascii=False, indent=1),
        encoding="utf-8")


def get_game(slug):
    """La partie en cours pour ce quiz, rechargée depuis le disque au besoin."""
    quiz = load_quiz(slug)
    if quiz is None:
        GAMES.pop(slug, None)
        return None
    game = GAMES.get(slug)
    if game is None:
        saved = None
        try:
            saved = json.loads((valeurs.DATA_DIR / "parties" / f"{slug}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        game = GAMES[slug] = Game(slug, quiz, saved)
        if game.index >= len(game.questions):
            game.restart(keep_teams=True)
    return game
