"""Règles du jeu, sans réseau : points, enchaînement des phases, plafond, heure de fin."""
import contextlib
import io
import json
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from outils import cli, fichiers, partie, quiz_data, stockage, temp_dir, valeurs, write_quiz


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def time(self):
        return self.now


class Base(unittest.TestCase):
    def setUp(self):
        root = temp_dir(self)
        self.quizzes, self.data = root / "quizzes", root / "data"
        self.quizzes.mkdir()
        self.clock = Clock()
        for patch in (mock.patch.object(valeurs, "QUIZ_DIR", self.quizzes), mock.patch.object(valeurs, "DATA_DIR", self.data),
                      mock.patch.object(partie, "time", self.clock), mock.patch.dict(stockage.GAMES, clear=True),
                      mock.patch.object(fichiers, "REFUSED", set())):
            patch.start()
            self.addCleanup(patch.stop)

    def game(self, **fields):
        write_quiz(self.quizzes, "essai", **fields)
        return stockage.get_game("essai")

    def join(self, game, name):
        return game.join(name)[0]

    def play(self, game, answers):
        """Lance la question suivante, fait répondre {jeton: (secondes, lettre)} puis révèle."""
        game.next()
        start = self.clock.now
        for token, (seconds, letter) in sorted(answers.items(), key=lambda a: a[1][0]):
            self.clock.now = start + seconds
            game.answer(token, letter)
        game.next()
        self.assertEqual(game.phase, "reponse")


class Points(Base):
    def test_bonne_reponse_vitesse_et_mauvaise_reponse(self):
        game = self.game(duree=20)
        fast, slow, wrong, silent = (self.join(game, n) for n in ("Vive", "Lent", "Faux", "Muet"))
        self.play(game, {fast: (0, "A"), slow: (15, "A"), wrong: (1, "B")})
        score = game.scores()
        self.assertEqual((score[fast]["points"], score[fast]["vitesse"]), (1200, 200))
        self.assertEqual((score[slow]["points"], score[slow]["vitesse"]), (1050, 50))
        self.assertEqual((score[wrong]["points"], score[wrong]["juste"]), (0, False))
        self.assertEqual((score[silent]["points"], score[silent]["juste"]), (0, None))

    def test_serie_plafonnee_puis_remise_a_zero(self):
        game = self.game(duree=20, questions=6)
        token = self.join(game, "Série")
        bonus = []
        for _ in range(5):
            self.play(game, {token: (20 - 0.001, "A")})  # au bout du chrono : pas de bonus de vitesse
            bonus.append(game.scores()[token]["bonus_serie"])
        self.assertEqual(bonus, [0, 50, 100, 150, 150])
        self.assertEqual(game.scores()[token]["points"], 5 * 1000 + 450)
        self.play(game, {token: (1, "B")})
        row = game.scores()[token]
        self.assertEqual((row["serie"], row["gain"], row["points"], row["bonnes"]), (0, 0, 5450, 5))

    def test_la_derniere_reponse_compte(self):
        game = self.game(duree=20)
        token, _other = self.join(game, "Change"), self.join(game, "Autre")  # sinon la question se ferme
        game.next()
        game.answer(token, "B")
        self.clock.now += 10
        game.answer(token, "A")
        game.next()
        self.assertEqual(game.scores()[token]["points"], 1100)

    def test_points_caches_pendant_la_question(self):
        game = self.game()
        token = self.join(game, "Seul")
        game.next()
        game.answer(token, "A")
        self.assertEqual(game.scores()[token]["points"], 0)

    def test_classement_ex_aequo(self):
        game = self.game(duree=20)
        a, b, c = (self.join(game, n) for n in ("Bob", "Alice", "Chris"))
        self.play(game, {a: (5, "A"), b: (5, "A"), c: (5, "B")})
        self.assertEqual([(r["nom"], r["rang"]) for r in game.ranking()], [("Alice", 1), ("Bob", 1), ("Chris", 3)])


