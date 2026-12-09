"""Qui a le droit : mot de passe ou en-tête de Caddy, code court de l'écran, cookie, origine des envois."""
import hashlib
import hmac
import ipaddress
import sys
import threading
import time
from urllib.parse import urlsplit

from . import motdepasse, valeurs
from .fichiers import load_quiz
from .reglages import HOTE_RE
from .stockage import LOCK


ADMIN_HEADER = "X-Quiz-Admin"  # posé par Caddy après basic_auth, retiré des requêtes entrantes
# Accès à l'écran par code court (/animer/<slug>), sans le basic_auth de Caddy (24/11/2026).
# Le code vit dans data/code-ecran.txt ; le cookie porte un HMAC du code, il tombe si on change le code.
HOST_COOKIE = "quiz_hote"
CODE_FAILS = {}  # adresse du client -> horodatages de ses codes faux (limite par client, pas globale)


def host_code():
    try:
        return (valeurs.DATA_DIR / "code-ecran.txt").read_text(encoding="utf-8").strip().upper()
    except OSError:
        return ""


def host_codes(quiz):
    """Codes qui ouvrent l'écran d'un quiz : le sien (champ "code" du JSON), puis le code maître."""
    return [c for c in (str(quiz.get("code", "")).strip().upper(), host_code()) if c]


def host_token(slug, code):
    return hmac.new(code.encode(), f"quiz-hote:{slug}".encode(), hashlib.sha256).hexdigest()


def is_admin(headers):
    """Formateur : selon la protection, l'en-tête du mandataire ou la session ; jamais les deux."""
    if valeurs.PROTECTION == "proxy":
        return bool(headers.get(ADMIN_HEADER))
    return motdepasse.connecte(headers)


