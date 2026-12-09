"""Mode "motdepasse" (le défaut) joué contre le vrai serveur, puis les règles de session et de limite."""
import contextlib
import http.client
import io
import json
import re
import stat
import subprocess
import sys
import threading
import time
import unittest
from email.message import Message
from unittest import mock

from outils import APP, acces, cli, fichiers, temp_dir, valeurs, write_quiz
from kaboom import motdepasse, stockage

JSON = {"Content-Type": "application/json"}


def start(case, root, *extra):
    """Lance le serveur sans quiz.toml (ou avec `extra`), rend (processus, port)."""
    for port in range(3490, 3500):
        proc = subprocess.Popen([sys.executable, "-I", "-B", str(APP), *extra, "--quizzes", str(root / "quizzes"),
                                 "--data", str(root / "data"), "serve", "--port", str(port)],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        if proc.stdout.readline().startswith("quiz sur"):
            return proc, port
        proc.wait()
        proc.stdout.close()
    raise RuntimeError("aucun port libre de 3490 à 3499")


def stop(proc):
    proc.terminate()
    out = proc.communicate(timeout=10)[0]
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.root = temp_dir(self)
        (self.root / "quizzes").mkdir()
        write_quiz(self.root / "quizzes", "essai", code="ABCD")
        self.proc, self.port = start(self, self.root)
        self.printed = self.proc.stdout.readline() + self.proc.stdout.readline()
        self.initial = self.root / "data" / "motdepasse-initial.txt"
        self.password = self.initial.read_text(encoding="utf-8").strip()
        self.addCleanup(lambda: self.proc and stop(self.proc))

    def call(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request(method, path, None if body is None else json.dumps(body),
                     {**(JSON if body is not None else {}), **(headers or {})})
        response = conn.getresponse()
        text = response.read().decode()
        conn.close()
        return response, text

    def status(self, *args, **kwargs):
        return self.call(*args, **kwargs)[0].status

    def login(self, headers=None, password=None):
        return self.call("POST", "/ecran/connexion", {"motdepasse": password or self.password}, headers)[0]


class Serveur(Base):
    def test_premier_lancement_puis_second(self):
        self.assertRegex(self.password, r"^[a-z2-9]{4}(-[a-z2-9]{4}){3}$")
        stored = self.root / "data" / "formateur.json"
        self.assertEqual(stat.S_IMODE(stored.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.initial.stat().st_mode), 0o600)
        self.assertIn(str(self.initial), self.printed)
        self.assertNotIn(self.password, self.printed)
        for path in (self.root / "data").rglob("*"):
            if path.is_file() and path != self.initial:
                self.assertNotIn(self.password.encode(), path.read_bytes())
        before = stored.read_bytes()
        self.assertEqual(stop(self.proc), "")  # affiché une seule fois
        self.proc, self.port = start(self, self.root)
        self.assertTrue(self.initial.exists())  # un redémarrage ne l'efface pas
        self.assertEqual(self.login(password="pas-le-bon").status, 403)
        self.assertTrue(self.initial.exists())
        self.assertEqual(self.login().status, 200)
        self.assertFalse(self.initial.exists())
        self.assertEqual(stop(self.proc), "")
        self.proc = None
        self.assertEqual(stored.read_bytes(), before)

    def test_plafond_toutes_adresses_confondues(self):
        for i in range(30):
            self.assertEqual(self.login({"X-Forwarded-For": f"198.51.100.{i}"}, "faux").status, 403)
        response, body = self.call("POST", "/ecran/connexion", {"motdepasse": self.password},
                                   {"X-Forwarded-For": "203.0.113.9"})
        self.assertEqual(response.status, 429)
        self.assertIn("attendez une minute", body)

    def test_sans_session_et_en_tete_ignore(self):
        for headers in (None, {"X-Quiz-Admin": "1"}, {"Cookie": "quiz_formateur=invente"}):
            for path in ("/ecran/", "/ecran/essai", "/ecran/resultats/x"):
                response, _ = self.call("GET", path, headers=headers)
                self.assertEqual((response.status, response.getheader("Location")), (303, "/ecran/connexion"), path)
            self.assertEqual(self.status("GET", "/ecran/essai/etat", headers=headers), 403)
            self.assertEqual(self.status("POST", "/ecran/essai/action", {"action": "suivant"}, headers), 403)
            self.assertEqual(self.status("GET", "/animer/essai/etat", headers=headers), 403)

    def test_connexion_temoin_et_deconnexion(self):
        response, body = self.call("GET", "/ecran/connexion")
        self.assertEqual(response.status, 200)
        self.assertNotIn("style=", body)
        wrong = self.login(password="pas-le-bon")
        self.assertEqual((wrong.status, wrong.getheader("Set-Cookie")), (403, None))
        cookie = self.login().getheader("Set-Cookie")
        self.assertRegex(cookie, r"^quiz_formateur=[\w-]{43}; Path=/; Max-Age=43200; HttpOnly; SameSite=Strict$")
        session = {"Cookie": cookie.split(";")[0]}
        self.assertIn('id="deconnexion"', self.call("GET", "/ecran/", headers=session)[1])
        self.assertIn('id="deconnexion"', self.call("GET", "/ecran/essai", headers=session)[1])
        self.assertEqual(self.status("GET", "/ecran/connexion", headers=session), 303)
        self.assertEqual(self.status("POST", "/ecran/essai/action", {"action": "suivant"}, session), 200)
        out = self.call("POST", "/ecran/deconnexion", {}, session)[0]
        self.assertEqual(out.getheader("Set-Cookie"),
                         "quiz_formateur=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict")
        self.assertEqual(self.status("GET", "/ecran/essai/etat", headers=session), 403)

    def test_secure_en_https(self):
        origin = f"https://127.0.0.1:{self.port}"
        for headers in ({"Origin": origin}, {"X-Forwarded-Proto": "https"}):
            self.assertIn("; HttpOnly; Secure; SameSite=Strict", self.login(headers).getheader("Set-Cookie"))

    def test_origine_refusee(self):
        for headers in ({"Origin": "https://piege.exemple"}, {"Sec-Fetch-Site": "cross-site"},
                        {"Content-Type": "application/x-www-form-urlencoded"}):
            response = self.login(headers)
            self.assertEqual((response.status, response.getheader("Set-Cookie")), (403, None), headers)

    def test_limite_par_visiteur_derriere_un_mandataire_local(self):
        first, other = {"X-Forwarded-For": "198.51.100.1"}, {"X-Forwarded-For": "203.0.113.9"}
        for _ in range(10):
            self.assertEqual(self.login(first, "faux").status, 403)
            self.assertEqual(self.status("POST", "/animer/essai/code", {"code": "ZZZZ"}, first), 403)
        self.assertEqual(self.login(first).status, 429)  # même le bon
        self.assertEqual(self.status("POST", "/animer/essai/code", {"code": "ABCD"}, first), 429)
        self.assertEqual(self.login(other).status, 200)
        self.assertEqual(self.status("POST", "/animer/essai/code", {"code": "ABCD"}, other), 200)
        forged = {"X-Forwarded-For": "192.0.2.77, 198.51.100.1"}  # seule la dernière adresse compte
        self.assertEqual(self.login(forged).status, 429)

    def test_temoin_du_code_court_secure_en_https_seulement(self):
        def cookie(headers=None):
            return self.call("POST", "/animer/essai/code", {"code": "ABCD"}, headers)[0].getheader("Set-Cookie")

        self.assertTrue(cookie().endswith("; HttpOnly; SameSite=Strict"))
        for headers in ({"Origin": f"https://127.0.0.1:{self.port}"}, {"X-Forwarded-Proto": "https"}):
            self.assertTrue(cookie(headers).endswith("; HttpOnly; Secure; SameSite=Strict"), headers)

    def test_code_court_inchange(self):
        response = self.call("POST", "/animer/essai/code", {"code": "abcd"})[0]
        self.assertEqual(response.status, 200)
        screen = self.call("GET", "/animer/essai", headers={"Cookie": response.getheader("Set-Cookie").split(";")[0]})
        self.assertEqual(screen[0].status, 200)
        self.assertNotIn("deconnexion", screen[1])


class Regles(unittest.TestCase):
    def setUp(self):
        data = temp_dir(self) / "data"
        for target, name, value in ((valeurs, "DATA_DIR", data), (valeurs, "PROTECTION", "motdepasse"),
                                    (valeurs, "QUIZ_DIR", data), (valeurs, "ADRESSE", "")):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(acces, "global_block", 0.0)
        patch.start()
        self.addCleanup(patch.stop)
        for table in (motdepasse.SESSIONS, acces.LOGIN_FAILS, acces.GLOBAL_FAILS):
            table.clear()
            self.addCleanup(table.clear)
        motdepasse.enregistrer("un-mot-de-passe")

    def cookie(self, token):
        return {"Cookie": f"quiz_formateur={token}"}

    def test_expiration_apres_12_heures(self):
        token = acces.open_with_password("a", "un-mot-de-passe")
        now = time.time()
        with mock.patch.object(time, "time", return_value=now + 12 * 3600 - 5):
            self.assertTrue(acces.is_admin(self.cookie(token)))
        with mock.patch.object(time, "time", return_value=now + 12 * 3600 + 5):
            self.assertFalse(acces.is_admin(self.cookie(token)))

    def test_changer_de_mot_de_passe_ferme_les_sessions(self):
        token = acces.open_with_password("a", "un-mot-de-passe")
        motdepasse.enregistrer("un-autre-mot-de-passe")
        self.assertFalse(acces.is_admin(self.cookie(token)))

    def test_la_limite_se_leve_apres_10_minutes(self):
        for _ in range(10):
            self.assertIsNone(acces.open_with_password("a", "faux"))
        with self.assertRaises(acces.TooManyTries):
            acces.open_with_password("a", "un-mot-de-passe")
        self.assertIsNotNone(acces.open_with_password("b", "un-mot-de-passe"))
        with mock.patch.object(time, "time", return_value=time.time() + 601):
            self.assertIsNotNone(acces.open_with_password("a", "un-mot-de-passe"))

    def test_plafond_global_dure_une_minute(self):
        now = time.time()
        with mock.patch.object(time, "time", return_value=now):
            for _ in range(5):  # un essai juste ne compte pas
                self.assertIsNotNone(acces.open_with_password("juste", "un-mot-de-passe"))
            for i in range(30):
                self.assertIsNone(acces.open_with_password(str(i), "faux"))
            with self.assertRaises(acces.TooManyLogins):
                acces.open_with_password("neuf", "un-mot-de-passe")
        with mock.patch.object(time, "time", return_value=now + 59):
            with self.assertRaises(acces.TooManyLogins):
                acces.open_with_password("neuf", "un-mot-de-passe")
        with mock.patch.object(time, "time", return_value=now + 61):
            self.assertIsNotNone(acces.open_with_password("neuf", "un-mot-de-passe"))

    def test_les_parties_n_attendent_pas_le_calcul(self):
        started, release, results = threading.Event(), threading.Event(), []

        def slow(mot):
            started.set()
            release.wait(10)
            return False

        with mock.patch.object(motdepasse, "verifier", slow):
            thread = threading.Thread(target=lambda: results.append(acces.open_with_password("a", "faux")))
            thread.start()
            try:
                self.assertTrue(started.wait(5))
                self.assertTrue(stockage.LOCK.acquire(timeout=1), "le calcul tient le verrou des parties")
                stockage.LOCK.release()
                self.assertEqual(len(acces.LOGIN_FAILS["a"]), 1)  # compté avant d'être vérifié
            finally:
                release.set()
                thread.join(5)
        self.assertEqual(results, [None])

    def first_start(self, terminal):
        out = io.StringIO()
        out.isatty = lambda: terminal
        motdepasse.fichier().unlink()
        with mock.patch.object(cli, "Server"), mock.patch.object(cli.reglages, "charger"), \
                contextlib.redirect_stdout(out):
            cli.main(["--data", str(valeurs.DATA_DIR), "serve"])
        return out.getvalue()

    def test_premier_lancement_au_terminal_ou_non(self):
        shown = re.search(r"à noter\) : (\S+)", self.first_start(True))[1]
        self.assertTrue(motdepasse.verifier(shown))
        self.assertFalse(motdepasse.fichier_initial().exists())
        out = self.first_start(False)
        written = motdepasse.fichier_initial().read_text(encoding="utf-8").strip()
        self.assertTrue(motdepasse.verifier(written))
        self.assertNotIn(written, out)
        self.assertEqual(self.run_command("nouveau-secret-1", "nouveau-secret-1")[0], 0)
        self.assertFalse(motdepasse.fichier_initial().exists())

    def test_mode_proxy_inchange(self):
        with mock.patch.object(valeurs, "PROTECTION", "proxy"):
            self.assertTrue(acces.is_admin({"X-Quiz-Admin": "1"}))
            self.assertEqual(acces.client_key({"X-Forwarded-For": "192.0.2.1, 198.51.100.7"}, "127.0.0.1"),
                             "198.51.100.7")
        self.assertFalse(acces.is_admin({"X-Quiz-Admin": "1"}))

    def test_en_tetes_crus_de_la_boucle_locale_seulement(self):
        headers = {"X-Forwarded-For": "198.51.100.7", "X-Forwarded-Proto": "https"}
        for protection in ("motdepasse", "proxy"):
            with mock.patch.object(valeurs, "PROTECTION", protection):
                for address in ("127.0.0.1", "127.8.9.1", "::1"):
                    self.assertEqual(acces.client_key(headers, address), "198.51.100.7", address)
                    self.assertTrue(acces.arrive_en_https(headers, address), address)
                self.assertEqual(acces.client_key(headers, "192.0.2.50"), "192.0.2.50")
                self.assertFalse(acces.arrive_en_https(headers, "192.0.2.50"))
        repeated = Message()
        repeated["X-Forwarded-For"] = "192.0.2.77"
        repeated["X-Forwarded-For"] = "198.51.100.7"
        self.assertEqual(acces.client_key(repeated, "127.0.0.1"), "198.51.100.7")

    def test_nom_de_quiz_reserve(self):
        for slug in ("connexion", "deconnexion", "resultats"):
            write_quiz(valeurs.QUIZ_DIR, slug)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.assertIsNone(fichiers.load_quiz("connexion"))
            self.assertEqual(fichiers.check(), 1)
        self.assertIn("quiz connexion refusé : le nom « connexion » est réservé", out.getvalue())
        for slug in ("connexion", "deconnexion", "resultats"):
            self.assertIn(f"KO  {slug} : le nom", out.getvalue())

    def run_command(self, *typed):
        out = io.StringIO()
        with mock.patch("getpass.getpass", side_effect=typed), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            return cli.changer(), out.getvalue()

    def test_sous_commande(self):
        self.assertEqual(self.run_command("nouveau-secret-1", "nouveau-secret-1")[0], 0)
        self.assertTrue(motdepasse.verifier("nouveau-secret-1"))
        for typed in (("court", "court"), ("nouveau-secret-2", "autre")):
            self.assertEqual(self.run_command(*typed)[0], 1)
        self.assertTrue(motdepasse.verifier("nouveau-secret-1"))
        code, out = self.run_command("")
        self.assertEqual(code, 0)
        self.assertTrue(motdepasse.verifier(re.search(r"à noter\) : (\S+)", out)[1]))


if __name__ == "__main__":
    unittest.main()
