#!/usr/bin/env python3
"""Joueurs simulés : rejoignent, sondent /api/<slug>/etat chaque seconde, répondent selon une fenêtre de délais.
Un processus = au plus ~100 fils. Arrêt par SIGTERM : écrit les relevés (JSON) puis sort."""
import argparse, http.client, json, os, random, signal, threading, time

CORRECT = "BACDAB"  # bonnes réponses de test-charge.json
BASE = ["Léa", "Joséphine", "Zoé", "Noémie", "Clément", "Hélène", "Mohamed-Amine", "Chloé", "Océane", "Théo", "Éloïse", "Gaëtan",
        "Maëlys", "Rémi", "Anaïs", "Jean-Christophe Dupont-M", "Anne-Sophie de Montmoren", "Pierre-Alexandre Lefebvr",
        "xX_Dragon_Xx", "pizza_lover", "Le Boss du 44", "kévin", "Sarah", "Yanis", "Inès", "Lucas", "Manon", "Hugo", "Camélia",
        "N0ob_master", "Ibrahima", "Élodie", "Thibault", "Aurélien", "Bérénice", "Marie-Charlotte", "Nathan", "Lola", "Sofiane", "Ambre"]


def make_name(i):
    if i < len(BASE):
        return BASE[i][:24]
    return f"{BASE[i % 40].split()[0][:15]}{i}"[:24]


def req(port, method, path, body=None, headers=None, timeout=15):
    t = time.perf_counter(); status, data, err = 0, None, None
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        h = dict(headers or {}); payload = None
        if body is not None:
            h["Content-Type"] = "application/json"; payload = json.dumps(body)
        c.request(method, path, payload, h)
        r = c.getresponse(); raw = r.read(); status = r.status
        try: data = json.loads(raw)
        except ValueError: data = None
        c.close()
    except Exception as e:  # délai dépassé, connexion refusée ou coupée
        err = type(e).__name__
    return status, data, time.perf_counter() - t, err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True); ap.add_argument("--slug", default="test-charge")
    ap.add_argument("--start", type=int, default=0); ap.add_argument("--count", type=int, default=0)
    ap.add_argument("--windows", default="1:19,1:5,1:8,1:5,1:5,1:5")
    ap.add_argument("--skip", type=float, default=0.1); ap.add_argument("--join-spread", type=float, default=0)
    ap.add_argument("--screen", action="store_true"); ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    windows = [tuple(float(x) for x in w.split(":")) for w in a.windows.split(",")]
    stop, rows, t0 = threading.Event(), [], time.time()
    signal.signal(signal.SIGTERM, lambda *_: stop.set()); signal.signal(signal.SIGINT, lambda *_: stop.set())

    def rec(kind, phase, dt, st, err):
        rows.append((round(time.time() - t0, 2), kind, phase, round(dt, 4), st, err))

    def bot(i):
        rng = random.Random(a.seed * 100003 + i); name = make_name(i)
        time.sleep(rng.random() * a.join_spread)
        for essai in range(6):  # un téléphone réessaie : on compte chaque tentative, puis on abandonne
            st, d, dt, err = req(a.port, "POST", f"/api/{a.slug}/rejoindre", {"nom": name}); rec("rejoindre", None, dt, st, err)
            if st == 200 or stop.is_set(): break
            time.sleep(1.0)
        if st != 200: return
        tok, skill = d["jeton"], rng.uniform(0.3, 0.95)
        seen, answer_at, done, letter = None, 0, True, "A"
        nxt = time.time() + rng.random()
        while not stop.is_set():
            time.sleep(max(0, nxt - time.time())); nxt += 1.0
            st, d, dt, err = req(a.port, "GET", f"/api/{a.slug}/etat?j={tok}"); rec("etat", d.get("phase") if d else None, dt, st, err)
            if d and d.get("phase") == "question" and d.get("question"):
                n = d["question"]["numero"]
                if n != seen:
                    seen = n; lo, hi = windows[(n - 1) % len(windows)]
                    done = rng.random() < a.skip; answer_at = time.time() + rng.uniform(lo, hi)
                    good = CORRECT[(n - 1) % 6]; ch = "ABCD"[:len(d["question"]["choix"])]
                    letter = good if rng.random() < skill else rng.choice(ch)
                if not done and time.time() >= answer_at:
                    done = True
                    st, _, dt, err = req(a.port, "POST", f"/api/{a.slug}/repondre", {"jeton": tok, "lettre": letter}); rec("repondre", "question", dt, st, err)

    def screen():
        while not stop.is_set():
            st, d, dt, err = req(a.port, "GET", f"/ecran/{a.slug}/etat", headers={"Cookie": os.environ.get("BANC_COOKIE", "")}); rec("ecran", d.get("phase") if d else None, dt, st, err)
            time.sleep(0.7)

    ths = [threading.Thread(target=bot, args=(i,), daemon=True) for i in range(a.start, a.start + a.count)]
    if a.screen: ths.append(threading.Thread(target=screen, daemon=True))
    for t in ths: t.start()
    stop.wait()
    for t in ths: t.join(timeout=20)
    json.dump(rows, open(a.out, "w"))


if __name__ == "__main__":
    main()