def is_host(headers, slug):
    """Formateur reconnu, ou le cookie posé après le code court de ce quiz."""
    if is_admin(headers):
        return True
    tokens = [host_token(slug, c) for c in host_codes(load_quiz(slug) or {})]  # le code à jour sur le disque
    for part in (headers.get("Cookie") or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == f"{HOST_COOKIE}_{slug}" and any(hmac.compare_digest(value, t) for t in tokens):
            return True
    return False


def public_host(headers):
    """L'hôte à afficher à l'écran : celui de l'adresse publique, sinon celui de la requête.

    L'en-tête Host vient du client : tout ce qui n'a pas la forme d'un hôte est ignoré.
    """
    if valeurs.ADRESSE:
        return urlsplit(valeurs.ADRESSE).netloc
    host = headers.get("Host") or ""
    return host if HOTE_RE.match(host) else ""


def same_origin(headers):
    """Refuse les POST venus d'un autre site (CSRF). Le navigateur renvoie de lui-même
    l'identifiant de l'écran (basic_auth) : sans ce contrôle, une page piégée ouverte sur
    le poste de projection pourrait effacer la partie. Un fetch JSON d'un autre site
    déclenche une requête préalable CORS que le service ne valide jamais."""
    if headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
        return False
    site = headers.get("Sec-Fetch-Site")
    if site and site not in ("same-origin", "none"):
        return False
    origin = headers.get("Origin")
    if not origin:
        return True
    if valeurs.ADRESSE:
        return origin == valeurs.ADRESSE
    # Sans adresse posée, on ignore le schéma vu par le navigateur (HTTPS peut finir sur le serveur mandataire).
    scheme, _, netloc = origin.partition("://")
    host = public_host(headers).lower().removesuffix(":443" if scheme == "https" else ":80")
    return scheme in ("http", "https") and bool(host) and netloc.lower() == host


def mandataire_local(address):
    """La connexion vient de la machine elle-même : c'est un mandataire installé à côté de l'application."""
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False


def arrive_en_https(headers, address):
    """L'application ne parle que HTTP : le HTTPS finit sur le mandataire, qui ne le dit pas toujours.

    Décide de l'attribut Secure des témoins. X-Forwarded-Proto n'est cru que d'un mandataire local.
    """
    proto = headers.get("X-Forwarded-Proto") if mandataire_local(address) else None
    return (valeurs.ADRESSE.startswith("https://") or (proto or "").lower() == "https"
            or (headers.get("Origin") or "").startswith("https://"))


def client_key(headers, address):
    """Qui essaie un code ou un mot de passe.

    X-Forwarded-For est cru, quelle que soit la protection, si la connexion vient de la boucle locale : un mandataire
    de la même machine, dont on prend la dernière adresse (celle qu'il a ajoutée). Venue d'ailleurs, la connexion
    est celle du client, qui écrirait l'en-tête lui-même pour contourner la limite d'essais.
    """
    client = address
    if mandataire_local(address):
        # certains mandataires ajoutent une seconde ligne au lieu de compléter la première : on les lit toutes
        lines = headers.get_all("X-Forwarded-For") if hasattr(headers, "get_all") else [headers.get("X-Forwarded-For")]
        client = ",".join(filter(None, lines or [])) or address
    client = client.split(",")[-1].strip()
    try:  # IPv6 : un client dispose de tout son /64
        ip = ipaddress.ip_address(client)
        client = str(ipaddress.ip_network(f"{ip}/64", strict=False)) if ip.version == 6 else str(ip)
    except ValueError:
        pass
    return client


class TooManyTries(Exception):
    message = "Trop d'essais : réessayez dans quelques minutes."


class TooManyLogins(TooManyTries):
    message = "Trop d'essais : attendez une minute avant de réessayer."


def limit_tries(fails, client):
    """TooManyTries après 10 essais faux en 10 minutes pour ce client. À appeler sous le verrou des parties."""
    now = time.time()
    if len(fails) > 2000:  # mémoire bornée : on oublie les plus anciens
        for ip in sorted(fails, key=lambda k: fails[k][-1] if fails[k] else 0)[:1000]:
            del fails[ip]
    if client in fails:
        fails[client] = [t for t in fails[client] if now - t < 600]
        if not fails[client]:
            del fails[client]
    if len(fails.get(client, [])) >= 10:
        raise TooManyTries


def open_with_code(client, slug, given, https):
    """Le cookie d'écran si le code est bon, None sinon ; TooManyTries après 10 codes faux en 10 minutes.

    À appeler sous le verrou des parties.
    """
    limit_tries(CODE_FAILS, client)
    given = "".join(str(given).split()).upper()
    match = [c for c in host_codes(load_quiz(slug) or {}) if hmac.compare_digest(given, c)]
    if not match:
        CODE_FAILS.setdefault(client, []).append(time.time())
        return None
    secure = "; Secure" if https else ""
    return (f"{HOST_COOKIE}_{slug}={host_token(slug, match[0])}; Path=/animer/{slug}; Max-Age=604800; "
            f"HttpOnly{secure}; SameSite=Strict")


LOGIN_FAILS = {}  # comme CODE_FAILS, compté à part
LOGIN_LOCK = threading.Lock()  # un calcul d'empreinte à la fois, sans retenir le verrou des parties
GLOBAL_MAX = 30  # essais faux par minute, toutes adresses confondues
GLOBAL_FAILS = []  # horodatages des essais faux ou en cours
global_block = 0.0  # heure de réouverture de la connexion


def count_try(client):
    """Compte l'essai avant de le vérifier : des envois simultanés ne passent pas entre les mailles.

    À appeler sous le verrou des parties.
    """
    global global_block
    now = time.time()
    if now < global_block:
        raise TooManyLogins
    limit_tries(LOGIN_FAILS, client)
    GLOBAL_FAILS[:] = [t for t in GLOBAL_FAILS if now - t < 60]
    if len(GLOBAL_FAILS) >= GLOBAL_MAX:
        global_block = now + 60
        raise TooManyLogins
    LOGIN_FAILS.setdefault(client, []).append(now)
    GLOBAL_FAILS.append(now)
    return now


def open_with_password(client, given):
    """Le témoin de session si le mot de passe est bon, None sinon ; TooManyTries au-delà des limites.

    À appeler SANS le verrou des parties : l'empreinte coûte des dizaines de ms et se calcule hors de lui.
    """
    with LOCK:
        stamp = count_try(client)
    with LOGIN_LOCK:
        good = motdepasse.verifier(str(given).strip())
    if not good:
        return None
    with LOCK:
        LOGIN_FAILS.pop(client, None)
        if stamp in GLOBAL_FAILS:
            GLOBAL_FAILS.remove(stamp)  # un essai juste ne compte pas
        try:
            motdepasse.fichier_initial().unlink(missing_ok=True)
        except OSError as exc:
            print(f"{motdepasse.fichier_initial()} à effacer à la main : {exc}", file=sys.stderr)
        return motdepasse.ouvrir()
