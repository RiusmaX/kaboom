# 1. Installer et jouer une première partie

Comptez dix minutes. Il vous faut un ordinateur, un téléphone et un réseau wifi commun aux deux.

## Vérifier Python

Ouvrez un terminal et tapez :

```sh
python3 --version
```

Il faut la version 3.11 ou une plus récente. Sinon, installez-la depuis python.org. Kaboom n'utilise que ce qui est
livré avec Python : pas de `pip install`, sauf sous Windows.

### Sous Windows

La commande s'appelle `python`, pas `python3`. En dépannage, si l'heure notée dans les résultats suit mal le fuseau de
Paris, `python -m pip install tzdata` ajoute la liste des fuseaux horaires ; sans elle, Kaboom prend l'heure de
l'ordinateur.

## Récupérer Kaboom

Avec git, en remplaçant `https://github.com/RiusmaX/kaboom` par l'adresse de la page du projet :

```sh
git clone https://github.com/RiusmaX/kaboom kaboom
cd kaboom
```

Sans git, téléchargez l'archive du projet, décompressez-la et ouvrez un terminal dans le dossier obtenu. Toutes les
commandes de ce tutoriel se lancent depuis ce dossier.

## Lancer

```sh
python3 app/quiz.py --quizzes exemples/quizzes serve --host 0.0.0.0
```

`--quizzes` désigne le dossier des quiz, ici ceux d'exemple. `--host 0.0.0.0` laisse les téléphones du réseau se
connecter ; sans cette option, seul votre ordinateur voit l'application. Le port est le 3481 (`--port` le change).

![Le terminal au premier lancement](images/01-premier-lancement.png)

Le mot de passe formateur est tiré au premier lancement et affiché cette seule fois. Notez-le. Kaboom n'en garde
qu'une empreinte, dans le dossier `data/` créé à côté de `app/`. Si la sortie n'est pas un terminal (certains
éditeurs, sortie redirigée), il n'est pas affiché : lisez-le dans `data/motdepasse-initial.txt`, effacé à la
première connexion. Si vous le perdez, voyez le
[dépannage](05-depannage.md#mot-de-passe-perdu).

Laissez le terminal ouvert : le fermer, ou faire Ctrl+C, arrête le quiz.

## Trouver l'adresse de votre ordinateur

Dans un second terminal :

| Système | Commande |
| --- | --- |
| Windows | `ipconfig`, ligne « Adresse IPv4 » |
| macOS | `ipconfig getifaddr en0` |
| Linux | `hostname -I` |

Vous obtenez quelque chose comme `192.168.1.20`. Si Linux en liste plusieurs, prenez en général la première qui commence
par `192.168.` ou `10.`. Évitez celles en `172.` ou `100.`, souvent celles de Docker ou d'un VPN.

## Ouvrir l'écran

Dans le navigateur de l'ordinateur, ouvrez `http://192.168.1.20:3481/ecran/` avec votre propre adresse. N'utilisez pas
`localhost` : le QR code reprend l'adresse de la page, et un téléphone qui lit `localhost` se cherche lui-même.

Saisissez le mot de passe.

![La page de connexion du formateur](images/02-connexion.png)

La liste des quiz s'affiche. Choisissez « Essai d'installation ».

## Jouer

Sur un téléphone connecté au même wifi, scannez le QR code, entrez un prénom et validez. Il apparaît à l'écran.
Cliquez sur « Démarrer le quiz », répondez sur le téléphone, puis appuyez sur la flèche droite du clavier pour
afficher la réponse. Encore une fois pour la deuxième question, et ainsi de suite jusqu'au podium.

![Le téléphone à l'inscription](images/04-telephone-inscription.png)

Si le téléphone n'affiche rien, le wifi isole probablement les appareils, ou un pare-feu bloque le port : voyez le
[dépannage](05-depannage.md).

Suite : [écrire votre quiz](02-ecrire-un-quiz.md).
