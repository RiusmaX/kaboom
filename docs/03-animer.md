# 3. Animer une séance

## Avant le cours

Une partie reste en l'état tant qu'on n'y touche pas, même après un redémarrage. Si vous avez essayé le quiz la veille,
ouvrez son écran et cliquez sur « Tout effacer » : vous repartez de zéro, sans les noms de test.

## Projeter

Ouvrez `/ecran/`, choisissez le quiz, puis appuyez sur la touche F pour le plein écran. Les joueurs scannent le QR
code, ou tapent l'adresse affichée sous le titre. Un nom compte 24 caractères au plus et ne peut pas être pris deux
fois. On peut rejoindre la partie en cours de route.

![L'accueil avec le QR code](images/03-accueil.png)

## Les touches

| Touche | Effet |
| --- | --- |
| flèche droite, espace, Entrée, Page suivante | étape suivante |
| J | panneau « Joueurs » |
| F | plein écran |

Une télécommande de présentation envoie en général « Page suivante » ou la flèche droite : elle fait donc avancer le
quiz. Essayez la vôtre avant le cours.

Les étapes s'enchaînent ainsi : question, révélation, question suivante. Les réponses se ferment à la fin du chrono ou
quand tout le monde a répondu, mais la bonne réponse n'apparaît que lorsque vous appuyez. Appuyer pendant le chrono
révèle tout de suite.

![Une question à l'écran](images/07-ecran-question.png)

Sur le téléphone, après avoir répondu, une grande carte de la couleur choisie s'affiche. Vous pouvez demander à la
salle de la lever à votre signal. Un toucher la referme pour changer de réponse.

![Le téléphone pendant la question](images/05-telephone-question.png)
![La carte à lever](images/06-telephone-carte-a-lever.png)

À la révélation, l'écran montre la répartition des réponses, l'explication et les cinq premiers.

![La révélation](images/08-ecran-revelation.png)

Une bonne réponse vaut 1000 points, avec un bonus de vitesse (200 au plus) et un bonus de série (50 par bonne réponse
d'affilée après la première, 150 au plus).

Après la dernière question vient le podium. S'il y a plus de trois joueurs ou équipes, appuyez encore pour le
classement complet.

![Le podium](images/09-podium.png)
![Le classement complet](images/10-classement.png)

## Les boutons

Approchez la souris du bas de l'écran : la barre apparaît. « Recommencer » relance la partie avec les mêmes joueurs.
« Tout effacer » retire aussi les joueurs. Les deux demandent confirmation.

## Retirer un nom

Doublon, plaisanterie douteuse : ouvrez le panneau avec J, cherchez le nom (accents et majuscules sont ignorés),
cliquez sur la croix et confirmez. Fermez avec « Fermer » ou Échap. En plein écran, le premier Échap quitte seulement
le plein écran. Tant que le panneau est ouvert, ni le clavier ni la télécommande ne font avancer le quiz.

![Le panneau Joueurs](images/11-panneau-joueurs.png)

## Ouvrir l'écran avec un code court

Sur un poste qui n'est pas le vôtre, vous n'avez pas forcément envie de taper le mot de passe formateur. Donnez un
code au quiz, dans son fichier :

```json
"code": "K7PM",
```

Ouvrez ensuite `/animer/mon-quiz` (le nom du fichier, pas le code) et saisissez le code. Il ouvre l'écran de ce quiz
seulement, pendant 7 jours sur ce navigateur. La liste des quiz et les résultats restent derrière le mot de passe.
Les majuscules ne comptent pas ; 12 caractères au plus. Après 10 codes faux en 10 minutes, l'adresse qui essaie est
bloquée un moment.

Pour un code qui ouvre tous les quiz, écrivez-le dans le fichier `data/code-ecran.txt`. Changer un code ferme les
accès ouverts avec l'ancien. Un code court se devine plus facilement qu'un mot de passe : changez-le s'il a circulé.

## Si le réseau tombe

La page `/cartes` affiche quatre grandes cartes A, B, C, D. Elle n'envoie rien et, une fois chargée, marche sans
réseau. Le plus sûr est de la faire ouvrir dans un second onglet au début de la séance. En cas de panne, vous lisez
la question, chacun touche sa réponse et lève son téléphone. Les points ne sont pas comptés : gardez une copie des
questions sous la main.

Pour une coupure brève, rien à faire. L'écran indique « Connexion perdue » et reprend seul, et la partie est
enregistrée à chaque changement.

## Les résultats

Quand la partie arrive au podium, elle est archivée. Retrouvez-la dans `/ecran/`, rubrique « Parties terminées » :
classement, puis, question par question, qui a trouvé. Les questions réussies par moins de la moitié sont surlignées,
de quoi choisir ce que vous reprendrez. Une partie arrêtée avant la fin n'est pas archivée.

## Un QR code pour vos diapositives

L'écran dessine son QR code tout seul. Pour en mettre un dans une présentation, il faut le module `segno`, installé à
part (Linux et macOS ; sous Windows, les commandes de l'environnement diffèrent) :

```sh
python3 -m venv .venv-qr
.venv-qr/bin/pip install segno
.venv-qr/bin/python tools/make_qr.py mon-quiz --base https://quiz.exemple.fr --png qr.png
```

`--base` est l'adresse que les joueurs utiliseront. La commande écrit `qr.png` et une version vectorielle dans
`static/qr/`.

Suite : [installer sur un petit serveur](04-serveur.md).
