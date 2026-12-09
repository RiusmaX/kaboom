"""Le vrai serveur : rafales, connexions réutilisées, cadrage des requêtes (en sous-processus), délais."""
import http.client
import json
import socket
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

from outils import APP, serveur, temp_dir, write_quiz

ADMIN = {"X-Quiz-Admin": "test"}
JSON = {"Content-Type": "application/json"}


class WithServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = temp_dir(cls, cls.addClassCleanup)
        quizzes = root / "quizzes"
        quizzes.mkdir()
        write_quiz(quizzes, "foule")  # plafond par défaut
        write_quiz(quizzes, "petit", max_joueurs=2)
        write_quiz(quizzes, "http", code="ABCD")
        write_quiz(quizzes, "faux", max_joueurs=0)
        cls.errors = root / "erreurs.log"
        config = root / "quiz.toml"
        config.write_text('protection = "proxy"\n', encoding="utf-8")
        for port in range(3490, 3500):
            with open(cls.errors, "w") as log:
                proc = subprocess.Popen([sys.executable, "-I", str(APP), "--config", str(config), "--quizzes", str(quizzes), "--data",
                                         str(root / "data"), "serve", "--port", str(port)],
                                        stdout=subprocess.PIPE, stderr=log, text=True)
            # La ligne n'est écrite qu'une fois le port pris ; port occupé = sortie sans ligne.
            if proc.stdout.readline().startswith("quiz sur"):
                cls.port = port
                cls.addClassCleanup(cls.stop, proc)
                return
            cls.stop(proc)
        raise RuntimeError(f"aucun port libre de 3490 à 3499 : {cls.errors.read_text()}")

    @staticmethod
    def stop(proc):
        proc.terminate()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        proc.stdout.close()

    def connect(self, timeout=15):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        self.addCleanup(conn.close)
        return conn

    def ask(self, conn, method, path, body=None, headers=None):
        payload = None if body is None else json.dumps(body)
        conn.request(method, path, payload, {**(JSON if body is not None else {}), **(headers or {})})
        response = conn.getresponse()
        raw = response.read()
        self.assertEqual(response.version, 11)
        self.assertEqual(response.getheader("Content-Length"), str(len(raw)), f"{method} {path}")
        return response, raw

    def call(self, method, path, body=None, headers=None):
        response, raw = self.ask(self.connect(), method, path, body, headers)
        return response.status, json.loads(raw)


