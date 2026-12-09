# 5. Dépannage

## Les téléphones n'affichent rien

Vérifiez d'abord trois choses : Kaboom est lancé avec `--host 0.0.0.0`, le téléphone est sur le même wifi que
l'ordinateur (pas en 4G), et l'écran a été ouvert par l'adresse de l'ordinateur, pas par `localhost`.

Si tout cela est bon, le wifi isole sans doute les appareils entre eux. C'est fréquent dans les écoles et les réseaux
invités, et aucun réglage de Kaboom n'y peut rien. Deux sorties : activer le partage de connexion de votre téléphone et
y connecter l'ordinateur et les joueurs (le nombre d'appareils acceptés est limité, souvent à une dizaine, ce qui
suffit pour jouer en équipes), ou installer Kaboom sur un [petit serveur](04-serveur.md). Pour une classe entière en
solo, le serveur est la bonne réponse.

Après un changement de réseau, l'adresse de l'ordinateur change : rouvrez l'écran avec la nouvelle.

## Le pare-feu

Au premier lancement, Windows ou macOS peut demander s'il faut autoriser Python à recevoir des connexions : acceptez.
Sous Linux avec `ufw` :

```sh
sudo ufw allow 3481/tcp
```

Refermez le port après le cours avec `sudo ufw delete allow 3481/tcp`. Sur un serveur derrière Caddy, ouvrez 80 et 443,
pas 3481.

## Mot de passe perdu

Depuis le dossier de Kaboom :

```sh
python3 app/quiz.py motdepasse
```

Tapez un nouveau mot de passe (10 signes au moins), ou appuyez sur Entrée pour en tirer un. Les sessions ouvertes sont
fermées. Pas besoin de redémarrer. Si vous lancez Kaboom avec `--data` ou `--config`, reprenez la même option, avant
`motdepasse`. Sur le serveur du chapitre 4 :

```sh
sudo -u kaboom python3 /opt/kaboom/app/quiz.py --data /opt/kaboom/data motdepasse
```

« Trop d'essais » : attendez. Le blocage dure quelques minutes.

## « Address already in use » au lancement

Kaboom tourne probablement déjà dans un autre terminal. Fermez-le, ou choisissez un autre port avec `--port`.

## « Quiz introuvable »

Le nom du fichier contient une majuscule ou un espace, le quiz porte `"open": false`, il est mal formé, ou Kaboom lit
un autre dossier. `python3 app/quiz.py check` (avec la même option `--quizzes` qu'au lancement) dit lequel.

## Sauvegarder les résultats

Tout ce qui est produit en cours vit dans `data/` : les parties terminées dans `data/resultats/`, les parties en cours
dans `data/parties/`. Pour une copie, avec vos quiz :

```sh
tar -czf sauvegarde-kaboom.tar.gz data quizzes
```

Sur le serveur :

```sh
sudo tar -czf sauvegarde-kaboom.tar.gz -C /opt/kaboom data quizzes
```

Ajoutez `quiz.toml` et vos thèmes si vous en avez. L'archive contient les noms des joueurs et l'empreinte du mot de
passe : rangez-la en lieu sûr.

## Mettre à jour

Faites une sauvegarde, puis, sur votre ordinateur :

```sh
git pull
```

et relancez Kaboom. Sur le serveur :

```sh
sudo git -C /opt/kaboom pull
sudo systemctl restart kaboom
```

Les parties en cours sont conservées, mais il faudra vous reconnecter. Évitez tout de même de le faire en plein cours.
Si vous avez installé depuis une archive, décompressez la nouvelle dans un autre dossier et recopiez-y `data/`,
`quizzes/`, `quiz.toml` et vos thèmes.

## Changer les couleurs

Un thème est un fichier CSS de `static/themes/` qui remplace quelques variables de `static/theme.css`, où chacune est
expliquée. Copiez l'exemple fourni :

```sh
cp static/themes/exemple.css static/themes/mon-theme.css
```

Modifiez les couleurs, puis activez-le dans `quiz.toml`. Si ce fichier n'existe pas encore à côté de `app/`, copiez
d'abord `exemples/quiz.toml` en `quiz.toml` :

```toml
[marque]
theme = "mon-theme"
```

Redémarrez Kaboom pour que `quiz.toml` soit relu. Un quiz peut aussi avoir son thème avec `"theme": "mon-theme"`. Ne
modifiez pas `static/theme.css` : la mise à jour suivante entrerait en conflit avec vos changements. La même section
`[marque]` règle le nom, le logo, les icônes et la mention sous la saisie du code, décrits dans `exemples/quiz.toml`.

Si l'ancienne apparence persiste, rechargez la page sans le cache (Ctrl+F5) : les fichiers de style peuvent être
gardés une heure par le navigateur.
