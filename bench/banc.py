#!/usr/bin/env python3
"""Banc d'essai du quiz : captures, charge, chrono sur réseau médiocre, limite de joueurs.
Usage : python3 bench/banc.py <captures [N...] | charge | chrono | limite | all>
Tout au premier plan : le serveur est un sous-processus, arrêté dans tous les cas (try/finally)."""
import atexit, http.client, json, mimetypes, os, re, shutil, statistics, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from bots import req, make_name  # noqa: E402

WORK = Path(os.environ.get("BANC_WORK", Path(tempfile.gettempdir()) / "kaboom-banc"))
OUT = Path(os.environ.get("BANC_OUT", Path(tempfile.gettempdir()) / "kaboom-captures"))
SLUG = "test-charge"
CHILDREN = []
ERREURS = []  # erreurs de console et violations de la politique de sécurité (écran et téléphone) : le banc échoue
CSP_JS = "addEventListener('securitypolicyviolation', e => console.error('securitypolicyviolation ' + e.violatedDirective + ' ' + e.blockedURI));"


def killall():
    for p in CHILDREN:
        if p.poll() is None:
            p.terminate()
            try: p.wait(5)
            except Exception: p.kill()


atexit.register(killall)


class Server:
    def __init__(self, tag, max_joueurs=500):
        self.dir = WORK / tag
        shutil.rmtree(self.dir, ignore_errors=True)
        (self.dir / "quizzes").mkdir(parents=True); (self.dir / "data").mkdir()
        q = json.loads((HERE / "quizzes" / "test-charge.json").read_text()); q["max_joueurs"] = max_joueurs
        (self.dir / "quizzes" / "test-charge.json").write_text(json.dumps(q, ensure_ascii=False))
        q["duree"] = 45  # variante longue pour le relevé du chrono
        (self.dir / "quizzes" / "test-chrono.json").write_text(json.dumps(q, ensure_ascii=False))
        self.samples = []

    def start(self):
        for port in range(3490, 3500):
            if req(port, "GET", "/", timeout=2)[3] != "ConnectionRefusedError": continue  # port pris par un autre banc : ne pas mesurer son serveur
            self.port = port
            (self.dir / "data" / "formateur.json").unlink(missing_ok=True)
            with open(self.dir / "serveur.log", "w") as sortie:  # sortie sans terminal : le mot de passe va dans data/
                self.proc = subprocess.Popen([sys.executable, str(HERE / "serve.py"), str(port), str(self.dir / "quizzes"), str(self.dir / "data")],
                                             stdout=sortie, stderr=subprocess.PIPE)
            CHILDREN.append(self.proc)
            for _ in range(40):
                time.sleep(0.25)
                if self.proc.poll() is not None: break
                initial = self.dir / "data" / "motdepasse-initial.txt"
                mot = initial.read_text().strip() if initial.exists() else ""
                if mot and req(port, "GET", f"/api/{SLUG}/etat")[0] == 200:
                    self.connexion(mot); return self
            self.stop()
        raise RuntimeError("le serveur du banc ne démarre pas")

    def connexion(self, mot):
        self.mot = mot
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        c.request("POST", "/ecran/connexion", json.dumps({"motdepasse": mot}), {"Content-Type": "application/json"})
        r = c.getresponse(); r.read(); c.close()
        if r.status != 200: raise RuntimeError(f"connexion du formateur refusée ({r.status})")
        self.entetes = {"Cookie": r.getheader("Set-Cookie").split(";")[0]}

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try: self.proc.wait(5)
            except Exception: self.proc.kill()

    def admin(self, action, slug=SLUG):
        return req(self.port, "POST", f"/ecran/{slug}/action", {"action": action}, self.entetes)

    def etat(self, slug=SLUG):
        return req(self.port, "GET", f"/ecran/{slug}/etat", headers=self.entetes)[1] or {}

    def wait(self, pred, timeout=40, slug=SLUG):
        end = time.time() + timeout
        while time.time() < end:
            if pred(self.etat(slug)): return True
            time.sleep(0.3)
        return False

    def sample(self):  # (instant, ticks processeur, mémoire résidente en Ko)
        try:
            f = open(f"/proc/{self.proc.pid}/stat").read().rsplit(")", 1)[1].split()
            rss = int([l for l in open(f"/proc/{self.proc.pid}/status") if l.startswith("VmRSS")][0].split()[1])
            self.samples.append((time.time(), int(f[11]) + int(f[12]), rss))
        except Exception: pass

    def cpu_report(self):
        tck = os.sysconf("SC_CLK_TCK"); s = self.samples
        if len(s) < 2: return {}
        peaks = [(s[i][1] - s[i - 1][1]) / tck / (s[i][0] - s[i - 1][0]) * 100 for i in range(1, len(s)) if s[i][0] > s[i - 1][0]]
        return {"cpu_moyen_pct": round((s[-1][1] - s[0][1]) / tck / (s[-1][0] - s[0][0]) * 100, 1), "cpu_pic_pct": round(max(peaks), 1), "rss_max_Mo": round(max(x[2] for x in s) / 1024, 1)}


