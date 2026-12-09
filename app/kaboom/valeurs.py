"""Réglages en vigueur, remplis par `reglages` à partir de quiz.toml ; ici, les valeurs sans fichier.

Les autres modules les lisent par `valeurs.NOM` à chaque usage : le lanceur et les tests peuvent donc les remplacer
après l'import.
"""
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

RACINE = Path(__file__).resolve().parents[2]  # le dossier qui contient app/ et static/
STATIC_DIR = RACINE / "static"

# Adresse publique : "" = celle de la requête (en-tête Host)
ADRESSE = ""
PROTECTION = "motdepasse"  # écran formateur : mot de passe ; "proxy" : l'en-tête posé par le serveur mandataire

# Dossiers
QUIZ_DIR = RACINE / "quizzes"
DATA_DIR = RACINE / "data"

try:
    PARIS = ZoneInfo("Europe/Paris")  # le VPS est à l'heure UTC, la salle de cours non
except ZoneInfoNotFoundError:  # Windows sans le paquet tzdata
    PARIS = None  # datetime.now(None) : l'heure locale du système

# Marque
NOM_DEFAUT = "Kaboom"
MENTION_DEFAUT = "proposé par Sergent.dev"
MARQUE_NOM = NOM_DEFAUT
MARQUE_LOGO = ""  # "" : le nom s'écrit en toutes lettres
MARQUE_MENTION = MENTION_DEFAUT
ICONE_DEFAUT = "/static/icone.svg"  # onglet du navigateur
ICONE_TEL_DEFAUT = "/static/icone-180.png"  # écran d'accueil des téléphones (PNG)
ICONE, ICONE_TEL = ICONE_DEFAUT, ICONE_TEL_DEFAUT
THEME = ""  # "" : static/theme.css seul ; sinon static/themes/<nom>.css par-dessus