class Phases(Base):
    def test_enchainement_complet_et_archive(self):
        game = self.game(questions=2)
        token = self.join(game, "Seul")
        self.assertEqual(game.effective_phase(), "accueil")
        game.next()
        self.assertEqual((game.effective_phase(), game.index), ("question", 0))
        game.answer(token, "A")
        self.assertEqual(game.effective_phase(), "fermee")  # tout le monde a répondu
        game.next()
        self.assertEqual(game.effective_phase(), "reponse")
        game.next()
        self.assertEqual((game.effective_phase(), game.index), ("question", 1))
        game.next()
        game.next()
        self.assertEqual(game.effective_phase(), "fin")
        stockage.save(game)
        self.assertTrue(game.archived)
        self.assertEqual(len(list((self.data / "resultats").glob("essai-*.json"))), 1)

    def test_fermeture_au_bout_du_chrono(self):
        game = self.game(duree=20)
        token = self.join(game, "Tard")
        with self.assertRaisesRegex(ValueError, "closes"):
            game.answer(token, "A")
        game.next()
        self.clock.now += 19.9
        self.assertEqual(game.effective_phase(), "question")
        self.clock.now += 0.1
        self.assertEqual(game.effective_phase(), "fermee")
        with self.assertRaisesRegex(ValueError, "closes"):
            game.answer(token, "A")

    def test_reprise_apres_redemarrage(self):
        game = self.game()
        token = self.join(game, "Seul")
        game.next()
        stockage.save(game)
        stockage.GAMES.clear()
        again = stockage.get_game("essai")
        self.assertEqual((again.phase, again.index, again.deadline, again.teams),
                         ("question", 0, game.deadline, {token: "Seul"}))


class Archive(Base):
    def finish(self):
        game = self.game(questions=1)
        self.play(game, {self.join(game, "Seul"): (1, "A")})
        game.next()
        self.assertEqual(game.phase, "fin")
        return game

    def saved(self):
        return json.loads((self.data / "parties" / "essai.json").read_text(encoding="utf-8"))

    def archives(self):
        return list((self.data / "resultats").glob("essai-*.json"))

    def test_une_seule_archive_apres_redemarrage_en_phase_fin(self):
        # Une minute différente à chaque appel : une seconde archive aurait un autre nom.
        stamps = [datetime(2026, 12, 4, 10, minute) for minute in range(5)]
        with mock.patch.object(stockage, "datetime", mock.Mock(now=mock.Mock(side_effect=stamps))):
            stockage.save(self.finish())
            self.assertTrue(self.saved()["archived"])
            stockage.GAMES.clear()  # redémarrage du service
            again = stockage.get_game("essai")
            self.assertEqual((again.phase, again.archived), ("fin", True))
            again.next()
            stockage.save(again)
        self.assertEqual(len(self.archives()), 1)

    def test_archive_en_echec_etat_ecrit_et_nouvel_essai(self):
        game = self.finish()
        with mock.patch.object(stockage, "archive_results", side_effect=OSError("disque plein")):
            with self.assertRaises(OSError):
                stockage.save(game)
        self.assertEqual((self.saved()["phase"], self.saved()["archived"]), ("fin", False))
        stockage.save(game)
        self.assertTrue(self.saved()["archived"])
        self.assertEqual(len(self.archives()), 1)


