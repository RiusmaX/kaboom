#!/usr/bin/env python3
"""Quiz : quiz en direct pour la salle de cours, un fichier JSON par quiz.

Bibliothèque standard uniquement. Le service écoute en local, derrière Caddy.
Côté étudiants (une équipe = un téléphone) :
- GET  /                         saisie du code du quiz
- GET  /<slug>                   la page de jeu
- GET  /api/<slug>/etat?j=…      état vu par l'équipe (sondé chaque seconde)
- POST /api/<slug>/rejoindre     {"nom"}  -> {"jeton", "nom"}
- POST /api/<slug>/repondre      {"jeton", "lettre"}
Côté formateur (mot de passe, ou en-tête X-Quiz-Admin posé par Caddy en mode "proxy") :
- GET  /ecran/connexion          mode "motdepasse" : connexion (POST {"motdepasse"}), /ecran/deconnexion
- GET  /ecran/                   liste des quiz
- GET  /ecran/<slug>             l'écran à projeter
- GET  /ecran/<slug>/etat        état complet
- POST /ecran/<slug>/action      {"action": suivant | recommencer | effacer | retirer, "jeton"}

Les questions vivent dans quizzes/<slug>.json, relues au lancement de chaque partie.
L'état d'une partie est gardé en mémoire et recopié dans data/parties/<slug>.json
à chaque changement : un redémarrage du service ne perd rien. À la fin d'une
partie, le classement est archivé dans data/resultats/.

Le code vit dans le paquet kaboom/, à côté de ce lanceur.

On ne garde que le nom choisi par l'équipe et ses réponses : ni IP, ni cookie de joueur.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # le service tourne en -I, qui n'y met pas ce dossier

from kaboom.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
