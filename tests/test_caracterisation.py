"""Caractérisation : une partie scriptée jouée contre le vrai serveur, comparée à caracterisation.json.

Boîte noire (lanceur app/quiz.py en sous-processus, aucun import du code) : le même test vaut avant et après un
remaniement. Réécrire la référence, seulement pour un changement voulu : CARACTERISATION_ECRIRE=1.
"""
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import unittest
from pathlib import Path

from outils import APP, temp_dir, write_quiz

REFERENCE = Path(__file__).with_name("caracterisation.json")
HEADERS = ("server", "content-type", "content-length", "cache-control", "content-security-policy", "connection",
           "set-cookie")
ADMIN = {"X-Quiz-Admin": "1"}
# une installation derrière un mandataire, avec sa marque et son thème
REGLAGES = """adresse_publique = "https://quiz.exemple.fr"
protection = "proxy"
[marque]
nom = "Mon école"
logo = "/static/icone-180.png"
mention = ""
theme = "exemple"
icone = "/static/icone-180.png"
icone_telephone = "/static/icone-180.png"
"""
DUREE = 100_000  # le bonus de vitesse reste à 200 tant que la partie scriptée dure moins de 250 s


class Caracterisation(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.root = temp_dir(self)
        self.quizzes, self.data = self.root / "quizzes", self.root / "data"
        self.quizzes.mkdir()
        self.data.mkdir()
        write_quiz(self.quizzes, "equipes", questions=2, duree=DUREE, code="abc123", jetons_par=1,
                   sous_titre="Sous-titre <b>", max_joueurs=3)
        write_quiz(self.quizzes, "solo", questions=2, duree=DUREE, solo=True, max_joueurs=3)
        write_quiz(self.quizzes, "ferme", open=False)
        write_quiz(self.quizzes, "trop", max_joueurs=0)
        (self.data / "code-ecran.txt").write_text("maitre9\n", encoding="utf-8")
        (self.root / "quiz.toml").write_text(REGLAGES, encoding="utf-8")
        self.log, self.tokens, self.proc = [], {}, None
        self.addCleanup(self.stop)

    # ---- serveur
    def start(self):
        for port in range(3490, 3500):
            with socket.socket() as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    probe.bind(("127.0.0.1", port))
                except OSError:
                    continue
            break
        self.port = port
        self.proc = subprocess.Popen([sys.executable, "-I", "-B", str(APP), "--config", str(self.root / "quiz.toml"),
                                      "--quizzes", str(self.quizzes), "--data", str(self.data), "serve", "--port", str(port)],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(self.proc.stdout.readline(), f"quiz sur http://127.0.0.1:{port}\n")

    def stop(self):
        if self.proc:
            self.proc.terminate()
            out, err = self.proc.communicate(timeout=10)
            self.proc = None
            return err

    # ---- normalisation
    def clean_text(self, text):
        for token, alias in self.tokens.items():
            text = text.replace(token, alias)
        text = text.replace(str(self.root), "<racine>")
        text = re.sub(r"\d{4}-\d\d-\d\d-\d{4}", "<horodatage>", text)
        text = re.sub(r"\d\d/\d\d/\d{4} à \d\d\u00a0h\u00a0\d\d", "<date>", text)
        text = re.sub(r'("(?:fin_ms|serveur_ms|deadline|restant)": ?)[0-9.]+', r'\1"<t>"', text)
        text = re.sub(r'("heure": ?)"\d\d:\d\d"', r'\1"<heure>"', text)
        return re.sub(r'("times": ?)(\{(?:[^{}]|\{[^{}]*\})*\})',
                      lambda m: m[1] + re.sub(r"(: ?)-?[0-9.]+", r'\1"<t>"', m[2]), text)

    def record(self, label, value):
        self.log.append([label, value])

    # ---- requêtes
    def call(self, method, path, body=None, headers=None, label="", keep=True):
        headers = dict(headers or {})
        if method == "POST":
            headers.setdefault("Content-Type", "application/json")
        raw = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request(method, path, body=raw, headers=headers)
        response = conn.getresponse()
        text = response.read().decode("utf-8")
        conn.close()
        got = {k.lower(): v for k, v in response.getheaders()}
        if keep:
            shown = self.clean_text(text)
            kept = {k: got[k] for k in HEADERS if k in got}
            if "<t>" in shown or "<heure>" in shown or "<horodatage>" in shown or "<date>" in shown:
                kept.pop("content-length", None)  # la longueur suit les valeurs masquées
            self.assertEqual(int(got.get("content-length", -1)), len(text.encode()))
            name = self.clean_text(f"{method} {path} {label}".strip())
            self.record(name, {"statut": response.status, "entetes": kept, "corps": shown.split("\n")})
        return response.status, got, text

    def get(self, path, headers=None, **kw):
        return self.call("GET", path, headers=headers, **kw)

    def post(self, path, body=None, headers=None, **kw):
        return self.call("POST", path, body, headers, **kw)

    def join(self, slug, name):
        status, _, text = self.post(f"/api/{slug}/rejoindre", {"nom": name}, keep=False)
        self.assertEqual(status, 200, text)
        token = json.loads(text)["jeton"]
        self.tokens[token] = f"<jeton{len(self.tokens) + 1}>"
        self.record(f"rejoindre {slug} {name}", self.clean_text(text))
        return token

    def disk(self, label):
        for path in sorted(self.data.rglob("*.json*")):
            self.record(self.clean_text(f"disque {label} {path.relative_to(self.data)}"),
                        self.clean_text(path.read_text(encoding="utf-8")).split("\n"))

    # ---- scénario
    def pages_and_errors(self):
        for path in ("/", "/equipes", "/solo", "/ferme", "/trop", "/inconnu", "/a/b/c", "/Majuscule"):
            self.get(path)
        for path in ("/ecran", "/ecran/equipes", "/ecran/equipes/etat"):
            self.get(path, label="sans en-tête")
        for path in ("/ecran/", "/ecran/equipes", "/ecran/equipes/etat", "/ecran/equipes/autre", "/ecran/inconnu",
                     "/ecran/resultats/absent", "/ecran/resultats/A.B"):
            self.get(path, ADMIN)
        for path in ("/animer/equipes", "/animer/equipes/etat", "/animer/equipes/autre", "/animer/inconnu",
                     "/animer", "/api/inconnu/etat", "/api/equipes/etat", "/api/equipes/etat?j=faux"):
            self.get(path)
        self.call("PUT", "/", keep=False)
        join = "/api/equipes/rejoindre"
        self.post(join, {"nom": "x"}, {"Content-Type": "text/plain"}, label="mauvais type")
        self.post(join, {"nom": "x"}, {"Origin": "https://ailleurs.example"}, label="autre origine")
        self.post(join, {"nom": "x"}, {"Sec-Fetch-Site": "cross-site"}, label="autre site")
        self.post(join, b"{pas du json", label="illisible")
        self.post(join, [1], label="liste")
        self.post(join, b"x" * 5000, label="trop long")
        self.post(join, {"nom": "  "}, {"Origin": "https://quiz.exemple.fr"}, label="nom vide, bonne origine")
        self.post("/api/inconnu/rejoindre", {"nom": "x"})
        self.post("/api/equipes/autre", {})
        self.post("/nulle/part", {})
        self.post("/ecran/equipes/action", {"action": "suivant"}, label="sans en-tête")
        self.post("/animer/equipes/action", {"action": "suivant"}, label="sans témoin")
        self.post("/ecran/inconnu/action", {"action": "suivant"}, ADMIN)
        self.post("/ecran/equipes/action", {"action": "danser"}, ADMIN, label="action inconnue")

    def play(self, slug, base, auth):
        action = f"{base}/{slug}/action"
        # une seule archive à la fois : deux parties dans la même minute partagent un nom de fichier, sinon non
        shutil.rmtree(self.data / "resultats", ignore_errors=True)
        a = self.join(slug, "Alpha")
        b = self.join(slug, "  Bravo   deux ")
        c = self.join(slug, "Charlie <i>")
        self.post(f"/api/{slug}/rejoindre", {"nom": "alpha"}, label="nom pris")
        self.post(f"/api/{slug}/rejoindre", {"nom": "Delta"}, label="quatrième")
        self.get(f"/api/{slug}/etat?j={a}", label="accueil")
        self.get(f"{base}/{slug}/etat", auth, label="accueil")
        self.post(f"/api/{slug}/repondre", {"jeton": a, "lettre": "A"}, label="avant la question")
        self.post(action, {"action": "suivant"}, auth, label="question 1")
        self.post(f"/api/{slug}/repondre", {"jeton": "faux", "lettre": "A"}, label="équipe inconnue")
        self.post(f"/api/{slug}/repondre", {"jeton": a, "lettre": "Z"}, label="lettre inconnue")
        self.post(f"/api/{slug}/repondre", {"jeton": a, "lettre": "A"}, label="a")
        self.post(f"/api/{slug}/repondre", {"jeton": b, "lettre": "B"}, label="b")
        self.get(f"{base}/{slug}/etat", auth, label="question en cours")
        self.disk(f"{slug} en question")
        self.stop()
        self.start()
        self.get(f"/api/{slug}/etat?j={b}", label="après redémarrage")
        self.post(f"/api/{slug}/repondre", {"jeton": c, "lettre": "A"}, label="c, tout le monde a répondu")
        self.get(f"{base}/{slug}/etat", auth, label="fermée")
        self.post(action, {"action": "suivant"}, auth, label="révélation 1")
        for token in (a, b, c):
            self.get(f"/api/{slug}/etat?j={token}", label="révélation 1")
        self.post(action, {"action": "suivant"}, auth, label="question 2")
        self.post(f"/api/{slug}/repondre", {"jeton": a, "lettre": "A"}, label="a q2")
        self.post(f"/api/{slug}/repondre", {"jeton": b, "lettre": "A"}, label="b q2")
        self.post(action, {"action": "suivant"}, auth, label="révélation 2")
        self.get(f"/api/{slug}/etat?j={b}", label="révélation 2")
        self.post(action, {"action": "suivant"}, auth, label="fin")
        self.get(f"/api/{slug}/etat?j={a}", label="fin")
        self.disk(f"{slug} fin")
        self.get("/ecran/", ADMIN, label=f"après {slug}")
        for path in sorted((self.data / "resultats").glob(f"{slug}-*.json")):
            self.get(f"/ecran/resultats/{path.stem}", ADMIN)
        self.post(action, {"action": "retirer", "jeton": c}, auth, label="retirer c")
        self.get(f"/api/{slug}/etat?j={c}", label="retiré")
        self.post(action, {"action": "recommencer"}, auth, label="recommencer")
        self.post(action, {"action": "effacer"}, auth, label="effacer")
        self.disk(f"{slug} effacé")

    def short_code(self):
        url = "/animer/equipes/code"
        self.post("/animer/inconnu/code", {"code": "x"})
        self.post(url, {"code": "faux"}, label="faux")
        cookies = []
        for code in (" abc 123 ", "MAITRE9"):
            _, got, _ = self.post(url, {"code": code}, label=code)
            cookies.append(got["set-cookie"].split(";")[0])
        auth = {"Cookie": "autre=1; " + cookies[0]}
        self.get("/animer/equipes", auth, label="avec témoin")
        self.get("/animer/equipes/etat", {"Cookie": cookies[1]}, label="témoin maître")
        self.get("/animer/equipes/autre", auth, label="avec témoin")
        self.get("/animer/solo/etat", auth, label="témoin d'un autre quiz")
        self.get("/ecran/equipes/etat", auth, label="témoin refusé sur /ecran")
        for i in range(11):
            self.post(url, {"code": "faux"}, {"X-Forwarded-For": "2001:db8::1"}, label=f"essai {i + 1}")
        self.post(url, {"code": "abc123"}, {"X-Forwarded-For": "2001:db8::2"}, label="même /64 bloqué")
        self.post(url, {"code": "abc123"}, {"X-Forwarded-For": "198.51.100.7"}, label="autre client")
        return auth

    def command_line(self):
        (self.quizzes / "casse.json").write_text('{"questions": [{"q": "?", "choix": ["a"], "bonne": "A"}]}')
        env = dict(os.environ, COLUMNS="100")
        for args in (["--help"], ["serve", "--help"], ["check", "--help"], [],
                     ["--quizzes", str(self.quizzes), "check"]):
            run = subprocess.run([sys.executable, "-I", "-B", str(APP), *args], capture_output=True, text=True,
                                 env=env, timeout=20)
            self.record(self.clean_text("commande " + " ".join(args)),
                        [run.returncode, self.clean_text(run.stdout).split("\n"),
                         self.clean_text(run.stderr).split("\n")])

    def test_reponses_identiques_a_la_reference(self):
        started = time.monotonic()
        self.start()
        self.pages_and_errors()
        self.play("equipes", "/ecran", ADMIN)
        cookie = self.short_code()
        self.play("solo", "/ecran", ADMIN)
        self.play("equipes", "/animer", cookie)
        self.record("journal d'erreur du serveur", self.clean_text(self.stop()).split("\n"))
        self.command_line()
        self.assertLess(time.monotonic() - started, 200)
        got = json.loads(json.dumps(self.log, ensure_ascii=False))
        if os.environ.get("CARACTERISATION_ECRIRE"):
            REFERENCE.write_text(json.dumps(got, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
        expected = json.loads(REFERENCE.read_text(encoding="utf-8"))
        for i, (want, have) in enumerate(zip(expected, got)):
            self.assertEqual(have, want, f"première différence à l'entrée {i}")
        self.assertEqual(len(got), len(expected))
