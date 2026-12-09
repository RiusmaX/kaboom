"""Réglages (quiz.toml), origine des envois, fichiers statiques, démarrage sans réglages."""
import http.client
import io
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from outils import ROOT, acces, cli, fichiers, temp_dir, valeurs, write_quiz
from kaboom import pages, reglages, serveur, statiques
from kaboom.partie import Game

REGLABLES = ("ADRESSE", "PROTECTION", "QUIZ_DIR", "DATA_DIR", "MARQUE_NOM", "MARQUE_LOGO", "MARQUE_MENTION", "THEME", "ICONE", "ICONE_TEL")


class Base(unittest.TestCase):
    def setUp(self):
        for name in REGLABLES:  # tout est remis en place après chaque test
            patch = mock.patch.object(valeurs, name, getattr(valeurs, name))
            patch.start()
            self.addCleanup(patch.stop)
        self.root = temp_dir(self)

    def charger(self, texte):
        path = self.root / "quiz.toml"
        path.write_text(texte, encoding="utf-8")
        reglages.charger(path)


class Reglages(Base):
    def test_sans_fichier_defauts(self):
        with mock.patch.object(reglages, "FICHIER", self.root / "absent.toml"):
            reglages.charger()
        self.assertEqual([getattr(valeurs, n) for n in REGLABLES],
                         ["", "motdepasse", ROOT / "quizzes", ROOT / "data", "Kaboom", "", "proposé par Sergent.dev", "",
                          "/static/icone.svg", "/static/icone-180.png"])
        page = pages.home_page()
        self.assertIn("<h1>Kaboom</h1>", page)
        self.assertIn("proposé par Sergent.dev", page)
        self.assertNotIn("<img", page)

    def test_fichier_a_cote_de_app(self):
        path = self.root / "quiz.toml"
        path.write_text('[marque]\nnom = "Ici"', encoding="utf-8")
        with mock.patch.object(reglages, "FICHIER", path):
            reglages.charger()
        self.assertEqual(valeurs.MARQUE_NOM, "Ici")

    def test_valeurs_posees(self):
        self.charger('adresse_publique = "HTTPS://Quiz.Exemple.fr:443/"\ndossier_quiz = "q"\n'
                     'dossier_donnees = "/tmp/d"\n[marque]\nnom = "A <b>"\nmention = ""')
        self.assertEqual((valeurs.ADRESSE, valeurs.QUIZ_DIR, valeurs.DATA_DIR),
                         ("https://quiz.exemple.fr", self.root / "q", Path("/tmp/d")))
        page = pages.home_page()
        self.assertIn("<h1>A &lt;b&gt;</h1>", page)
        self.assertNotIn('class="muted"', page)

    def test_exemple_livre_accepte(self):
        reglages.charger(ROOT / "exemples" / "quiz.toml")
        self.assertEqual((valeurs.ADRESSE, valeurs.MARQUE_NOM), ("", "Kaboom"))

    def test_valeurs_refusees_sans_rien_changer(self):
        cases = {
            "adress = 1": "réglage inconnu : adress",
            "extensions = []": "réglage inconnu : extensions",
            "[marque]\ncouleur = 1": "réglage inconnu : marque.couleur",
            'marque = "x"': "section",
            "adresse_publique = 3": "texte entre guillemets",
            'adresse_publique = "quiz.exemple.fr"': "adresse_publique",
            'adresse_publique = "https://exemple.fr/quiz"': "adresse_publique",
            'adresse_publique = "https://[abc"': "adresse_publique",
            'protection = "aucune"': "protection",
            '[marque]\nnom = "  "': "marque.nom",
            '[marque]\nlogo = "https://ailleurs/x.png"': "marque.logo",
            '[marque]\nlogo = "/static/../x.png"': "marque.logo",
            "pas du toml": "TOML",
        }
        for texte, message in cases.items():
            with self.subTest(texte):
                with self.assertRaises(reglages.Erreur) as caught:
                    self.charger(texte)
                self.assertIn(message, str(caught.exception))
                self.assertEqual((valeurs.ADRESSE, valeurs.MARQUE_NOM), ("", "Kaboom"))
        with self.assertRaisesRegex(reglages.Erreur, "illisible"):
            reglages.charger(self.root / "absent.toml")

    def test_ligne_de_commande_prime_et_refus(self):
        (self.root / "ici").mkdir()
        write_quiz(self.root / "ici", "essai")
        path = self.root / "quiz.toml"
        path.write_text('dossier_quiz = "ailleurs"', encoding="utf-8")
        with mock.patch("builtins.print"):
            self.assertEqual(cli.main(["--config", str(path), "--quizzes", str(self.root / "ici"), "check"]), 0)
            self.assertEqual(valeurs.QUIZ_DIR, self.root / "ici")
            path.write_text("inconnu = 1", encoding="utf-8")
            self.assertEqual(cli.main(["--config", str(path), "check"]), 2)


