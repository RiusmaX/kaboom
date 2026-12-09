# Banc d'essai du quiz

Reproduit ce que voient l'écran projeté et le téléphone avec beaucoup de joueurs, et mesure la tenue du serveur.
Rien dans `app/`, `static/` ni `quizzes/` n'est modifié : `serve.py` importe le paquet `app/kaboom/` (sans `quiz.toml`,
l'origine des envois est comparée à l'hôte de la requête), le plafond passe par le champ `max_joueurs` des quiz recopiés (500, sauf `limite`) ; le service de `static/` par Caddy est tenu par
Playwright. Sans `quiz.toml`, l'application est en mode `motdepasse` : le banc lit le mot de passe tiré au premier
lancement (`data/motdepasse-initial.txt` du dossier jetable) et se connecte par la page `/ecran/connexion`. Ne pas poser de `quiz.toml`
à la racine pendant un tirage.

## Rejouer tout (captures « après » comprises)

    timeout 1800 python3 bench/banc.py all

Dépôt de sortie : `BANC_OUT` (par défaut `kaboom-captures` dans le dossier temporaire du système ; en changer pour garder les captures
d'avant une correction). Données jetables : `BANC_WORK` (par défaut `kaboom-banc` dans le dossier temporaire). Un seul script au premier plan : le serveur
est un sous-processus arrêté dans tous les cas ; vérification : `pgrep -f "quiz.py.*349"` doit être vide à la fin.
La commande `all` dure environ 20 minutes ; par étapes (chacune sous 10 minutes) :

    python3 bench/banc.py limite            # 41e joueur (max_joueurs = 40)
    python3 bench/banc.py captures 5 30     # puis : captures 60 100
    python3 bench/banc.py charge            # 100, 200, 300 joueurs, deux tirages
    python3 bench/banc.py chrono            # chrono sous latence 1 s puis coupure 5 s, sans charge puis avec 300 joueurs

## Ce que ça produit
- `<N>/ecran-1920/`, `<N>/ecran-1280/`, `<N>/tel/` (téléphone, N = 5 et 100) : une capture par étape, et `<N>/planche.html` qui les aligne
  avec le relevé de débordement de chacune ;
- `data/captures-<N>.json` : débordement, éléments hors écran ou coupés, redessins de l'écran par minute ;
- `data/charge.json` : médiane, 95e centile, maximum des temps de réponse par phase, processeur et mémoire du serveur, erreurs ;
- `data/chrono.json` : relevé seconde par seconde du chrono affiché (écran et téléphone) face au temps réel ;
- `data/limite.json` : réponse du serveur au 41e joueur et capture du téléphone.

Fichiers : `banc.py` (scénarios et mesures), `bots.py` (joueurs simulés, un processus par centaine), `serve.py` (lanceur),
`quizzes/test-charge.json` (quiz de test inventé ; la variante de 45 s du relevé du chrono est dérivée à l'exécution).
