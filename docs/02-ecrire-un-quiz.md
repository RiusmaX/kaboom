# 2. Écrire un quiz

Un quiz est un fichier texte au format JSON. Son nom donne l'adresse : `reseau.json` se joue sur `/reseau`. Utilisez
des minuscules, des chiffres et des tirets, 64 signes au plus, en commençant par une lettre ou un chiffre. Les noms
`connexion`, `deconnexion` et `resultats` sont réservés.

## Préparer votre dossier

Rangez vos quiz dans un dossier `quizzes/` à côté de `app/`. C'est celui que Kaboom lit quand on ne précise rien.
Partez d'un exemple (créez le dossier à la main sous Windows) :

```sh
mkdir -p quizzes
cp exemples/quizzes/essai.json quizzes/mon-quiz.json
```

## Le format

```json
{
  "titre": "Les bases du réseau",
  "sous_titre": "Séance 2",
  "duree": 30,
  "solo": false,
  "questions": [
    {
      "q": "Que désigne le sigle URL ?",
      "choix": ["Un câble", "L'adresse d'une ressource", "Un format d'image"],
      "bonne": "B",
      "explication": "C'est l'adresse qui permet de retrouver une page ou un fichier."
    },
    {
      "q": "Le web et Internet sont la même chose.",
      "choix": ["Vrai", "Faux"],
      "bonne": "B"
    }
  ]
}
```

Chaque question a un énoncé (`q`), de deux à quatre réponses (`choix`) et la lettre de la bonne (`bonne`, en
majuscule : `A` pour la première, `B` pour la deuxième, etc.). L'`explication` est facultative. Elle s'affiche à la
révélation, sur l'écran et sur les téléphones.

Visez 140 signes au plus par question et 70 par réponse : au-delà, le texte s'affiche encore en entier mais en plus
petit, et `check` le signale par une ligne « attention » sans refuser le quiz.

Les réglages du quiz :

| Champ | Effet | Sans lui |
| --- | --- | --- |
| `titre`, `sous_titre` | affichés à l'écran | vides |
| `duree` | secondes par question | 30 |
| `solo` | `true` : chacun joue avec son prénom ou un pseudo ; `false` : un téléphone par équipe | équipes |
| `max_joueurs` | nombre entier de 1 à 500 | 300 |
| `theme` | nom d'un fichier de `static/themes/`, sans `.css` ; `""` pour le thème neutre | le thème de l'installation |
| `code` | code de l'écran, voir [le chapitre 3](03-animer.md#ouvrir-lécran-avec-un-code-court) | pas de code propre |
| `open` | `false` ferme le quiz sans l'effacer | ouvert |

Le joueur de trop reçoit « La partie est complète. ». La tenue a été mesurée jusqu'à 300 joueurs, pas au-delà.

Pour le thème, créez votre fichier comme expliqué dans le [dépannage](05-depannage.md#changer-les-couleurs), puis
ajoutez par exemple `"theme": "exemple"` au quiz.

## Vérifier

```sh
python3 app/quiz.py check
```

La commande lit tous les fichiers de `quizzes/` et rend une ligne par quiz. Pour un autre dossier, placez l'option
avant `check` :

```sh
python3 app/quiz.py --quizzes exemples/quizzes check
```

![Le résultat de check sur les quiz d'exemple](images/12-check.png)

Les erreurs courantes :

| Ce que dit `check` | Ce qu'il faut corriger |
| --- | --- |
| `Expecting ',' delimiter: line 8 column 5` | une virgule manque à la ligne indiquée |
| `Expecting property name enclosed in double quotes` | souvent une virgule en trop avant `}` |
| `Expecting value` ou `Illegal trailing comma` | souvent une virgule en trop avant `]` |
| `'bonne'` (ou `'q'`, `'choix'`, `'questions'`) | ce champ manque |
| `question 3 : 2 à 4 choix` | la question 3 a une seule réponse, ou plus de quatre |
| `question 3 : bonne réponse hors choix` | la lettre ne correspond à aucune réponse |
| `max_joueurs doit être un nombre entier de 1 à 500` | valeur hors limites, ou écrite entre guillemets |
| `theme : le fichier static/themes/x.css n'existe pas` | nom de thème mal écrit |

`check` ne contrôle pas le nom du fichier, hormis les trois noms réservés : un fichier qui en porte un
est simplement ignoré. Un fichier `Mon Quiz.json` passe le
contrôle mais reste introuvable : renommez-le `mon-quiz.json`.

## Publier une modification

Rien à redémarrer pour un nouveau fichier : il est jouable aussitôt. Pour un quiz dont une partie est déjà ouverte,
la nouvelle version est prise quand vous cliquez sur « Recommencer » ou « Tout effacer ».

Si vous avez lancé Kaboom avec `--quizzes exemples/quizzes` au chapitre 1, arrêtez-le (Ctrl+C) et relancez-le sans
cette option pour jouer les vôtres :

```sh
python3 app/quiz.py serve --host 0.0.0.0
```

Suite : [animer une séance](03-animer.md).
