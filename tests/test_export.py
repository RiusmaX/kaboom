"""tools/exporter.sh : réussit sur le dépôt, refuse un motif interdit."""
import os
import shutil
import struct
import subprocess
import unittest

from outils import ROOT, temp_dir


def ignorer(dossier, noms):
    """Ni git ni caches ; à la racine, ni les quiz ni les données de l'installation."""
    racine = {"quizzes", "data", "quiz.toml"} if dossier == str(ROOT) else set()
    return [n for n in noms if n in racine | {".git", "__pycache__"}]


def exporter(racine, dest, prives=None):
    env = {**os.environ, "KABOOM_MOTIFS_PRIVES": str(prives)} if prives else None
    return subprocess.run(["bash", str(racine / "tools" / "exporter.sh"), str(dest)],
                          capture_output=True, text=True, timeout=600, env=env)


# L'export lance lui-même les tests : pas d'export dans l'export.
@unittest.skipIf(os.environ.get("KABOOM_EXPORT") or os.name == "nt" or not shutil.which("git"), "bash et git requis")
class Export(unittest.TestCase):
    def test_reussit_avec_un_seul_commit(self):
        dest = temp_dir(self) / "export"
        r = exporter(ROOT, dest)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        journal = subprocess.run(["git", "-C", str(dest), "log", "--format=%s"], capture_output=True, text=True)
        self.assertEqual(journal.stdout, "Kaboom 1.0.0\n")
        for absent in ("quizzes", "data", "quiz.toml"):
            self.assertFalse((dest / absent).exists(), absent)
        self.assertEqual([p.name for p in (dest / "static" / "themes").iterdir()], ["exemple.css"])
        self.assertTrue(all(p.name.endswith(".exemple") for p in (dest / "deploy").iterdir()))

    def test_refuse_les_pieges(self):
        """Noms inventés : motif privé en UTF-16, PNG bavard, nom d'un quiz de la source, adresse inconnue."""
        dossier = temp_dir(self)
        copie = dossier / "copie"
        shutil.copytree(ROOT, copie, ignore=ignorer)
        prives = dossier / "motifs.txt"
        prives.write_text("zorglub-secret\n", encoding="utf-8")
        (copie / "docs" / "piege.md").write_bytes("voir zorglub-secret\n".encode("utf-16"))
        bloc = struct.pack(">I4s", 1, b"tEXt") + b"x" + bytes(4)
        png = (copie / "docs" / "images" / "02-connexion.png").read_bytes()
        (copie / "docs" / "images" / "piege.png").write_bytes(png[:33] + bloc + png[33:])
        (copie / "quizzes").mkdir()
        (copie / "quizzes" / "cours-imaginaire.json").write_text("{}", encoding="utf-8")
        (copie / "docs" / "cours-imaginaire.md").write_text(f"quelqu.un{'@'}domaine-invente.fr\n", encoding="utf-8")
        r = exporter(copie, dossier / "export", prives)
        self.assertNotEqual(r.returncode, 0)
        for attendu in ("docs/piege.md:", "piege.png: bloc tEXt", "docs/cours-imaginaire.md", "quelqu.un@"):
            self.assertIn(attendu, r.stderr)
        self.assertFalse((dossier / "export").exists())


if __name__ == "__main__":
    unittest.main()