def spawn_bots(srv, total, tag, skip=0.1, windows="1:19,1:5,1:8,1:5,1:5,1:5", spread=0, screen=False, slug=SLUG, first=0):
    procs, k = [], 0
    while k < total or (screen and not procs):
        n = min(100, total - k)
        out = srv.dir / f"bots-{tag}-{k}.json"
        cmd = [sys.executable, str(HERE / "bots.py"), "--port", str(srv.port), "--slug", slug, "--start", str(first + k), "--count", str(n),
               "--skip", str(skip), "--windows", windows, "--join-spread", str(spread), "--out", str(out), "--seed", str(k + 1)]
        if screen and not procs: cmd.append("--screen")
        p = subprocess.Popen(cmd, env={**os.environ, "BANC_COOKIE": srv.entetes["Cookie"]}); CHILDREN.append(p); procs.append((p, out)); k += n
        if n == 0: break
    return procs


def end_bots(procs):
    rows = []
    for p, _ in procs: p.terminate()
    for p, out in procs:
        try: p.wait(40)
        except Exception: p.kill()
        try: rows += json.loads(out.read_text())
        except Exception: pass
    return rows


def pct(v, q):
    v = sorted(v); return v[min(len(v) - 1, int(q * (len(v) - 1) + 0.5))]


def stats(rows, kind, phase=None):
    sel = [r for r in rows if r[1] == kind and (phase is None or r[2] == phase)]
    ok = [r[3] * 1000 for r in sel if r[4] == 200]
    bad = len(sel) - len(ok)
    types = {}
    for r in sel:
        if r[4] != 200: types[r[5] or str(r[4])] = types.get(r[5] or str(r[4]), 0) + 1
    if not ok: return {"n": len(sel), "erreurs": bad, "types": types}
    return {"types": types, "n": len(sel), "med_ms": round(statistics.median(ok)), "p95_ms": round(pct(ok, .95)), "max_ms": round(max(ok)), "erreurs": bad}


# ---------------------------------------------------------------- navigateur
METRICS_JS = """() => {
 const de=document.documentElement, H=innerHeight, W=innerWidth; let out=0, clipped=0, ell=0, n=0; const ex=[], cx=[];
 for (const e of document.querySelectorAll('#app *')) {
   const cs=getComputedStyle(e); if(cs.display==='none'||cs.visibility==='hidden') continue;
   const own=[...e.childNodes].some(c=>c.nodeType===3&&c.textContent.trim()); if(!own && e.tagName!=='IMG') continue;
   const r=e.getBoundingClientRect(); if(!r.width&&!r.height) continue; n++;
   if(r.bottom>H+1||r.right>W+1||r.left<-1||r.top<-1){out++; if(ex.length<3) ex.push(e.textContent.trim().slice(0,28));}
   if((e.scrollWidth>e.clientWidth+1 && cs.overflowX!=='visible')||(e.scrollHeight>e.clientHeight+1 && cs.overflowY!=='visible' && cs.overflowY!=='auto')) { clipped++; if(cx.length<3) cx.push((e.className||e.tagName)+' '+e.scrollHeight+'/'+e.clientHeight); }
   if(cs.textOverflow==='ellipsis' && e.scrollWidth>e.clientWidth+1) ell++;
 }
 const sh=Math.max(de.scrollHeight,document.body.scrollHeight);
 return {scrollH:sh, H, scrollW:de.scrollWidth, W, deborde:(sh>H+1)||de.scrollWidth>W+1, bodyOverflowY:getComputedStyle(document.body).overflowY, elements:n, hors_ecran:out, coupes:clipped, ellipses:ell, ex, cx};
}"""
REDRAW_JS = """(() => { const d=Object.getOwnPropertyDescriptor(Element.prototype,'innerHTML');
 Object.defineProperty(Element.prototype,'innerHTML',{...d,set(v){ if(this.id==='app') window.__redraws=(window.__redraws||0)+1; d.set.call(this,v); }}); })();"""