class Origine(Base):
    def accepte(self, origin, host="salle.local:3481"):
        headers = {"Content-Type": "application/json", "Host": host}
        if origin is not None:
            headers["Origin"] = origin
        return acces.same_origin(headers)

    def test_sans_adresse_l_hote_de_la_requete(self):
        valeurs.ADRESSE = ""
        self.assertTrue(self.accepte("http://salle.local:3481"))
        self.assertTrue(self.accepte("https://quiz.exemple.fr", "quiz.exemple.fr"))
        self.assertTrue(self.accepte("https://quiz.exemple.fr", "Quiz.Exemple.fr:443"))
        self.assertTrue(self.accepte(None))
        for origin, host in (("http://ailleurs.example", "salle.local:3481"), ("http://salle.local:80", "salle.local:3481"),
                             ("null", "salle.local"), ("ftp://salle.local", "salle.local"), ("http://", "")):
            with self.subTest(origin=origin, host=host):
                self.assertFalse(self.accepte(origin, host))

    def test_avec_adresse_l_hote_ne_compte_pas(self):
        valeurs.ADRESSE = "https://quiz.exemple.fr"
        self.assertTrue(self.accepte("https://quiz.exemple.fr"))
        self.assertTrue(self.accepte(None))
        self.assertFalse(self.accepte("http://quiz.exemple.fr"))
        self.assertFalse(self.accepte("http://salle.local:3481"))

    def test_hote_affiche(self):
        valeurs.ADRESSE = ""
        self.assertEqual(acces.public_host({"Host": "192.168.1.4:3481"}), "192.168.1.4:3481")
        self.assertEqual(acces.public_host({"Host": 'x"><script>'}), "")
        valeurs.ADRESSE = "https://quiz.exemple.fr"
        self.assertEqual(acces.public_host({"Host": "autre"}), "quiz.exemple.fr")


class AdresseDuQr(Base):
    def test_le_schema_est_celui_de_l_adresse_publique(self):
        handler = mock.Mock(headers={"Host": "salle.local"})
        game = Game("essai", {"questions": []})
        for adresse in ("http://quiz.exemple.fr", "https://quiz.exemple.fr"):
            with self.subTest(adresse):
                valeurs.ADRESSE = adresse
                view = serveur.Handler.host_view(handler, game)
                self.assertEqual((view["url"], view["url_qr"]), ("quiz.exemple.fr/essai", f"{adresse}/essai"))


class Statiques(Base):
    def test_refus_des_sorties_du_dossier(self):
        static = self.root / "static"
        (static / "sous").mkdir(parents=True)
        (self.root / "secret.txt").write_text("secret")
        (static / "ok.css").write_text("a{}")
        (static / "fuite.txt").symlink_to(self.root / "secret.txt")
        (static / "dehors").symlink_to(self.root)
        (static / "interne.css").symlink_to(static / "ok.css")
        (static / ".cache.txt").write_text("x")
        (static / "x.py").write_text("x")
        with mock.patch.object(valeurs, "STATIC_DIR", static):
            self.assertEqual(statiques.read(["ok.css"]), (b"a{}", "text/css; charset=utf-8"))
            self.assertEqual(statiques.read(["interne.css"])[0], b"a{}")
            for parts in (["..", "secret.txt"], ["%2e%2e", "secret.txt"], ["..%2fsecret.txt"], ["sous", "..", "ok.css"],
                          ["fuite.txt"], ["dehors", "secret.txt"], [".cache.txt"], ["x.py"], ["sous"], ["absent.css"],
                          ["%00.css"], ["a" * 500 + ".css"]):
                with self.subTest(parts):
                    self.assertIsNone(statiques.read(parts))


