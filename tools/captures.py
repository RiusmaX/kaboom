#!/usr/bin/env python3
"""Captures du tutoriel, rejouables : python3 tools/captures.py [--sortie docs/images]

Lance une instance jetable (dossier temporaire, mode "motdepasse", quiz d'exemple), joue une partie avec des équipes
inventées et écrit les images dans docs/images/. Demande Playwright et son Chromium :
    pip install playwright && playwright install chromium
L'application, elle, n'a besoin d'aucune dépendance. Linux ou macOS (le premier lancement passe par un pseudo-terminal).
"""
import argparse
import html
import json
import os
import pty
import re
import select
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

RACINE = Path(__file__).resolve().parent.parent
LANCEUR = RACINE / "app" / "quiz.py"
SLUG = "culture-numerique"
HOTE = "quiz.example.org"  # adresse affichée à l'écran et dans le QR code, renvoyée vers l'instance locale
MON_EQUIPE = "Les Lucioles"
EQUIPES = ["Les Pixels", "Octets Libres", "Team Ping", "Les Routeurs", "Cache Cash", "Bit à Bit", "Les Cookies"]
MASQUE = "••••••••••••"
# une ligne par équipe simulée, un chiffre par question : 1 juste, 0 faux
JUSTES = ["11010110", "11101101", "01111011", "11011110", "10111111", "11110111", "10101011"]


def port_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def premier_lancement(commande, journal):
    """Démarre le serveur sur un pseudo-terminal, seul cas où le mot de passe s'affiche : (processus, fd, texte)."""
    maitre, esclave = pty.openpty()
    processus = subprocess.Popen(commande, stdout=esclave, stderr=journal)
    os.close(esclave)
    texte, fin = b"", time.time() + 20
    while time.time() < fin and not (b"motdepasse" in texte and texte.endswith(b"\n")):
        if select.select([maitre], [], [], 0.2)[0]:
            texte += os.read(maitre, 4096)
        elif processus.poll() is not None:
            break
    return processus, maitre, texte.decode("utf-8", "replace").replace("\r", "")


def appel(port, chemin, corps):
    requete = urllib.request.Request(f"http://127.0.0.1:{port}{chemin}", json.dumps(corps).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(requete, timeout=10) as reponse:
        return json.load(reponse)


def sans_metadonnees(image):
    """Ne garde d'un PNG que ce qui sert à l'afficher : ni texte, ni date, ni EXIF."""
    donnees, garde, i = image.read_bytes(), [], 8
    while i < len(donnees):
        longueur = struct.unpack(">I", donnees[i:i + 4])[0]
        if donnees[i + 4:i + 8] in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"):
            garde.append(donnees[i:i + 12 + longueur])
        i += 12 + longueur
    image.write_bytes(donnees[:8] + b"".join(garde))


def photo(page, sortie, nom, attente=0.4, element=None):
    time.sleep(attente)
    fichier = sortie / f"{nom}.png"
    (page.locator(element) if element else page).screenshot(path=str(fichier))
    sans_metadonnees(fichier)
    print(f"{fichier.name}  {fichier.stat().st_size // 1024} Ko", flush=True)


def terminal(navigateur, sortie, nom, commande, texte):
    page = navigateur.new_page(viewport={"width": 1100, "height": 600})
    page.set_content(
        "<style>body{margin:0}pre{margin:0;padding:28px 32px;background:#14161c;color:#e8e8ee;"
        "font:17px/1.6 ui-monospace,Menlo,Consolas,'DejaVu Sans Mono',monospace;white-space:pre-wrap}"
        f"b{{color:#8fd6a0}}</style><pre><b>$</b> {html.escape(commande)}\n{html.escape(texte.rstrip())}</pre>")
    photo(page, sortie, nom, element="pre")
    page.close()


def partie(navigateur, sortie, port, mot, questions, erreurs):
    """Joue le quiz d'exemple de bout en bout, un écran et un téléphone dans le même navigateur."""
    def surveiller(contexte):
        contexte.on("console", lambda m: erreurs.append(m.text) if m.type == "error" else None)
        contexte.on("weberror", lambda e: erreurs.append(str(e.error)))
        return contexte.new_page()

    base = f"http://{HOTE}"
    ecran = surveiller(navigateur.new_context(viewport={"width": 1920, "height": 1080}, locale="fr-FR"))
    tel = surveiller(navigateur.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                            has_touch=True, locale="fr-FR"))
    ecran.goto(f"{base}/ecran/{SLUG}")
    ecran.wait_for_url(f"{base}/ecran/connexion")
    photo(ecran, sortie, "02-connexion")
    ecran.fill("#motdepasse", mot)
    ecran.click("button[type=submit]")
    ecran.wait_for_url(f"{base}/ecran/")
    ecran.goto(f"{base}/ecran/{SLUG}")

    tel.goto(f"{base}/{SLUG}")
    tel.fill("#nom", MON_EQUIPE)
    photo(tel, sortie, "04-telephone-inscription")
    tel.click("button[type=submit]")
    tel.wait_for_selector(".regles-tel")
    jetons = [appel(port, f"/api/{SLUG}/rejoindre", {"nom": nom})["jeton"] for nom in EQUIPES]
    ecran.wait_for_selector("#qr svg")
    ecran.wait_for_selector(f"#compte:text-is('{len(EQUIPES) + 1}')")
    photo(ecran, sortie, "03-accueil", 1.5)
    ecran.keyboard.press("j")
    ecran.wait_for_selector("#joueurs li")
    photo(ecran, sortie, "11-panneau-joueurs")
    ecran.keyboard.press("Escape")

    def repondre(numero, equipes):
        """Réponses écrites d'avance : un classement étalé, le même à chaque tirage (la rapidité mise à part)."""
        question = questions[numero]
        fausses = [lettre for lettre in "ABCD"[:len(question["choix"])] if lettre != question["bonne"]]
        for k in equipes:
            lettre = question["bonne"] if JUSTES[k][numero % len(JUSTES[k])] == "1" else fausses[k % len(fausses)]
            appel(port, f"/api/{SLUG}/repondre", {"jeton": jetons[k], "lettre": lettre})

    for numero, question in enumerate(questions):
        ecran.keyboard.press("ArrowRight")
        ecran.wait_for_selector("#app main.question")
        bouton = f'.choix button[data-l="{question["bonne"]}"]'
        tel.wait_for_selector(f"#droite:has-text('Question {numero + 1} /')")
        if numero == 0:
            photo(tel, sortie, "05-telephone-question", 1)
            repondre(numero, range(5))
            ecran.wait_for_selector("#nb-rep:text-is('5')")
            photo(ecran, sortie, "07-ecran-question", 1)
        else:
            repondre(numero, range(len(jetons)))
        tel.click(bouton)
        tel.wait_for_selector("#full:not([hidden])")
        if numero == 0:
            photo(tel, sortie, "06-telephone-carte-a-lever")
            repondre(numero, range(5, len(jetons)))
        ecran.keyboard.press("ArrowRight")
        ecran.wait_for_selector("#app main.revel")
        tel.wait_for_selector("main.resultat")
        if numero == 2:  # troisième question : le classement bouge et des séries s'affichent
            photo(ecran, sortie, "08-ecran-revelation", 4)
            photo(tel, sortie, "08-telephone-revelation", 0)

    ecran.keyboard.press("ArrowRight")
    ecran.wait_for_selector("#app main.final")
    photo(ecran, sortie, "09-podium", 5)  # après les marches et les confettis
    ecran.keyboard.press("ArrowRight")
    ecran.wait_for_selector("#app main.complet .col li")
    photo(ecran, sortie, "10-classement", 2.5)


