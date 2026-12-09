# 4. Installer sur un petit serveur

Avec un serveur, les joueurs se connectent depuis n'importe quel réseau, 4G comprise, et votre ordinateur ne sert
plus qu'à projeter. Il vous faut une machine Debian 12 ou Ubuntu 24.04 (ou plus récente, pour avoir Python 3.11), un
accès administrateur et un nom de domaine.

Dans la suite, remplacez `quiz.exemple.fr` par votre nom.

## Le nom de domaine

Chez le vendeur de votre domaine, créez un enregistrement de type A pour `quiz.exemple.fr` vers l'adresse IP du
serveur. Ajoutez un enregistrement AAAA seulement si le serveur a bien une adresse IPv6.

## Le code et l'utilisateur dédié

```sh
sudo apt update
sudo apt install git python3 caddy
sudo git clone https://github.com/RiusmaX/kaboom /opt/kaboom
sudo useradd --system --home-dir /opt/kaboom --shell /usr/sbin/nologin kaboom
sudo install -d -o kaboom -g kaboom -m 700 /opt/kaboom/data
sudo mkdir -p /opt/kaboom/quizzes
```

L'utilisateur `kaboom` ne peut pas se connecter et n'écrit que dans `data/`. Copiez vos quiz dans
`/opt/kaboom/quizzes`, lisibles par tous.

## Les réglages

```sh
sudo cp /opt/kaboom/exemples/quiz.toml /opt/kaboom/quiz.toml
sudo nano /opt/kaboom/quiz.toml
```

Retirez le `#` devant `adresse_publique` et mettez votre adresse :

```toml
adresse_publique = "https://quiz.exemple.fr"
```

Ce réglage est facultatif, mais je vous le recommande. Le QR code et le lien affichés sont alors toujours les bons, et
les envois venus d'une autre adresse sont refusés. Une faute de frappe dans le nom d'un réglage empêche le démarrage,
avec un message qui la désigne.

## Le service

```sh
sudo cp /opt/kaboom/deploy/quiz.service.exemple /etc/systemd/system/kaboom.service
sudo systemctl daemon-reload
sudo systemctl enable --now kaboom
sudo systemctl status kaboom
sudo cat /opt/kaboom/data/motdepasse-initial.txt
```

Lancé en service, Kaboom n'écrit pas le mot de passe dans le journal : il le dépose dans ce fichier, effacé à votre
première connexion. L'application n'écoute que sur la machine elle-même (`127.0.0.1`, port 3481).

## Caddy et le HTTPS

Le fichier `deploy/Caddyfile.exemple` tient en trois lignes. Mettez-les dans `/etc/caddy/Caddyfile`, à la place de la
page d'accueil fournie par défaut si le serveur ne sert rien d'autre :

```
quiz.exemple.fr {
	reverse_proxy 127.0.0.1:3481
}
```

```sh
sudo systemctl reload caddy
```

Caddy demande et renouvelle le certificat tout seul. Il faut que le nom de domaine pointe déjà vers le serveur et que
les ports 80 et 443 soient ouverts. Ouvrez ensuite `https://quiz.exemple.fr/ecran/`.

Ne mettez pas l'application en ligne sans HTTPS : le mot de passe circulerait en clair.

## Avec un autre serveur que Caddy

Kaboom limite les essais de mot de passe par adresse. Derrière un intermédiaire installé sur la même machine, il lit
cette adresse à la fin de l'en-tête `X-Forwarded-For`. L'intermédiaire doit donc l'ajouter lui-même. Caddy le fait
sans réglage. Avec nginx :

```nginx
location / {
    proxy_pass http://127.0.0.1:3481;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

Sans cet ajout, tous les visiteurs se confondent et un inconnu qui se trompe dix fois vous bloque dix minutes. Et si
l'intermédiaire recopie l'en-tête reçu sans y ajouter l'adresse qu'il voit, la limite se contourne.

## Si vous avez déjà un mot de passe devant

Le mode `proxy` confie la protection de `/ecran` à votre serveur. Réglez `protection = "proxy"` dans `quiz.toml` et
utilisez la seconde variante de `deploy/Caddyfile.exemple`, en remplaçant l'empreinte factice par la sortie de
`caddy hash-password`. La variante écrit `basicauth`, accepté par le Caddy 2.6 des distributions comme par les
versions récentes (qui le nomment aussi `basic_auth`). Le serveur doit demander le mot de passe, poser l'en-tête `X-Quiz-Admin` après vérification et
supprimer celui qui viendrait du navigateur.

Gardez alors l'application sur `127.0.0.1`. Dans ce mode, quiconque l'atteint directement est pris pour le formateur.
Si vous hésitez, restez sur le réglage par défaut.

Suite : [dépannage](05-depannage.md).
