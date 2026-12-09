"""Une partie : phases, barème, classement, vues de l'écran et du téléphone."""
import secrets
import time

from .fichiers import LETTERS, load_quiz, max_players


MAX_NAME = 24
SCORING = {"base": 1000, "vitesse": 200, "serie": 50, "serie_max": 150}  # barème affiché aux joueurs
NEIGHBOURS = ("jeton", "devant", "derriere")  # champs du classement absents de l'écran


class Game:
    """Une partie : phase, question en cours, équipes et réponses.

    Phases : accueil -> question -> (fermee) -> reponse -> question … -> fin.
    « fermee » n'est pas stockée : elle se déduit du chrono ou de toutes les équipes
    ayant répondu, pour que les téléphones voient la clôture sans action du formateur.
    """

    def __init__(self, slug, quiz, saved=None):
        self.slug = slug
        self.quiz = quiz
        saved = saved or {}
        self.phase = saved.get("phase", "accueil")
        self.index = saved.get("index", -1)
        self.deadline = saved.get("deadline", 0)
        self.teams = saved.get("teams", {})        # jeton -> nom
        self.answers = saved.get("answers", {})    # "index" -> {jeton: lettre}
        self.times = saved.get("times", {})        # "index" -> {jeton: secondes écoulées à la réponse}
        self.archived = saved.get("archived", False)
        self.changed()

    def changed(self):
        """À appeler (sous LOCK) à chaque changement d'état : le classement sera recalculé à la prochaine lecture."""
        self._ranking = self._rows = None

    # ---- lecture
    @property
    def questions(self):
        return self.quiz["questions"]

    def duration(self):
        return int(self.quiz.get("duree", 30))

    def current_answers(self):
        return self.answers.setdefault(str(self.index), {})

    def effective_phase(self):
        if self.phase == "question":
            everyone = self.teams and len(self.current_answers()) >= len(self.teams)
            if time.time() >= self.deadline or everyone:
                return "fermee"
        return self.phase

    def remaining(self, now=None):
        now = time.time() if now is None else now
        return max(0, round(self.deadline - now)) if self.phase == "question" else 0

    def clock(self, phase, now):
        """Heures en millisecondes depuis l'époque Unix : le navigateur en déduit son chrono."""
        return {"fin_ms": round(self.deadline * 1000) if phase == "question" else None, "serveur_ms": round(now * 1000)}

    def scores(self):
        """Points, bonnes réponses, série en cours et gain de la dernière question, sur les questions révélées.

        Une bonne réponse vaut 1000 points, plus un léger bonus de vitesse (200 au plus) et 50 par bonne
        réponse d'affilée au-delà de la première (150 au plus). Une réponse changée compte à son dernier choix.
        """
        revealed = self.index if self.phase in ("question",) else self.index + 1
        if self.phase == "fin":
            revealed = len(self.questions)
        duration = max(1, self.duration())
        score = {token: {"points": 0, "bonnes": 0, "serie": 0, "gain": 0, "juste": None, "vitesse": 0, "bonus_serie": 0}
                 for token in self.teams}
        for i in range(max(0, revealed)):
            good = self.questions[i]["bonne"]
            answers, times = self.answers.get(str(i), {}), self.times.get(str(i), {})
            for token, row in score.items():
                # gain, juste, vitesse et bonus_serie décrivent la dernière question révélée
                row["gain"] = row["vitesse"] = row["bonus_serie"] = 0
                row["juste"] = None if token not in answers else answers[token] == good
                if row["juste"]:
                    elapsed = min(duration, max(0.0, float(times.get(token, duration))))
                    row["serie"] += 1
                    row["vitesse"] = round(SCORING["vitesse"] * (1 - elapsed / duration))
                    row["bonus_serie"] = min(SCORING["serie"] * (row["serie"] - 1), SCORING["serie_max"])
                    row["gain"] = SCORING["base"] + row["vitesse"] + row["bonus_serie"]
                    row["points"] += row["gain"]
                    row["bonnes"] += 1
                else:
                    row["serie"] = 0
        return score

    def ranking(self):
        """Classement calculé une fois par changement d'état, partagé par tous les lecteurs : ne pas le modifier."""
        if self._ranking is None:
            self._ranking = self.compute_ranking()
            self._rows = {r["jeton"]: r for r in self._ranking}
        return self._ranking

    def row(self, token):
        self.ranking()
        return self._rows[token]

    def compute_ranking(self):
        score = self.scores()
        arrival = {token: i for i, token in enumerate(self.teams, 1)}  # l'ordre du dictionnaire est celui des arrivées
        rows = sorted(((score[t], self.teams[t], t) for t in self.teams), key=lambda r: (-r[0]["points"], r[1].lower()))
        out, previous, rank = [], None, 0
        for position, (row_score, name, token) in enumerate(rows, 1):
            if row_score["points"] != previous:
                rank, previous = position, row_score["points"]
            row = {"nom": name, "score": row_score["points"], "bonnes": row_score["bonnes"], "serie": row_score["serie"],
                   "gain": row_score["gain"], "juste": row_score["juste"], "vitesse": row_score["vitesse"],
                   "bonus_serie": row_score["bonus_serie"], "rang": rank, "jeton": token,
                   "points_question": row_score["gain"], "arrivee": arrival[token],
                   "rang_precedent": None, "devant": None, "derriere": None}
            out.append(row)
        self.add_previous_ranks(out)
        for key, rows_in_order in (("devant", out), ("derriere", out[::-1])):
            neighbour, last = None, None  # le joueur le plus proche au score strictement différent
            for row in rows_in_order:
                if last is not None and row["score"] != last["score"]:
                    neighbour = {"nom": last["nom"], "rang": last["rang"], "points": last["score"]}
                row[key], last = neighbour, row
        return out

    def add_previous_ranks(self, rows):
        """Rang avant la dernière question révélée ; None tant qu'il n'y en a qu'une (personne n'était classé)."""
        revealed = len(self.questions) if self.phase == "fin" else self.index + (self.phase != "question")
        if revealed < 2:
            return
        previous, rank = None, 0
        for position, row in enumerate(sorted(rows, key=lambda r: r["gain"] - r["score"]), 1):
            points = row["score"] - row["gain"]
            if points != previous:
                rank, previous = position, points
            row["rang_precedent"] = rank

    # ---- vues
    def public_question(self, with_answer):
        q = self.questions[self.index]
        data = {"numero": self.index + 1, "total": len(self.questions), "texte": q["q"], "choix": q["choix"]}
        if with_answer:
            data["bonne"] = q["bonne"]
            data["explication"] = q.get("explication", "")
        return data

    def view_team(self, token):
        phase = self.effective_phase()
        now = time.time()
        view = {"titre": self.quiz.get("titre", ""), "phase": phase, "total": len(self.questions),
                "duree": self.duration(), "solo": bool(self.quiz.get("solo")), "bareme": SCORING,
                **self.clock(phase, now)}
        if token not in self.teams:
            view["equipe"] = None
            return view
        view["equipe"] = self.teams[token]
        view["equipes"] = len(self.teams)
        if phase in ("question", "fermee", "reponse"):
            view["question"] = self.public_question(with_answer=(phase == "reponse"))
            view["restant"] = self.remaining(now)
            view["ma_reponse"] = self.current_answers().get(token)
        if phase in ("reponse", "fin"):
            row = self.row(token)
            view.update({k: row[k] for k in ("score", "rang", "rang_precedent", "points_question", "bonnes", "serie",
                                             "gain", "vitesse", "bonus_serie", "arrivee", "devant", "derriere")
                         if k in row})
        return view

    def view_host(self, host=""):
        phase = self.effective_phase()
        now = time.time()
        view = {"titre": self.quiz.get("titre", ""), "sous_titre": self.quiz.get("sous_titre", ""),
                "phase": phase, "total": len(self.questions), "duree": self.duration(),
                "url": f"{host}/{self.slug}",
                "solo": bool(self.quiz.get("solo")), "bareme": SCORING,
                "equipes": [{"jeton": t, "nom": n, "arrivee": i} for i, (t, n) in enumerate(self.teams.items(), 1)], **self.clock(phase, now)}
        if phase in ("question", "fermee", "reponse"):
            answers = self.current_answers()
            view["question"] = self.public_question(with_answer=(phase == "reponse"))
            view["restant"] = self.remaining(now)
            view["ont_repondu"] = [t for t in self.teams if t in answers]
            if phase == "reponse":
                view["repartition"] = {
                    letter: [self.teams[t] for t, l in answers.items() if l == letter and t in self.teams]
                    for letter in LETTERS[:len(view["question"]["choix"])]}
        if phase in ("reponse", "fin"):
            view["classement"] = [{k: v for k, v in r.items() if k not in NEIGHBOURS} for r in self.ranking()]
        return view

    # ---- actions
    def join(self, name):
        name = " ".join(str(name).split())[:MAX_NAME]
        if not name:
            raise ValueError("Choisissez un nom ou un pseudo.")
        if name.lower() in (n.lower() for n in self.teams.values()):
            raise ValueError("Ce nom est déjà pris : choisissez-en un autre.")
        if len(self.teams) >= max_players(self.quiz):
            raise ValueError("La partie est complète.")
        token = secrets.token_urlsafe(12)
        self.teams[token] = name
        self.changed()
        return token, name

    def answer(self, token, letter):
        if token not in self.teams:
            raise LookupError
        if self.effective_phase() != "question":
            raise ValueError("Les réponses sont closes.")
        if letter not in LETTERS[:len(self.questions[self.index]["choix"])]:
            raise ValueError("Réponse inconnue.")
        self.current_answers()[token] = letter
        self.times.setdefault(str(self.index), {})[token] = round(self.duration() - (self.deadline - time.time()), 2)
        self.changed()

    def next(self):
        phase = self.effective_phase()
        self.changed()
        if phase == "accueil" or phase == "reponse":
            if self.index + 1 >= len(self.questions):
                self.phase = "fin"
                return
            self.index += 1
            self.phase = "question"
            self.deadline = time.time() + self.duration()
        elif phase in ("question", "fermee"):
            self.phase = "reponse"

    def restart(self, keep_teams):
        self.quiz = load_quiz(self.slug) or self.quiz
        self.phase, self.index, self.deadline, self.answers, self.times, self.archived = "accueil", -1, 0, {}, {}, False
        if not keep_teams:
            self.teams = {}
        self.changed()

    def remove(self, token):
        self.teams.pop(token, None)
        for answers in list(self.answers.values()) + list(self.times.values()):
            answers.pop(token, None)
        self.changed()

    def dump(self):
        return {"phase": self.phase, "index": self.index, "deadline": self.deadline, "teams": self.teams,
                "answers": self.answers, "times": self.times, "archived": self.archived}