# Attend qu'une vue soit construite (sélecteur dans #app), puis la fin de ses animations finies :
# fin déclarée (plus grand endTime) et fin mesurée depuis la construction de la vue (#app[data-t0], posé par ecran.js).
FINS_JS = "window.__fins = []; addEventListener('animationend', () => window.__fins.push(performance.now()), true);"
ANIM_JS = """async (sel) => {
 const t = performance.now();
 while (!document.querySelector('#app ' + sel)) { if (performance.now() - t > 8000) return null; await new Promise(r => setTimeout(r, 20)); }
 const t0 = parseFloat(document.getElementById('app').dataset.t0 || 'NaN');
 const an = document.getAnimations().filter(a => Number.isFinite(a.effect.getComputedTiming().endTime));
 const declaree = Math.max(0, ...an.map(a => a.effect.getComputedTiming().endTime));
 await Promise.all(an.map(a => a.finished.catch(() => null)));
 await new Promise(r => setTimeout(r, 200));  // animationend est distribué après la résolution de finished
 const fins = (window.__fins || []).filter(x => x >= t0);  // fin réelle : dernier animationend de la vue, pas l'heure de la lecture
 return {animations: an.length, fin_declaree_ms: Math.round(declaree), fin_mesuree_ms: fins.length ? Math.round(Math.max(...fins) - t0) : null};
}"""


def static_route(route):
    p = urlparse(route.request.url).path[len("/static/"):]
    f = ROOT / "static" / p
    if f.is_file(): route.fulfill(path=str(f), content_type=mimetypes.guess_type(str(f))[0] or "application/octet-stream")
    else: route.fulfill(status=404, body="")


def surveiller(ctx, vue, tolere):
    def noter(texte):
        if not any(t in texte for t in tolere): ERREURS.append(f"{vue} : {texte}")
    ctx.add_init_script(CSP_JS)
    ctx.on("console", lambda m: noter(m.text) if m.type == "error" else None)
    ctx.on("weberror", lambda e: noter(str(e.error)))


def new_ctx(browser, w, h, phone=False, redraw=False, tolere=()):
    ctx = browser.new_context(viewport={"width": w, "height": h}, is_mobile=phone, has_touch=phone, locale="fr-FR")
    surveiller(ctx, f"{'tel' if phone else 'ecran'}-{w}", tolere)
    ctx.route("**/static/**", static_route)
    if redraw: ctx.add_init_script(REDRAW_JS); ctx.add_init_script(FINS_JS)
    return ctx


def formateur(browser, srv, w, h, slug, capture=None, **options):
    """Un écran formateur : connexion par la page, puis l'écran du quiz."""
    pg = new_ctx(browser, w, h, **options).new_page()
    base = f"http://127.0.0.1:{srv.port}/ecran/"
    pg.goto(base + slug); pg.wait_for_url(base + "connexion")
    if capture: capture.parent.mkdir(parents=True, exist_ok=True); pg.screenshot(path=str(capture))
    pg.fill("#motdepasse", srv.mot); pg.click("button[type=submit]"); pg.wait_for_url(base)
    pg.goto(base + slug)
    return pg


def deconnexion(pg, srv, folder):
    base = f"http://127.0.0.1:{srv.port}/ecran/"
    pg.goto(base); pg.screenshot(path=str(folder / "liste.png"))
    pg.goto(base + SLUG); pg.hover("#controls"); pg.wait_for_timeout(400); pg.screenshot(path=str(folder / "commandes.png"))
    pg.click("#deconnexion button"); pg.wait_for_url(base + "connexion")


def shot(page, folder, name, log, N, vue):
    folder.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(folder / f"{name}.png"))
    m = page.evaluate(METRICS_JS); m.update({"N": N, "vue": vue, "etape": name}); log.append(m)


def phone_join(page, srv):
    page.goto(f"http://127.0.0.1:{srv.port}/{SLUG}"); page.wait_for_selector("#nom")


