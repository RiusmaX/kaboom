"""Ligne de commande : serve, check, motdepasse."""
import argparse
import getpass
import sys
from pathlib import Path

from . import motdepasse, reglages, valeurs
from .fichiers import check
from .serveur import Handler, Server


DESCRIPTION = "Quiz : quiz en direct pour la salle de cours, un fichier JSON par quiz."


def main(argv=None):
    ap = argparse.ArgumentParser(description=DESCRIPTION)
    # hors de l'aide : la ligne de commande affichée ne change pas ; voir exemples/quiz.toml
    ap.add_argument("--config", type=Path, help=argparse.SUPPRESS)
    ap.add_argument("--quizzes", type=Path)
    ap.add_argument("--data", type=Path)
    sub = ap.add_subparsers(dest="cmd", metavar="{serve,check}")
    serve = sub.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=3481)
    sub.add_parser("check", help="vérifie les fichiers de quiz")
    # motdepasse : sans help=, donc hors de l'aide (figée par la caractérisation) ; le premier lancement l'annonce
    sub.add_parser("motdepasse")
    args = ap.parse_args(argv)
    if not args.cmd:  # à la main : argparse nommerait la liste au lieu de "cmd"
        ap.error("the following arguments are required: cmd")
    try:
        reglages.charger(args.config)
    except reglages.Erreur as exc:
        print(f"Réglages refusés. {exc}", file=sys.stderr)
        return 2
    valeurs.QUIZ_DIR = args.quizzes or valeurs.QUIZ_DIR  # la ligne de commande prime
    valeurs.DATA_DIR = args.data or valeurs.DATA_DIR

    if args.cmd == "check":
        return check()
    if args.cmd == "motdepasse":
        return changer()

    nouveau = None
    if valeurs.PROTECTION == "motdepasse":
        try:
            if motdepasse.lire() is None:
                nouveau = motdepasse.tirer()
        except (OSError, ValueError):
            print(f"{motdepasse.fichier()} est illisible : lancer la sous-commande motdepasse.", file=sys.stderr)
            return 2
    server = Server((args.host, args.port), Handler)
    print(f"quiz sur http://{args.host}:{args.port}", flush=True)
    if nouveau:  # après la prise du port : un lancement raté n'enregistre pas un mot de passe jamais lu
        motdepasse.enregistrer(nouveau)
        if sys.stdout.isatty():
            annonce = f"Mot de passe formateur (affiché cette seule fois, à noter) : {nouveau}"
        else:  # service : la sortie est conservée dans le journal, le mot de passe n'y va pas
            motdepasse.ecrire_prive(motdepasse.fichier_initial(), nouveau + "\n")
            annonce = (f"Mot de passe formateur à lire dans {motdepasse.fichier_initial().resolve()} "
                       "(effacé à la première connexion)")
        print(f"{annonce}\n"
              "Écran formateur : /ecran/ ; pour changer le mot de passe : python3 app/quiz.py motdepasse", flush=True)
    server.serve_forever()


def changer():
    """Saisie masquée plutôt que tirage : le formateur choisit un mot de passe qu'il retient ; vide, on en tire un."""
    try:
        mot = getpass.getpass("Nouveau mot de passe (Entrée pour en tirer un) : ").strip()
        if mot and getpass.getpass("Le même, encore une fois : ").strip() != mot:
            print("Les deux saisies diffèrent : rien n'a changé.", file=sys.stderr)
            return 1
    except (EOFError, KeyboardInterrupt):
        print("\nAbandon : rien n'a changé.", file=sys.stderr)
        return 1
    if mot and len(mot) < motdepasse.MINIMUM:
        print(f"Trop court : au moins {motdepasse.MINIMUM} signes. Rien n'a changé.", file=sys.stderr)
        return 1
    tire = "" if mot else motdepasse.tirer()
    motdepasse.enregistrer(mot or tire)
    if tire:
        print(f"Mot de passe formateur (affiché cette seule fois, à noter) : {tire}")
    print("Mot de passe enregistré ; les sessions ouvertes sont fermées.")
    return 0