class Rafale(WithServer):
    def test_300_inscriptions_simultanees_puis_le_301e(self):
        count, barrier = 300, threading.Barrier(300)
        results = [None] * count

        def player(i):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
            try:
                barrier.wait(30)
                conn.request("POST", "/api/foule/rejoindre", json.dumps({"nom": f"Joueur {i}"}), JSON)
                response = conn.getresponse()
                results[i] = (response.status, json.loads(response.read()).get("jeton"))
            except Exception as exc:  # toute coupure est un échec du test, on la garde
                results[i] = (type(exc).__name__, None)
            finally:
                conn.close()

        threads = [threading.Thread(target=player, args=(i,)) for i in range(count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
        failures = [r[0] for r in results if r is None or r[0] != 200]
        self.assertEqual(failures, [])
        self.assertEqual(len({token for _, token in results}), count)
        status, state = self.call("GET", "/ecran/foule/etat", headers=ADMIN)
        self.assertEqual((status, len(state["equipes"])), (200, count))
        self.assertEqual(self.call("POST", "/api/foule/rejoindre", {"nom": "De trop"}),
                         (409, {"erreur": "La partie est complète."}))
        self.assertEqual(self.errors.read_text().count("Traceback"), 0)


class Http(WithServer):
    def test_plafond_regle(self):
        for name in ("Un", "Deux"):
            self.assertEqual(self.call("POST", "/api/petit/rejoindre", {"nom": name})[0], 200)
        self.assertEqual(self.call("POST", "/api/petit/rejoindre", {"nom": "Trois"}),
                         (409, {"erreur": "La partie est complète."}))

    def test_quiz_invalide_introuvable_et_signale(self):
        self.assertEqual(self.call("GET", "/api/faux/etat")[0], 404)
        self.assertIn("quiz faux refusé : max_joueurs", self.errors.read_text())

    def test_heure_de_fin(self):
        status, joined = self.call("POST", "/api/http/rejoindre", {"nom": "Chrono"})
        self.assertEqual(status, 200)
        self.assertEqual(self.call("POST", "/ecran/http/action", {"action": "recommencer"}, ADMIN)[0], 200)
        before = time.time() * 1000
        _, host = self.call("POST", "/ecran/http/action", {"action": "suivant"}, ADMIN)
        _, team = self.call("GET", f"/api/http/etat?j={joined['jeton']}")
        after = time.time() * 1000
        for view in (host, team):
            self.assertEqual(view["phase"], "question")
            self.assertTrue(before - 1 <= view["serveur_ms"] <= after + 1)
            self.assertAlmostEqual((view["fin_ms"] - view["serveur_ms"]) / 1000, view["restant"], delta=0.51)
        self.assertEqual(host["fin_ms"], team["fin_ms"])
        _, shown = self.call("POST", "/ecran/http/action", {"action": "suivant"}, ADMIN)
        self.assertIsNone(shown["fin_ms"])

    def test_temoin_du_code_court_refuse_sur_ecran(self):
        response, _ = self.ask(self.connect(), "POST", "/animer/http/code", {"code": "ABCD"})
        cookie = {"Cookie": response.getheader("Set-Cookie").split(";")[0]}
        self.assertEqual(self.call("POST", "/ecran/http/action", {"action": "recommencer"}, cookie),
                         (403, {"erreur": "Accès réservé."}))
        self.assertEqual(self.call("POST", "/animer/http/action", {"action": "recommencer"}, cookie)[0], 200)

    def test_deux_requetes_sur_la_meme_connexion(self):
        conn = self.connect()
        first, _ = self.ask(conn, "GET", "/api/http/etat")
        sock = conn.sock
        self.assertIsNotNone(sock, "le serveur a fermé la connexion")
        second, _ = self.ask(conn, "GET", "/api/http/etat")
        self.assertIs(conn.sock, sock)
        self.assertEqual((first.status, second.status, second.getheader("Connection")), (200, 200, None))

    def test_toutes_les_reponses_gardent_la_connexion_saine(self):
        """Pages, erreurs, refus avec corps, cookie : tout s'enchaîne sur une seule connexion."""
        conn = self.connect()
        steps = [
            (200, "GET", "/", None, None),
            (200, "GET", "/http", None, None),
            (404, "GET", "/inconnu", None, None),
            (403, "GET", "/ecran/http", None, None),
            (404, "GET", "/api/inconnu/etat", None, None),
            (403, "POST", "/api/http/rejoindre", {"nom": "X"}, {"Origin": "https://ailleurs.example"}),
            (403, "POST", "/api/http/rejoindre", {"nom": "X"}, {"Content-Type": "text/plain"}),
            (404, "POST", "/api/inconnu/rejoindre", {"nom": "X"}, None),
            (404, "POST", "/nulle/part", {"nom": "X"}, None),
            (409, "POST", "/api/http/rejoindre", {"nom": ""}, None),
            (400, "POST", "/api/http/rejoindre", ["liste"], None),
            (403, "POST", "/animer/http/code", {"code": "ZZZZ"}, None),
            (200, "POST", "/animer/http/code", {"code": "ABCD"}, None),
        ]
        sock = None
        for status, method, path, body, headers in steps:
            response, _ = self.ask(conn, method, path, body, headers)
            self.assertEqual(response.status, status, f"{method} {path}")
            sock = sock or conn.sock
            self.assertIs(conn.sock, sock, f"connexion fermée après {method} {path}")

    def raw(self, request):
        """Envoie des octets bruts et lit jusqu'à la fermeture par le serveur (bien avant les délais d'inactivité)."""
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as sock:
            sock.sendall(request)
            received = b""
            while chunk := sock.recv(65536):
                received += chunk
        return received

    def test_corps_non_lu_ferme_la_connexion(self):
        hidden = b"GET /api/http/etat HTTP/1.1\r\nHost: x\r\n\r\n"  # ne doit jamais être servie
        post = b"POST /api/http/rejoindre HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n"
        size = str(len(hidden)).encode()
        cases = {
            "get avec corps": b"GET / HTTP/1.1\r\nHost: x\r\nContent-Length: " + size + b"\r\n\r\n",
            "morceaux": post + b"Transfer-Encoding: chunked\r\n\r\n",
            "longueur négative": post + b"Content-Length: -1\r\n\r\n",
            "longueur illisible": post + b"Content-Length: abc\r\n\r\n",
            "longueur démesurée": post + b"Content-Length: " + b"9" * 5000 + b"\r\n\r\n",
            "corps trop long": post + b"Content-Length: 5000\r\n\r\n",
            "deux longueurs": post + b"Content-Length: 0\r\nContent-Length: " + size + b"\r\n\r\n",
            "en-tête mal formé": post + b"Content-Length : " + size + b"\r\n\r\n",
        }
        for name, head in cases.items():
            with self.subTest(name):
                received = self.raw(head + hidden)
                self.assertEqual(received.count(b"HTTP/1.1 "), 1, received[:600])
                self.assertIn(b"Connection: close\r\n", received)

    def test_methode_inconnue(self):
        response, _ = self.ask(self.connect(), "PUT", "/", {"a": 1})
        self.assertEqual((response.status, response.getheader("Connection")), (501, "close"))



class ValeursDeProduction(unittest.TestCase):
    def test_delais(self):
        self.assertEqual((serveur.Handler.timeout, serveur.IDLE_TIMEOUT, serveur.IO_TIMEOUT), (180, 180, 15))
        self.assertGreater(serveur.Handler.timeout, 120)  # les connexions inactives de Caddy


class Delais(unittest.TestCase):
    """Délais réduits, sur un serveur lancé dans le processus de test."""
    IDLE, IO = 2.0, 0.5

    def setUp(self):
        for patch in (mock.patch.object(serveur.Handler, "timeout", self.IDLE),
                      mock.patch.object(serveur, "IO_TIMEOUT", self.IO)):
            patch.start()
            self.addCleanup(patch.stop)
        server = serveur.Server(("127.0.0.1", 0), serveur.Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, args=(0.05,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.port = server.server_address[1]

    def seconds_until_closed(self, sock):
        start = time.monotonic()
        while sock.recv(65536):
            pass
        return time.monotonic() - start

    def test_client_muet_deconnecte_au_delai_d_inactivite(self):
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as sock:
            self.assertTrue(self.IDLE - 0.2 <= self.seconds_until_closed(sock) <= self.IDLE + 2)

    def test_connexion_inactive_gardee_entre_deux_requetes(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(conn.close)
        for pause in (0, 2 * self.IO):  # plus long que le délai en cours de requête
            time.sleep(pause)
            conn.request("GET", "/")
            response = conn.getresponse()
            response.read()
            self.assertEqual(response.status, 200)
            if not pause:
                sock = conn.sock
            self.assertIs(conn.sock, sock)
        self.assertTrue(self.IDLE - 0.2 <= self.seconds_until_closed(conn.sock) <= self.IDLE + 2)

    def test_requete_inachevee_fermee_au_delai_court(self):
        for start in (b"GET / HTTP/1.1\r\nHost: x\r\n",
                      b"POST /api/x/rejoindre HTTP/1.1\r\nHost: x\r\nContent-Length: 10\r\n\r\n{"):
            with self.subTest(start), socket.create_connection(("127.0.0.1", self.port), timeout=10) as sock:
                sock.sendall(start)
                self.assertTrue(self.IO - 0.2 <= self.seconds_until_closed(sock) < self.IDLE - 0.2)


if __name__ == "__main__":
    unittest.main()
