"""Fichiers d'exemple livrés aux autres formateurs : quiz valides, rien de propre à une installation."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
QUIZ = RACINE / "exemples" / "quizzes"
# Génériques : empreinte de mot de passe, chemin d'une machine, adresse électronique réelle.
GENERIQUES = r"\$2[aby]\$|(?<![\w.~}-])/(home|Users|srv)/\w|[\w.+-]+@(?!(example|exemple)\.)[\w-]+\.[a-z]{2,}"
# Ligne de exemples/quiz.toml admise telle quelle : la mention voulue dans la version publique.
ADMISES = {'# mention = "proposé par Sergent.dev"   # ligne sous la saisie du code ; "" pour l\'enlever'}


def motifs(fichier):
    """Motifs génériques, plus ceux de l'installation s'ils existent (même fichier que tools/exporter.sh)."""
    yield GENERIQUES, ""
    prives = Path(os.environ.get("KABOOM_MOTIFS_PRIVES") or Path.home() / ".config" / "kaboom" / "motifs-interdits.txt")
    if not prives.is_file():
        return
    for ligne in prives.read_text(encoding="utf-8").splitlines():
        if not ligne or ligne.startswith("#"):
            continue
        motif, admis, retires = (ligne.split("\t") + ["", ""])[:3]
        if admis in ("", "-") or not re.search(admis, fichier):
            yield motif.replace("[^a-z]", r"[\W\d_]"), retires


class Exemples(unittest.TestCase):
    def test_check_accepte_les_trois_quiz(self):
        with tempfile.TemporaryDirectory() as dossier:
            reglages = Path(dossier) / "quiz.toml"  # vide : un quiz.toml posé à la racine ne compte pas
            reglages.write_text("", encoding="utf-8")
            r = subprocess.run([sys.executable, str(RACINE / "app" / "quiz.py"), "--config", str(reglages),
                                "--quizzes", str(QUIZ), "check"], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines(), ["ok  culture-numerique · 8 questions", "ok  essai · 2 questions",
                                                 "ok  reseau-bases · 8 questions"])

    def test_modes_annonces(self):
        solo = {p.stem: json.loads(p.read_text(encoding="utf-8"))["solo"] for p in QUIZ.glob("*.json")}
        self.assertEqual(solo, {"culture-numerique": False, "essai": True, "reseau-bases": True})

    def test_aucun_motif_interdit(self):
        fichiers = [p for p in (RACINE / "exemples").rglob("*") if p.is_file()]
        fichiers += sorted((RACINE / "deploy").glob("*.exemple"))
        self.assertEqual(len(fichiers), 6)
        for fichier in fichiers:
            nom = fichier.relative_to(RACINE).as_posix()
            lignes = fichier.read_text(encoding="utf-8").splitlines()
            for motif, retires in motifs(nom):
                for n, ligne in enumerate(lignes, 1):
                    if ligne not in ADMISES:
                        texte = re.sub(retires, "", ligne) if retires else ligne
                        self.assertIsNone(re.search(motif, texte, re.IGNORECASE), f"{nom}:{n} : {ligne}")


if __name__ == "__main__":
    unittest.main()