class Plafond(Base):
    def fill(self, game, count):
        for i in range(count):
            game.join(f"J{i}")

    def assert_full(self, game, count):
        self.fill(game, count)
        with self.assertRaisesRegex(ValueError, r"^La partie est complète\.$"):
            game.join("De trop")
        self.assertEqual(len(game.teams), count)

    def test_300_par_defaut(self):
        self.assert_full(self.game(), 300)

    def test_regle_par_le_quiz(self):
        self.assert_full(self.game(max_joueurs=3), 3)

    def test_bornes_acceptees(self):
        for value in (1, 500):
            write_quiz(self.quizzes, "borne", max_joueurs=value)
            self.assertIsNotNone(fichiers.load_quiz("borne"), value)

    def test_un_changement_vaut_a_la_partie_suivante(self):
        game = self.game(max_joueurs=1)
        game.join("Un")
        write_quiz(self.quizzes, "essai", max_joueurs=2)
        with self.assertRaises(ValueError):
            stockage.get_game("essai").join("Deux")
        game.restart(keep_teams=True)
        game.join("Deux")

    def test_valeur_invalide_refusee_clairement(self):
        for value in (0, -1, 501, 12.5, 300.0, "300", True, None, [300]):
            with self.subTest(value=value):
                fichiers.REFUSED.clear()
                write_quiz(self.quizzes, "faux", max_joueurs=value)
                errors = io.StringIO()
                with contextlib.redirect_stderr(errors):
                    self.assertIsNone(fichiers.load_quiz("faux"))
                    self.assertIsNone(fichiers.load_quiz("faux"))
                lines = errors.getvalue().splitlines()
                self.assertEqual(len(lines), 1, "signalé une seule fois")
                self.assertIn("quiz faux refusé : max_joueurs doit être un nombre entier de 1 à 500", lines[0])

    def test_commande_check(self):
        write_quiz(self.quizzes, "bon", max_joueurs=500)
        write_quiz(self.quizzes, "faux", max_joueurs=5000)
        out = io.StringIO()
        argv = ["--quizzes", str(self.quizzes), "--data", str(self.data), "check"]
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(argv), 1)
        self.assertIn("ok  bon", out.getvalue())
        self.assertRegex(out.getvalue(), r"KO  faux : max_joueurs .* pas 5000")

    def test_check_avertit_sans_refuser(self):
        long_q = "Une question très longue " * 7  # 175 signes
        (self.quizzes / "long.json").write_text(json.dumps({"titre": "Long", "jetons_par": 3, "questions": [
            {"q": long_q, "choix": ["x" * 71, "Non"], "bonne": "A"}, {"q": "Courte ?", "choix": ["y" * 70, "Non"], "bonne": "A"}]}),
            encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["--quizzes", str(self.quizzes), "--data", str(self.data), "check"]), 0)
        texte = out.getvalue()
        self.assertIn("ok  long · 2 questions", texte)
        self.assertIn("attention : jetons_par : la cagnotte a été retirée, le champ est ignoré", texte)
        self.assertIn(f"attention : question 1 : {len(long_q)} signes, 140 conseillés au plus", texte)
        self.assertIn("attention : question 1, réponse A : 71 signes, 70 conseillés au plus", texte)
        self.assertNotIn("question 2", texte, "70 signes : sous le seuil")

    def test_jetons_par_ignore(self):
        """Un ancien quiz qui porte encore jetons_par se charge et se joue jusqu'au bout ; plus aucun jeton."""
        game = self.game(questions=1, jetons_par=1)
        token = self.join(game, "Ancienne")
        self.play(game, {token: (1, "A")})
        game.next()
        self.assertEqual(game.phase, "fin")
        self.assertNotIn("jetons_par", game.view_host())
        self.assertNotIn("jetons", game.view_team(token))
        self.assertNotIn("jetons", game.ranking()[0])

    def test_quiz_du_depot_acceptes(self):
        for path in (Path(__file__).resolve().parent.parent / "quizzes").glob("*.json"):
            with self.subTest(path.stem):
                fichiers.max_players(json.loads(path.read_text(encoding="utf-8")))

    def test_reference_quiz_de_test(self):
        self.assertNotIn("max_joueurs", quiz_data())


class HeureDeFin(Base):
    def views(self, game, token):
        return {"equipe": game.view_team(token), "inconnu": game.view_team("x"), "ecran": game.view_host()}

    def check(self, game, token, is_open):
        for name, view in self.views(game, token).items():
            with self.subTest(view=name, phase=view["phase"]):
                self.assertEqual(view["serveur_ms"], round(self.clock.now * 1000))
                if not is_open:
                    self.assertIsNone(view["fin_ms"])
                    continue
                self.assertEqual(view["fin_ms"], round(game.deadline * 1000))
                if "restant" in view:
                    self.assertEqual(view["restant"], round((view["fin_ms"] - view["serveur_ms"]) / 1000))

    def test_fin_ms_seulement_question_ouverte(self):
        game = self.game(duree=20, questions=1)
        token, other = self.join(game, "Un"), self.join(game, "Deux")
        self.check(game, token, False)  # accueil
        game.next()
        for step in (0, 3.2, 10.7, 6):
            self.clock.now += step
            self.check(game, token, True)
        self.assertEqual(game.view_team(token)["restant"], 0)  # reste 0,1 s
        game.answer(token, "A")
        game.answer(other, "A")
        self.check(game, token, False)  # fermée : tous ont répondu
        game.next()
        self.check(game, token, False)  # révélation
        game.next()
        self.check(game, token, False)  # fin

    def test_chrono_ecoule(self):
        game = self.game(duree=20)
        token = self.join(game, "Un")
        game.next()
        self.clock.now += 21
        self.check(game, token, False)


