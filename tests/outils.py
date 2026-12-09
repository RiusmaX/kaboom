"""Aides communes aux tests : application importée, dossiers jetables, quiz inventé."""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app" / "quiz.py"
TMP = Path(os.environ.get("QUIZ_TEST_DIR", Path(tempfile.gettempdir()) / "kaboom-tests"))
sys.path.insert(0, str(APP.parent))
from kaboom import acces, cli, fichiers, partie, serveur, stockage, valeurs  # noqa: E402,F401


def temp_dir(case, register=None):
    TMP.mkdir(parents=True, exist_ok=True)
    path = Path(tempfile.mkdtemp(prefix="test-", dir=TMP))
    (register or case.addCleanup)(shutil.rmtree, path, True)
    return path


def quiz_data(questions=3, **fields):
    """Quiz de test : la bonne réponse est toujours A."""
    return {"titre": "Essai", "duree": 30,
            "questions": [{"q": f"Question {i + 1} ?", "choix": ["Oui", "Non"], "bonne": "A"} for i in range(questions)],
            **fields}


def write_quiz(folder, slug, **fields):
    (folder / f"{slug}.json").write_text(json.dumps(quiz_data(**fields), ensure_ascii=False), encoding="utf-8")