def playwright_ctx():
    from playwright.sync_api import sync_playwright
    return sync_playwright()


def at(t0, s):
    time.sleep(max(0, t0 + s - time.time()))


# ---------------------------------------------------------------- captures
def captures(N, phone):
    srv = Server(f"cap-{N}").start(); log, extra = [], {}
    try:
        with playwright_ctx() as pw:
            br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
            screens = {}
            for w, h in ((1920, 1080), (1280, 720)):
                screens[w] = formateur(br, srv, w, h, SLUG, capture=OUT / str(N) / f"ecran-{w}" / "00-connexion.png", redraw=True)
            ph = None
            if phone:
                ph = new_ctx(br, 390, 844, phone=True).new_page(); phone_join(ph, srv)
                shot(ph, OUT / str(N) / "tel", "01-formulaire", log, N, "tel")
                ph.fill("#nom", "Camille"); ph.click("button[type=submit]"); ph.wait_for_selector(".regles-tel")
            nb = N - (1 if phone else 0); spread = min(30, N * 0.3)
            r0 = screens[1920].evaluate("window.__redraws||0"); ta = time.time()
            procs = spawn_bots(srv, nb, "cap", spread=spread)
            srv.wait(lambda e: len(e.get("equipes", [])) >= N, timeout=spread + 30)
            extra["accueil_redessins"] = {"n": screens[1920].evaluate("window.__redraws||0") - r0, "secondes": round(time.time() - ta, 1)}
            time.sleep(1.2)

            def each(name):
                for w, pg in screens.items(): shot(pg, OUT / str(N) / f"ecran-{w}", name, log, N, f"ecran-{w}")

            def tel(name):
                if ph: shot(ph, OUT / str(N) / "tel", name, log, N, "tel")

            def start_q(): srv.admin("suivant"); return time.time()

            def anim(tag, sel=".revel"):  # attend la vue et la fin de ses animations sur chaque écran
                for w, pg in screens.items():
                    m = pg.evaluate(ANIM_JS, sel); extra.setdefault("animations", []).append({"vue": w, "etape": tag, **(m or {"absent": sel})})

            each("01-accueil"); tel("02-attente")
            # question 1 : chrono à mi-course, ~la moitié a répondu ; le téléphone répond juste à 5 s
            r0 = screens[1920].evaluate("window.__redraws||0"); t0 = start_q()
            if ph: at(t0, 2.5); tel("03-question"); ph.click('button[data-l="B"]'); at(t0, 6); tel("04-reponse-donnee")
            at(t0, 10); each("02-question-mi-course"); e = srv.etat(); extra["q1_repondu_a_10s"] = f"{len(e.get('ont_repondu', []))}/{len(e.get('equipes', []))}"
            at(t0, 20.9); extra["q1_redessins"] = {"n": screens[1920].evaluate("window.__redraws||0") - r0, "secondes": 20.9}
            each("03-reponses-closes"); srv.admin("suivant"); anim("revelation-q1"); each("04-revelation-q1"); tel("05-revelation-juste")
            # questions 2 et 3 : la 3 révèle les séries en cours ; le téléphone se trompe
            srv.admin("suivant"); time.sleep(6.5); srv.admin("suivant"); time.sleep(0.5)
            t0 = start_q()
            if ph: at(t0, 2.5); ph.click('button[data-l="A"]')
            at(t0, 10); srv.admin("suivant"); anim("revelation-q3"); each("05-revelation-q3"); tel("06-revelation-faux")
            for _ in range(3): srv.admin("suivant"); time.sleep(6.5); srv.admin("suivant"); time.sleep(0.5)
            srv.admin("suivant"); time.sleep(0.9); each("06a-podium-arrivee"); tel("07-fin")
            time.sleep(4.6); each("06b-podium-5s")
            # touche suivante au podium : classement complet (bascule locale de l'écran), pages de 51 places
            for pg in screens.values(): pg.keyboard.press("ArrowRight")
            anim("classement", ".complet"); each("07-classement")
            if N > 51: time.sleep(8.3); each("07b-classement-page-2")
            end_bots(procs); deconnexion(screens[1280], srv, OUT / str(N) / "ecran-1280"); br.close()
    finally:
        srv.stop()
    (OUT / "data").mkdir(parents=True, exist_ok=True)
    (OUT / "data" / f"captures-{N}.json").write_text(json.dumps({"mesures": log, "extra": extra}, ensure_ascii=False, indent=1))
    planche(N, log, extra)