class DonneesDuClassement(Base):
    def setUp(self):
        super().setUp()
        self.partie = self.game(duree=20)
        self.ana, self.bob, self.cle = (self.join(self.partie, n) for n in ("Ana", "Bob", "Cléo"))

    def test_rang_precedent_points_de_la_question_et_voisins(self):
        game = self.partie
        self.play(game, {self.ana: (0, "A"), self.bob: (10, "A")})
        view = game.view_team(self.cle)
        self.assertIsNone(view["rang_precedent"])  # première question : personne n'était classé
        self.assertEqual((view["points_question"], view["devant"], view["derriere"]),
                         (0, {"nom": "Bob", "rang": 2, "points": 1100}, None))
        self.play(game, {self.cle: (0, "A"), self.bob: (0, "A")})
        bob, ana, cle = (game.view_team(t) for t in (self.bob, self.ana, self.cle))
        self.assertEqual((bob["rang_precedent"], bob["rang"], bob["points_question"]), (2, 1, 1250))
        self.assertEqual((ana["rang_precedent"], ana["rang"], ana["points_question"]), (1, 2, 0))
        self.assertEqual((cle["rang_precedent"], cle["rang"]), (3, 2))  # ex æquo avec Ana
        self.assertIsNone(bob["devant"])
        self.assertEqual(bob["derriere"], {"nom": "Ana", "rang": 2, "points": 1200})
        self.assertEqual(cle["devant"], {"nom": "Bob", "rang": 1, "points": 2350})

    def test_ex_aequo_le_joueur_devant_a_strictement_plus_de_points(self):
        self.play(self.partie, {self.ana: (0, "A")})
        for token in (self.bob, self.cle):
            self.assertEqual(self.partie.view_team(token)["devant"], {"nom": "Ana", "rang": 1, "points": 1200})

    def test_ordre_d_arrivee_et_nombre_de_joueurs(self):
        game = self.partie
        game.remove(self.bob)
        self.join(game, "Dan")
        self.assertEqual([(e["nom"], e["arrivee"]) for e in game.view_host()["equipes"]], [("Ana", 1), ("Cléo", 2), ("Dan", 3)])
        self.assertEqual(game.view_team(self.cle)["equipes"], 3)

    def test_explication_absente_avant_la_revelation(self):
        game = self.game_with_explanation()
        token = self.join(game, "Eve")
        game.next()
        for phase in ("question", "fermee"):
            self.assertEqual(game.view_team(token)["phase"], phase)
            self.assertNotIn("Parce que", json.dumps([game.view_team(token), game.view_host()], ensure_ascii=False))
            self.clock.now += 60
        game.next()
        self.assertEqual(game.view_team(token)["question"]["explication"], "Parce que.")

    def game_with_explanation(self):
        data = quiz_data()
        data["questions"][0]["explication"] = "Parce que."
        (self.quizzes / "explique.json").write_text(json.dumps(data), encoding="utf-8")
        return stockage.get_game("explique")

    def test_deux_lectures_sans_changement_un_seul_calcul(self):
        game = self.partie
        self.play(game, {self.ana: (0, "A")})
        game.changed()
        with mock.patch.object(game, "scores", wraps=game.scores) as scores:
            game.view_team(self.ana)
            game.view_team(self.bob)
            game.view_host()
            self.assertEqual(scores.call_count, 1)

    def test_chaque_changement_invalide_le_classement(self):
        game = self.partie
        changes = [("arrivée", lambda: self.join(game, "Dan")), ("question", game.next),
                   ("réponse", lambda: game.answer(self.ana, "A")), ("révélation", game.next),
                   ("retrait", lambda: game.remove(self.bob)), ("recommencer", lambda: game.restart(keep_teams=True))]
        for name, change in changes:
            before = game.ranking()
            self.assertIs(game.ranking(), before)
            change()
            self.assertIsNot(game.ranking(), before, name)

    def test_le_bilan_archive_garde_son_format(self):
        game = self.partie
        while game.phase != "fin":
            game.next()
        stockage.save(game)
        archive = json.loads(next((self.data / "resultats").glob("*.json")).read_text(encoding="utf-8"))
        self.assertFalse(set(stockage.NOT_ARCHIVED) & set(archive["classement"][0]))


if __name__ == "__main__":
    unittest.main()
