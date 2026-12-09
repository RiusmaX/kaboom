"""HTTP : délais, réponses et routes."""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import acces, motdepasse, pages, statiques, valeurs
from .stockage import LOCK, get_game, save


MAX_BODY = 4 * 1024
# Connexion inactive : plus long que les 2 min pendant lesquelles Caddy garde les siennes (défaut, non
# réglé), sinon un envoi parti à l'instant où le serveur ferme finit en 502. Sans risque : le
# service n'écoute qu'en local et Caddy est son seul client.
IDLE_TIMEOUT = 180
IO_TIMEOUT = 15  # une fois la requête commencée : borne une lecture ou une écriture bloquée (parfois sous LOCK)


class Handler(BaseHTTPRequestHandler):
    server_version = "quiz"
    sys_version = ""
    protocol_version = "HTTP/1.1"  # connexions réutilisées : chaque réponse porte Content-Length
    timeout = IDLE_TIMEOUT  # secondes d'attente d'une requête avant de fermer
    # Réponse mise en tampon puis envoyée d'un bloc à la fin de la requête, donc hors du verrou
    # tant qu'elle tient dans le tampon ; sans Nagle, une plus longue n'attend pas d'accusé.
    wbufsize = 64 * 1024
    disable_nagle_algorithm = True

    def log_message(self, fmt, *args):  # pas de journal applicatif : Caddy journalise déjà
        pass

    # ---- délais
    def handle_one_request(self):
        self.connection.settimeout(self.timeout)
        super().handle_one_request()

    def parse_request(self):  # appelée dès la ligne de requête reçue, avant les en-têtes
        self.connection.settimeout(IO_TIMEOUT)
        return super().parse_request()

    # ---- réponses
    def send(self, status, body, ctype="text/html; charset=utf-8"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def send_static(self, parts):
        found = statiques.read(parts)
        if found is None:
            return self.not_found()
        data, ctype = found
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "public, max-age=3600")
        self.send_header("X-Content-Type-Options", "nosniff")
        # les cartes de secours tiennent en une page, style et script compris
        inline = " style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline';" if ctype.startswith("text/html") else ""
        self.send_header("Content-Security-Policy",
                         f"default-src 'self';{inline} img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def host_view(self, game):
        view = game.view_host(acces.public_host(self.headers))
        if valeurs.ADRESSE:  # le QR code suit le schéma de l'adresse publique, pas celui de la page de l'écran
            view["url_qr"] = f"{valeurs.ADRESSE}/{game.slug}"
        return view

    def json(self, status, obj):
        self.send(status, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def redirect(self, location):
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()

    def not_found(self):
        self.send(404, pages.not_found_page())

    # Sur une connexion réutilisée, des octets de corps non lus seraient pris pour la requête
    # suivante (celle d'un autre joueur derrière Caddy) : au moindre doute, on ferme.
    def announced_lengths(self):
        return [v.strip() for v in self.headers.get_all("Content-Length") or []]

    def unclear_framing(self):
        return bool(self.headers.defects) or "Transfer-Encoding" in self.headers or len(self.announced_lengths()) > 1

    def body(self):
        value = (self.announced_lengths() or ["0"])[0] or "0"
        if self.unclear_framing() or not (value.isascii() and value.isdigit()):
            self.close_connection = True
            raise ValueError("Requête illisible.")
        if len(value) > 9 or int(value) > MAX_BODY:
            self.close_connection = True
            raise ValueError("Requête trop longue.")
        raw = self.rfile.read(int(value))
        if len(raw) < int(value):
            self.close_connection = True
        try:
            return json.loads(raw or b"{}")
        except ValueError:
            raise ValueError("Requête illisible.")

    def is_admin(self):
        return acces.is_admin(self.headers)

    def is_host(self, game):
        return acces.is_host(self.headers, game.slug)

    def send_cookie(self, cookie):
        body = json.dumps({"ok": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    # ---- routes
    def do_GET(self):
        if self.unclear_framing() or any(v != "0" for v in self.announced_lengths()):
            self.close_connection = True  # un GET n'a pas de corps : on ne le lit pas
        url = urlsplit(self.path)
        parts = [p for p in url.path.split("/") if p]
        if not parts:
            return self.send(200, pages.home_page())
        if parts[0] == "static" and len(parts) > 1:
            return self.send_static(parts[1:])
        if parts == ["cartes", "theme.css"]:
            # hors de /static : derrière Caddy, qui sert cartes.html lui-même, cette adresse arrive jusqu'ici
            return self.send_static(["themes", f"{valeurs.THEME}.css"]) if valeurs.THEME else self.send(200, "", "text/css; charset=utf-8")
        if parts == ["cartes"]:
            return self.send_static(["cartes.html"])
        if parts == ["ecran", "connexion"] and valeurs.PROTECTION == "motdepasse":
            return self.redirect("/ecran/") if self.is_admin() else self.send(200, pages.login_page())
        if parts[0] == "ecran":
            if not self.is_admin():
                if valeurs.PROTECTION == "motdepasse" and parts[2:] != ["etat"]:
                    return self.redirect("/ecran/connexion")
                return self.send(403, "Accès réservé.", "text/plain; charset=utf-8")
            if len(parts) == 1:
                return self.send(200, pages.host_index())
            if len(parts) == 3 and parts[1] == "resultats":
                body = pages.results_page(parts[2])
                return self.send(200, body) if body else self.not_found()
            with LOCK:
                game = get_game(parts[1])
                if game is None:
                    return self.not_found()
                if len(parts) == 2:
                    return self.send(200, pages.host_page(game.slug, game.quiz))
                if len(parts) == 3 and parts[2] == "etat":
                    return self.json(200, self.host_view(game))
            return self.not_found()
        if parts[0] == "animer" and len(parts) in (2, 3):
            with LOCK:
                game = get_game(parts[1])
                if game is None:
                    return self.not_found()
                if not self.is_host(game):
                    return self.send(200 if len(parts) == 2 else 403, pages.code_page(game.slug, game.quiz))
                if len(parts) == 2:
                    return self.send(200, pages.host_page(game.slug, game.quiz, base="/animer"))
                if parts[2] == "etat":
                    return self.json(200, self.host_view(game))
            return self.not_found()
        if parts[0] == "api" and len(parts) == 3 and parts[2] == "etat":
            token = parse_qs(url.query).get("j", [""])[0]
            with LOCK:
                game = get_game(parts[1])
                if game is None:
                    return self.json(404, {"erreur": "Quiz introuvable."})
                return self.json(200, game.view_team(token))
        if len(parts) == 1:
            with LOCK:
                game = get_game(parts[0])
            if game:
                return self.send(200, pages.player_page(game.slug, game.quiz))
        return self.not_found()

    def do_POST(self):
        parts = [p for p in urlsplit(self.path).path.split("/") if p]
        try:  # le corps est lu avant tout refus, pour garder la connexion saine
            data, unreadable = self.body(), None
        except ValueError as exc:
            data, unreadable = None, str(exc)
        if not acces.same_origin(self.headers):
            return self.json(403, {"erreur": "Requête refusée."})
        if unreadable:
            return self.json(400, {"erreur": unreadable})
        if not isinstance(data, dict):
            return self.json(400, {"erreur": "Requête illisible."})
        if valeurs.PROTECTION == "motdepasse":
            if parts == ["ecran", "connexion"]:
                return self.post_login(data)
            if parts == ["ecran", "deconnexion"]:
                motdepasse.fermer(self.headers)
                return self.send_cookie(motdepasse.temoin("", self.en_https()))
        if parts[:1] == ["animer"] and len(parts) == 3 and parts[2] == "code":
            return self.post_code(parts[1], data)
        if parts[:1] in (["ecran"], ["animer"]) and len(parts) == 3 and parts[2] == "action":
            return self.post_action(parts[0], parts[1], data)
        if parts[:1] == ["api"] and len(parts) == 3 and parts[2] in ("rejoindre", "repondre"):
            return self.post_player(parts[1], parts[2], data)
        return self.json(404, {"erreur": "Introuvable."})

    def en_https(self):
        return acces.arrive_en_https(self.headers, self.client_address[0])

    def post_code(self, slug, data):
        with LOCK:
            game = get_game(slug)
            if game is None:
                return self.json(404, {"erreur": "Quiz introuvable."})
            client = acces.client_key(self.headers, self.client_address[0])
            try:
                cookie = acces.open_with_code(client, game.slug, data.get("code", ""), self.en_https())
            except acces.TooManyTries:
                return self.json(429, {"erreur": "Trop d'essais : réessayez dans quelques minutes."})
            if cookie is None:
                return self.json(403, {"erreur": "Code incorrect."})
        self.send_cookie(cookie)

    def post_login(self, data):
        try:  # sans LOCK : open_with_password le prend lui-même, autour du comptage seulement
            token = acces.open_with_password(acces.client_key(self.headers, self.client_address[0]),
                                             data.get("motdepasse", ""))
        except acces.TooManyTries as exc:
            return self.json(429, {"erreur": exc.message})
        if token is None:
            return self.json(403, {"erreur": "Mot de passe incorrect."})
        self.send_cookie(motdepasse.temoin(token, self.en_https()))

    def post_action(self, base, slug, data):
        with LOCK:
            game = get_game(slug)
            if game is None:
                return self.json(404, {"erreur": "Quiz introuvable."})
            if not (self.is_admin() if base == "ecran" else self.is_host(game)):
                return self.json(403, {"erreur": "Accès réservé."})
            action = data.get("action")
            if action == "suivant":
                game.next()
            elif action == "recommencer":
                game.restart(keep_teams=True)
            elif action == "effacer":
                game.restart(keep_teams=False)
            elif action == "retirer":
                game.remove(str(data.get("jeton", "")))
            else:
                return self.json(400, {"erreur": "Action inconnue."})
            save(game)
            return self.json(200, self.host_view(game))

    def post_player(self, slug, verb, data):
        with LOCK:
            game = get_game(slug)
            if game is None:
                return self.json(404, {"erreur": "Quiz introuvable."})
            try:
                if verb == "rejoindre":
                    token, name = game.join(data.get("nom", ""))
                    save(game)
                    return self.json(200, {"jeton": token, "nom": name})
                game.answer(str(data.get("jeton", "")), str(data.get("lettre", "")))
                save(game)
                return self.json(200, game.view_team(str(data.get("jeton"))))
            except LookupError:
                return self.json(404, {"erreur": "Équipe inconnue : rejoignez à nouveau la partie."})
            except ValueError as exc:
                return self.json(409, {"erreur": str(exc)})


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 1024  # une salle entière s'inscrit en quelques secondes (défaut : 5)

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):  # un téléphone qui coupe n'est pas une panne
            super().handle_error(request, client_address)