def planche(N, log, extra):
    h = [f"<!doctype html><meta charset=utf-8><title>Planche {N} joueurs</title><style>body{{font:13px sans-serif;background:#222;color:#eee}}figure{{display:inline-block;margin:6px;vertical-align:top}}img{{width:380px;border:1px solid #666}}img.t{{width:190px}}.d{{color:#ff8}}</style><h1>{N} joueurs</h1><p>{json.dumps(extra, ensure_ascii=False)}</p>"]
    for m in log:
        f = f"{m['vue']}/{m['etape']}.png"; t = "t" if m["vue"] == "tel" else ""
        h.append(f"<figure><img class='{t}' src='{f}'><figcaption>{m['vue']} {m['etape']}<br><span class=d>{'déborde' if m['deborde'] else 'ne déborde pas'} ({m['scrollH']}/{m['H']}) · hors écran {m['hors_ecran']} · coupés {m['coupes']}</span></figcaption></figure>")
    (OUT / str(N) / "planche.html").write_text("\n".join(h))


# ---------------------------------------------------------------- charge
def charge(N, tirage):
    srv = Server(f"charge-{N}-{tirage}").start()
    try:
        srv.sample(); procs = spawn_bots(srv, N, "ch", skip=0, windows="8:11") + spawn_bots(srv, 0, "scr", screen=True)
        srv.wait(lambda e: len(e.get("equipes", [])) >= N, timeout=60)
        for _ in range(3): srv.sample(); time.sleep(1)
        srv.admin("suivant"); t = time.time()
        while time.time() < t + 15: srv.sample(); time.sleep(1)
        srv.admin("suivant"); t = time.time()
        while time.time() < t + 10: srv.sample(); time.sleep(1)
        rows = end_bots(procs); res = srv.cpu_report()
    finally:
        srv.stop()
    res.update({"N": N, "tirage": tirage,
                "etat_question": stats(rows, "etat", "question"), "etat_fermee": stats(rows, "etat", "fermee"), "etat_revelation": stats(rows, "etat", "reponse"),
                "repondre": stats(rows, "repondre"), "rejoindre": stats(rows, "rejoindre"), "joueurs_effectifs": len([r for r in rows if r[1] == "rejoindre" and r[4] == 200]),
                "ecran_question": stats(rows, "ecran", "question"), "ecran_revelation": stats(rows, "ecran", "reponse")})
    return res