class DossierVierge(unittest.TestCase):
    """app/ et static/ recopiés seuls, un quiz, aucun quiz.toml ni option de dossier."""

    @classmethod
    def setUpClass(cls):
        root = temp_dir(cls, cls.addClassCleanup)
        for name in ("app", "static"):
            shutil.copytree(ROOT / name, root / name, ignore=shutil.ignore_patterns("__pycache__"))
        (root / "quizzes").mkdir()
        write_quiz(root / "quizzes", "essai", code="ABCD")
        for cls.port in range(3490, 3500):
            proc = subprocess.Popen([sys.executable, "-I", "-B", str(root / "app" / "quiz.py"), "serve", "--port",
                                     str(cls.port)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            started = proc.stdout.readline().startswith("quiz sur")
            cls.addClassCleanup(proc.stdout.close)
            cls.addClassCleanup(proc.wait, 5)
            cls.addClassCleanup(proc.terminate)
            if started:
                return
        raise RuntimeError("aucun port libre de 3490 à 3499")

    def ask(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(conn.close)
        extra = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{self.port}"} if body else {}
        conn.request(method, path, json.dumps(body) if body else None, {**extra, **(headers or {})})
        response = conn.getresponse()
        return response, response.read()

    def test_accueil_et_partie_par_code_court(self):
        response, page = self.ask("GET", "/")
        self.assertEqual(response.status, 200)
        self.assertIn(b"<h1>Kaboom</h1>", page)
        _, raw = self.ask("POST", "/api/essai/rejoindre", {"nom": "Un"})
        token = json.loads(raw)["jeton"]
        response, _ = self.ask("POST", "/animer/essai/code", {"code": "ABCD"})
        cookie = {"Cookie": response.getheader("Set-Cookie").split(";")[0]}
        _, raw = self.ask("POST", "/animer/essai/action", {"action": "suivant"}, cookie)
        state = json.loads(raw)
        self.assertEqual((state["phase"], state["url"]), ("question", f"127.0.0.1:{self.port}/essai"))
        self.assertNotIn("url_qr", state)  # sans adresse publique, l'écran garde le schéma de sa page
        response, _ = self.ask("POST", "/api/essai/repondre", {"jeton": token, "lettre": "A"})
        self.assertEqual(response.status, 200)

    def test_theme_des_cartes(self):
        response, body = self.ask("GET", "/cartes/theme.css")
        self.assertEqual((response.status, response.getheader("Content-Type"), body), (200, "text/css; charset=utf-8", b""))

    def test_fichiers_statiques(self):
        for path, ctype in (("/static/quiz.css?v=12", "text/css; charset=utf-8"),
                            ("/static/joueur.js", "text/javascript; charset=utf-8"),
                            ("/static/fonts/geist.woff2", "font/woff2"), ("/static/icone-180.png", "image/png"),
                            ("/cartes", "text/html; charset=utf-8")):
            with self.subTest(path):
                response, body = self.ask("GET", path)
                self.assertEqual((response.status, response.getheader("Content-Type"),
                                  response.getheader("Cache-Control"), response.getheader("X-Content-Type-Options")),
                                 (200, ctype, "public, max-age=3600", "nosniff"))
                self.assertTrue(body)
        for path in ("/static/../app/quiz.py", "/static/%2e%2e/quizzes/essai.json", "/static/%2e%2e%2fapp%2fquiz.py",
                     "/static/absent.css", "/static/fonts"):
            with self.subTest(path):
                self.assertEqual(self.ask("GET", path)[0].status, 404)


class Icones(Base):
    def test_neutre_par_defaut(self):
        self.charger("")
        page = pages.home_page()
        self.assertIn('<link rel="icon" type="image/svg+xml" href="/static/icone.svg">', page)
        self.assertIn('<link rel="apple-touch-icon" href="/static/icone-180.png">', page)
        for name in ("icone.svg", "icone-180.png"):
            self.assertIsNotNone(statiques.read([name]))

    def deux_icones(self):
        """Dossier static de test avec deux PNG à soi."""
        static = self.root / "static"
        static.mkdir()
        for name in ("onglet.png", "tel.png"):
            (static / name).write_bytes(b"png")
        patch = mock.patch.object(valeurs, "STATIC_DIR", static)
        patch.start()
        self.addCleanup(patch.stop)

    def test_icones_reglees(self):
        self.deux_icones()
        self.charger('[marque]\nicone = "/static/onglet.png"\nicone_telephone = "/static/tel.png"')
        page = pages.home_page()
        self.assertIn('<link rel="icon" type="image/png" sizes="32x32" href="/static/onglet.png">', page)
        self.assertIn('<link rel="apple-touch-icon" href="/static/tel.png">', page)

    def test_telephone_deduit(self):
        self.charger('[marque]\nicone = "/static/icone-180.png"')
        self.assertEqual(valeurs.ICONE_TEL, "/static/icone-180.png")
        self.charger('[marque]\nicone = "/static/icone.svg"')
        self.assertEqual(valeurs.ICONE_TEL, "/static/icone-180.png")

    def test_valeurs_refusees(self):
        for ligne in ('icone = "https://ailleurs.example/i.png"', 'icone = "/static/../static/icone.svg"',
                      'icone = "/static/absente.png"', 'icone = "/static/theme.css"', 'icone = 3',
                      'icone_telephone = "/static/icone.svg"'):
            with self.subTest(ligne), self.assertRaisesRegex(reglages.Erreur, "marque.icone"):
                self.charger("[marque]\n" + ligne)
        self.assertEqual(valeurs.ICONE, "/static/icone.svg")

    def test_chemin_absolu_hors_de_static_refuse(self):
        dehors = self.root / "x.png"
        dehors.write_bytes(b"png")
        for cle in ("icone", "icone_telephone", "logo"):
            with self.subTest(cle), self.assertRaisesRegex(reglages.Erreur, f"marque.{cle}"):
                self.charger(f'[marque]\n{cle} = "/static/{dehors}"')

    def test_titre_de_repli_et_exemple_neutres(self):
        self.charger('[marque]\nnom = "Chez moi"')
        self.assertIn("<title>Chez moi</title>", pages.home_page())
        self.assertIn('placeholder="nom-du-quiz"', pages.home_page())
        self.assertIn("<title>Chez moi</title>", pages.player_page("x", {}))


class Resultats(Base):
    def test_bilan_echappe_les_valeurs_du_fichier(self):
        valeurs.DATA_DIR = self.root
        (self.root / "resultats").mkdir()
        (self.root / "resultats" / "x.json").write_text(json.dumps({
            "quiz": "x", "date": "2026-01-01T10:00:00", "classement": [{"rang": "<i>", "nom": "n", "score": 1}],
            "questions": [{"numero": 1, "texte": "t", "bonne": "<b>", "justes": []}]}), encoding="utf-8")
        page = pages.results_page("x")
        self.assertIn("<td>&lt;i&gt;</td>", page)
        self.assertIn("<td>&lt;b&gt;</td>", page)


class Themes(Base):
    def test_theme_de_l_installation(self):
        self.charger('[marque]\ntheme = "exemple"')
        page = pages.home_page()
        self.assertLess(page.index("/static/theme.css"), page.index("/static/themes/exemple.css"))
        self.assertIn('content="#12141A"', page)

    def test_sans_theme_le_neutre_seul(self):
        self.charger("")
        self.assertNotIn("/static/themes/", pages.home_page())

    def test_couleur_jamais_lue_hors_de_static(self):
        static = self.root / "static"
        (static / "themes").mkdir(parents=True)
        (static / "theme.css").write_text(":root { --barre-navigateur: #111111; }", encoding="utf-8")
        dehors = self.root / "dehors.css"
        dehors.write_text(":root { --barre-navigateur: #222222; }", encoding="utf-8")
        (static / "themes" / "lien.css").symlink_to(dehors)
        with mock.patch.object(valeurs, "STATIC_DIR", static):
            self.assertEqual(pages.browser_color("lien"), "#111111")

    def test_theme_inconnu_ou_hostile_refuse(self):
        for name in ("absent", "../x", "../theme", "themes/exemple", "exemple.css", 'a"><b'):
            with self.subTest(name):
                with self.assertRaisesRegex(reglages.Erreur, "marque.theme"):
                    self.charger(f"[marque]\ntheme = '{name}'")
                self.assertEqual(valeurs.THEME, "")

    def test_theme_du_quiz_prioritaire(self):
        themes = self.root / "static" / "themes"
        themes.mkdir(parents=True)
        for name in ("maison", "du-quiz"):
            (themes / f"{name}.css").write_text(":root { }", encoding="utf-8")
        patch = mock.patch.object(valeurs, "STATIC_DIR", themes.parent)
        patch.start()
        self.addCleanup(patch.stop)
        self.charger('[marque]\ntheme = "maison"')
        for page in (pages.player_page, pages.code_page, pages.host_page):
            with self.subTest(page.__name__):
                self.assertIn("themes/du-quiz.css", page("e", {"theme": "du-quiz"}))
                self.assertNotIn("themes/maison.css", page("e", {"theme": "du-quiz"}))
                self.assertIn("themes/maison.css", page("e", {}))
                self.assertNotIn("/static/themes/", page("e", {"theme": ""}))

    def test_quiz_au_theme_invalide_refuse(self):
        valeurs.QUIZ_DIR = self.root
        for name in ("absent", "../x", 3, None):
            with self.subTest(name):
                write_quiz(self.root, "essai", theme=name)
                with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
                    fichiers.REFUSED.clear()
                    self.assertIsNone(fichiers.load_quiz("essai"))
                self.assertIn("quiz essai refusé : theme", err.getvalue())


if __name__ == "__main__":
    unittest.main()
