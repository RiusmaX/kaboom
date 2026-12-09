# Kaboom

Un quiz en direct pour la salle de cours. Vous projetez les questions, les étudiants répondent sur leur téléphone,
le score se calcule tout seul. Un fichier par quiz, du Python, rien d'autre à installer.

![L'écran d'accueil : le QR code et les équipes qui arrivent](docs/images/03-accueil.png)

## Démarrer en cinq commandes

Il faut Python 3.11 ou plus. Remplacez `https://github.com/RiusmaX/kaboom` par l'adresse de cette page. Sous Windows, écrivez `python`
à la place de `python3` et lisez d'abord [la note Windows](docs/01-installer.md#sous-windows).

```sh
git clone https://github.com/RiusmaX/kaboom kaboom
cd kaboom
python3 --version
python3 app/quiz.py --quizzes exemples/quizzes check
python3 app/quiz.py --quizzes exemples/quizzes serve --host 0.0.0.0
```

La dernière commande affiche un mot de passe formateur, une seule fois : notez-le. Ouvrez ensuite
`http://ADRESSE_DE_VOTRE_ORDINATEUR:3481/ecran/` et choisissez « Essai d'installation ». Le chapitre 1 explique comment
trouver cette adresse.

## Le tutoriel

1. [Installer et jouer une première partie](docs/01-installer.md)
2. [Écrire un quiz](docs/02-ecrire-un-quiz.md)
3. [Animer une séance](docs/03-animer.md)
4. [Installer sur un petit serveur](docs/04-serveur.md)
5. [Dépannage](docs/05-depannage.md)

## Ce que Kaboom garde

Le nom choisi par le joueur ou l'équipe et ses réponses, dans le dossier `data/` de votre installation. L'application
n'enregistre ni adresse IP ni témoin pour les joueurs. Un serveur placé devant elle peut tenir son propre journal.

## Licence

Code ouvert, usage non commercial : PolyForm Noncommercial 1.0.0, fichier [`LICENSE`](LICENSE).

Les écoles et établissements d'enseignement peuvent l'utiliser gratuitement pour leurs cours. Les formateurs
indépendants qui interviennent à MyDigitalSchool aussi, dans leurs cours MyDigitalSchool ([`AUTORISATION-MDS.md`](AUTORISATION-MDS.md)).
Tout autre usage commercial, par exemple une formation payante donnée à votre compte hors de ce cadre ou un usage en
entreprise, demande une licence ([`LICENCE-COMMERCIALE.md`](LICENCE-COMMERCIALE.md)). En cas de doute, le texte de ces fichiers fait foi.

Kaboom est proposé par Sergent.dev.