# ---------------------------------------------------------------- chrono + réseau
def chrono(load):
    srv = Server(f"chrono-{load}").start(); rows = []; procs = []
    try:
        if load: procs = spawn_bots(srv, load, "chr", skip=1.0, slug="test-chrono")
        with playwright_ctx() as pw:
            br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
            sp = formateur(br, srv, 1280, 720, "test-chrono", tolere=("ERR_INTERNET_DISCONNECTED",))
            ph = new_ctx(br, 390, 844, phone=True, tolere=("ERR_INTERNET_DISCONNECTED",)).new_page(); ph.goto(f"http://127.0.0.1:{srv.port}/test-chrono"); ph.wait_for_selector("#nom")
            ph.fill("#nom", "Camille"); ph.click("button[type=submit]"); ph.wait_for_selector(".regles-tel")
            srv.wait(lambda e: len(e.get("equipes", [])) >= load + 1, 60, "test-chrono"); time.sleep(2)
            cdp = {k: p.context.new_cdp_session(p) for k, p in (("ecran", sp), ("tel", ph))}
            for c in cdp.values(): c.send("Network.enable")
            srv.admin("suivant", "test-chrono"); t0 = time.time()
            net = {8: ("latence 1 s", dict(offline=False, latency=1000, downloadThroughput=-1, uploadThroughput=-1)),
                   20: ("coupure 5 s", dict(offline=True, latency=0, downloadThroughput=0, uploadThroughput=0)),
                   25: ("retour normal", dict(offline=False, latency=0, downloadThroughput=-1, uploadThroughput=-1))}
            for s in range(0, 46):
                at(t0, s)
                if s in net:
                    for c in cdp.values(): c.send("Network.emulateNetworkConditions", net[s][1])
                exp = max(0.0, 45 - (time.time() - t0))
                scr = sp.evaluate("(document.getElementById('num')||{}).textContent||''"); ba = ph.evaluate("(document.getElementById('bar')||{style:{}}).style.width||''")
                scr = int("".join(ch for ch in scr.split(" ")[0] if ch.isdigit()) or -1)
                bar = round(float(ba.rstrip("%")) * 45 / 100, 1) if ba else -1
                ind = sp.evaluate("(() => { const r = document.getElementById('reseau'); return !!r && !r.hidden; })()")
                if s in (23, 27): (OUT / "chrono").mkdir(parents=True, exist_ok=True); sp.screenshot(path=str(OUT / "chrono" / f"ecran-{load}-{s}s.png"))
                rows.append({"s": s, "attendu": round(exp, 1), "ecran": scr, "tel": bar, "reseau": net[s][0] if s in net else "", "indicateur": ind})
            br.close()
    finally:
        rep = end_bots(procs) if procs else []; srv.stop()
    res = {"charge": load}
    for k in ("ecran", "tel"):
        diff = [abs(r[k] - r["attendu"]) for r in rows if r[k] >= 0]
        run = best = 0
        for i in range(1, len(rows)):
            run = run + 1 if rows[i][k] == rows[i - 1][k] and rows[i]["attendu"] > 1 else 0; best = max(best, run)
        back = next((r["s"] for r in rows if r["s"] >= 25 and 0 <= r[k] and abs(r[k] - r["attendu"]) <= 1.5), None)
        res[k] = {"ecart_max_s": round(max(diff), 1) if diff else None, "plus_longue_immobilite_s": best, "rattrape_a_s": back, "etat_ms": stats(rep, "etat") if rep else None}
    res["releves"] = rows
    return res


# ---------------------------------------------------------------- limite
def limite():
    srv = Server("limite", max_joueurs=40).start(); out = {}
    try:
        for i in range(40): req(srv.port, "POST", f"/api/{SLUG}/rejoindre", {"nom": make_name(i)})
        out["41e_http"] = req(srv.port, "POST", f"/api/{SLUG}/rejoindre", {"nom": "Camille"})[:2]
        out["equipes"] = len(srv.etat().get("equipes", []))
        log = []
        with playwright_ctx() as pw:
            br = pw.chromium.launch(headless=True, args=["--no-sandbox"])
            sp = formateur(br, srv, 1920, 1080, SLUG); time.sleep(1.5)
            shot(sp, OUT / "limite" / "ecran-1920", "accueil-40", log, 40, "ecran-1920")
            ph = new_ctx(br, 390, 844, phone=True, tolere=("status of 4",)).new_page(); phone_join(ph, srv); ph.fill("#nom", "Camille"); ph.click("button[type=submit]"); time.sleep(1.2)
            shot(ph, OUT / "limite" / "tel", "41e-joueur", log, 41, "tel"); out["41e_message_affiche"] = ph.inner_text("#app")[:200]
            br.close()
        out["mesures"] = log
    finally:
        srv.stop()
    return out


def save(name, obj):
    (OUT / "data").mkdir(parents=True, exist_ok=True)
    (OUT / "data" / f"{name}.json").write_text(json.dumps(obj, ensure_ascii=False, indent=1)); print(name, "écrit", flush=True)


def main():
    stage = sys.argv[1] if len(sys.argv) > 1 else "all"; ns = [int(x) for x in sys.argv[2:]]
    if stage in ("limite", "all"): save("limite", limite())
    if stage in ("captures", "all"):
        for N in ns or (5, 30, 60, 100): captures(N, phone=N in (5, 100)); print("captures", N, flush=True)
    if stage in ("charge", "all"):
        save("charge", [charge(N, t) for N in (100, 200, 300) for t in (1, 2)])
    if stage in ("chrono", "all"):
        save("chrono", [chrono(0), chrono(300)])
    if ERREURS:
        print(f"ÉCHEC : {len(ERREURS)} erreur(s) de console ou de politique de sécurité", *sorted(set(ERREURS))[:20], sep="\n", flush=True)
        sys.exit(1)
    print("console : aucune erreur, aucune violation de politique", flush=True)


if __name__ == "__main__":
    try: main()
    finally: killall()
