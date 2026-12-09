"""Pages HTML (le script et le style sont des fichiers statiques servis par Caddy)."""
import html
import json
import re
from datetime import datetime

from . import valeurs
from .fichiers import load_quiz
from .statiques import dans_static


def browser_color(theme):
    """La variable --barre-navigateur du thème : la balise meta ne sait pas lire une feuille de style."""
    color = ""
    for name in ["theme.css"] + ([f"themes/{theme}.css"] if theme else []):
        path = dans_static(name)
        if path is None:
            continue
        try:
            found = re.findall(r"--barre-navigateur:\s*([^;{}]+);", path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        color = found[-1].strip() if found else color
    return color


def theme_of(quiz):
    return quiz.get("theme", valeurs.THEME)


def icon_link():
    kind = {".png": 'image/png" sizes="32x32', ".svg": "image/svg+xml", ".ico": "image/x-icon"}[valeurs.ICONE[-4:]]
    return f'<link rel="icon" type="{kind}" href="{html.escape(valeurs.ICONE)}">'


def page(title, body_class, data, inner, theme=None):
    theme = valeurs.THEME if theme is None else theme
    extra = f'\n<link rel="stylesheet" href="/static/themes/{theme}.css?v=1">' if theme else ""
    attrs = " ".join(f'data-{k}="{html.escape(str(v), quote=True)}"' for k, v in data.items())
    return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="robots" content="noindex, nofollow">
<meta name="theme-color" content="{html.escape(browser_color(theme))}">
<title>{html.escape(title)}</title>
{icon_link()}
<link rel="apple-touch-icon" href="{html.escape(valeurs.ICONE_TEL)}">
<link rel="stylesheet" href="/static/theme.css?v=3">{extra}
<link rel="stylesheet" href="/static/quiz.css?v=12">
</head>
<body class="{body_class}" {attrs}>
{inner}
</body>
</html>
"""


def home_page():
    name = html.escape(valeurs.MARQUE_NOM)
    brand = (f'<img class="logo" src="{html.escape(valeurs.MARQUE_LOGO)}" alt="{name}">' if valeurs.MARQUE_LOGO
             else f"<h1>{name}</h1>")
    mention = f'\n  <p class="muted">{html.escape(valeurs.MARQUE_MENTION)}</p>' if valeurs.MARQUE_MENTION else ""
    return page(valeurs.MARQUE_NOM, "home", {}, f"""<main class="home">
  {brand}
  <form id="code" class="card">
    <label for="slug">Code du quiz</label>
    <input id="slug" name="slug" autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="nom-du-quiz" required>
    <button type="submit">Rejoindre</button>
  </form>{mention}
</main>
<script src="/static/accueil.js?v=1"></script>""")


def player_page(slug, quiz):
    return page(quiz.get("titre") or valeurs.MARQUE_NOM, "player", {"slug": slug}, """<link rel="stylesheet" href="/static/joueur.css?v=4">
<div id="app" class="tel"><main class="attente"><p>Connexion…</p></main></div>
<script src="/static/joueur.js?v=11"></script>""", theme_of(quiz))


def login_page():
    return page(f"{valeurs.MARQUE_NOM} · connexion", "home", {}, """<main class="home">
  <form id="connexion" class="card" method="post" action="/ecran/connexion">
    <label for="motdepasse">Mot de passe formateur</label>
    <input id="motdepasse" name="motdepasse" type="password" autocomplete="current-password" maxlength="200" required autofocus>
    <p class="error" id="err" role="alert" hidden></p>
    <button type="submit">Se connecter</button>
  </form>
</main>
<script src="/static/connexion.js?v=1"></script>""")


def logout_form():
    """Le bouton de déconnexion de la liste des quiz, en mode "motdepasse" seulement."""
    if valeurs.PROTECTION != "motdepasse":
        return ""
    return """
  <form id="deconnexion" method="post" action="/ecran/deconnexion"><button type="submit" class="button">Se déconnecter</button></form>
<script src="/static/connexion.js?v=1"></script>"""


def code_page(slug, quiz):
    return page((quiz.get("titre") or valeurs.MARQUE_NOM) + " · écran", "home", {"slug": slug}, """<main class="home">
  <form id="code-hote" class="card">
    <label for="code">Code de l'écran</label>
    <input id="code" autocomplete="off" autocapitalize="characters" spellcheck="false" maxlength="12" required autofocus>
    <p class="error" id="err" hidden></p>
    <button type="submit">Ouvrir l'écran</button>
  </form>
</main>
<script src="/static/animer.js?v=1"></script>""", theme_of(quiz))


def host_page(slug, quiz, base="/ecran"):
    logout, script = "", ""
    if valeurs.PROTECTION == "motdepasse" and base == "/ecran":
        logout = """
  <form id="deconnexion" method="post" action="/ecran/deconnexion"><button type="submit">Se déconnecter</button></form>"""
        script = """
<script src="/static/connexion.js?v=1"></script>"""
    return page((quiz.get("titre") or valeurs.MARQUE_NOM) + " · écran", "host", {"slug": slug, "base": base}, """<link rel="stylesheet" href="/static/ecran.css?v=5">
<div id="app" class="ecran"></div>
<canvas id="confetti" aria-hidden="true"></canvas>
<nav id="controls">
  <button data-action="suivant" title="Flèche droite, espace ou télécommande">Suivant →</button>
  <button data-action="joueurs" title="Chercher et retirer un nom (touche J)">Joueurs</button>
  <button data-action="recommencer" data-confirm="Recommencer la partie en gardant les équipes ?">Recommencer</button>
  <button data-action="effacer" data-confirm="Tout effacer, équipes comprises ?">Tout effacer</button>
  <button data-action="plein-ecran">Plein écran</button>""" + logout + """
</nav>
<script src="/static/ecran.js?v=13"></script>""" + script, theme_of(quiz))


def host_index():
    items = []
    for path in sorted(valeurs.QUIZ_DIR.glob("*.json")):
        quiz = load_quiz(path.stem)
        if quiz:
            items.append(f'<li><a href="/ecran/{path.stem}">{html.escape(quiz.get("titre", path.stem))}</a>'
                         f' <code>{path.stem}</code> · {len(quiz["questions"])} questions</li>')
    done = []
    for path in sorted((valeurs.DATA_DIR / "resultats").glob("*.json"), reverse=True):
        done.append(f'<li><a href="/ecran/resultats/{path.stem}">{html.escape(path.stem)}</a></li>')
    return page(f"{valeurs.MARQUE_NOM} · écrans", "home", {}, f"""<main class="home list">
  <h1>Quiz en ligne</h1>
  <ul>{''.join(items) or '<li>Aucun quiz ouvert.</li>'}</ul>
  <h1>Parties terminées</h1>
  <ul>{''.join(done) or '<li>Aucune pour le moment.</li>'}</ul>{logout_form()}
</main>""")


def nice_date(stamp):
    """2026-11-02-1012 -> 02/11/2026 à 10 h 12"""
    try:
        d = datetime.strptime(stamp, "%Y-%m-%d-%H%M")
    except ValueError:
        return stamp
    return d.strftime("%d/%m/%Y à %H h %M").replace(" h ", "\u00a0h\u00a0")


def results_page(name):
    """Bilan d'une partie archivée : classement, puis équipes justes question par question."""
    if not re.match(r"^[a-z0-9-]+$", name):
        return None
    try:
        data = json.loads((valeurs.DATA_DIR / "resultats" / f"{name}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    def e(valeur):  # rien du fichier archivé n'est écrit tel quel
        return html.escape(str(valeur))

    board = "".join(f"<tr><td>{e(r['rang'])}</td><td>{e(r['nom'])}</td><td>{e(r['score'])}</td>"
                    f"<td>{e(r.get('bonnes', ''))}</td></tr>" for r in data["classement"])
    total = data.get("equipes", 0)
    rows = "".join(f"<tr class=\"{'weak' if total and len(q['justes']) * 2 < total else ''}\"><td>{e(q['numero'])}</td>"
                   f"<td>{e(q['texte'])}</td><td>{e(q['bonne'])}</td><td>{len(q['justes'])} / {total}</td>"
                   f"<td>{e(', '.join(q['justes']))}</td></tr>" for q in data.get("questions", []))
    return page(f"{valeurs.MARQUE_NOM} · résultats", "results", {}, f"""<main class="results">
  <p><a href="/ecran/">← Tous les quiz</a></p>
  <h1>{e(data.get('titre') or data['quiz'])}</h1><p class="muted">Partie du {e(nice_date(data['date']))}</p>
  <h2>Classement</h2>
  <table><tr><th>Rang</th><th>Équipe</th><th>Points</th><th>Bonnes réponses</th></tr>{board}</table>
  <h2>Question par question</h2>
  <p class="muted">En orange : moins de la moitié des équipes a trouvé, la notion mérite un rappel.</p>
  <table><tr><th>N°</th><th>Question</th><th>Réponse</th><th>Justes</th><th>Équipes</th></tr>{rows}</table>
</main>""")


def not_found_page():
    return page("Introuvable", "home", {}, """<main class="home"><div class="card">
  <h1>Quiz introuvable</h1><p>Vérifiez le code donné par le formateur.</p>
  <a class="button" href="/">Saisir un autre code</a></div></main>""")