def main():
    ap = argparse.ArgumentParser(description="Captures du tutoriel, à partir d'une instance jetable.")
    ap.add_argument("--sortie", type=Path, default=RACINE / "docs" / "images")
    sortie = ap.parse_args().sortie
    sortie.mkdir(parents=True, exist_ok=True)
    erreurs = []
    with tempfile.TemporaryDirectory(prefix="kaboom-captures-") as tmp:
        tmp = Path(tmp)
        quizzes = shutil.copytree(RACINE / "exemples" / "quizzes", tmp / "quizzes")
        reglages = tmp / "quiz.toml"  # un quiz.toml posé à la racine du dépôt ne doit pas changer les images
        reglages.write_text('protection = "motdepasse"\n', encoding="utf-8")
        base = [sys.executable, str(LANCEUR), "--config", str(reglages), "--quizzes", str(quizzes),
                "--data", str(tmp / "data")]
        controle = subprocess.run(base + ["check"], capture_output=True, text=True, check=True, timeout=30).stdout
        port = port_libre()
        with open(tmp / "serveur.log", "w", encoding="utf-8") as journal:
            serveur, fd, annonce = premier_lancement(base + ["serve", "--port", str(port)], journal)
        try:
            trouve = re.search(r"à noter\) : (\S+)", annonce)
            if not trouve:
                raise SystemExit("Le serveur n'a pas affiché de mot de passe :\n" + (tmp / "serveur.log").read_text())
            mot = trouve.group(1)
            # L'image montre la commande du tutoriel : mot de passe masqué, adresse de l'instance jetable remplacée.
            annonce = annonce.replace(mot, MASQUE).replace(f"127.0.0.1:{port}", "0.0.0.0:3481")
            with sync_playwright() as pw:
                navigateur = pw.chromium.launch(args=["--no-sandbox", f"--host-resolver-rules=MAP {HOTE} 127.0.0.1:{port}"])
                terminal(navigateur, sortie, "01-premier-lancement", "python3 app/quiz.py serve --host 0.0.0.0", annonce)
                questions = json.loads((quizzes / f"{SLUG}.json").read_text(encoding="utf-8"))["questions"]
                partie(navigateur, sortie, port, mot, questions, erreurs)
                terminal(navigateur, sortie, "12-check", "python3 app/quiz.py --quizzes exemples/quizzes check", controle)
                navigateur.close()
        finally:
            serveur.terminate()
            serveur.wait(10)
            os.close(fd)
    if erreurs:
        raise SystemExit("Erreurs dans la console du navigateur :\n" + "\n".join(sorted(set(erreurs))))
    print(f"Captures écrites dans {sortie}")


if __name__ == "__main__":
    main()
