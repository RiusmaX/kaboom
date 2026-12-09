#!/usr/bin/env python3
"""QR code d'un quiz pour une diapositive (bleu #0A192F sur blanc cassé #F0F0F0).

Usage : python make_qr.py <slug> --base https://quiz.exemple.fr [--png fichier.png]
Écrit toujours static/qr/<slug>.svg (pour les diapositives ; l'écran dessine le sien) ; --png en plus
pour une diapositive. Dépendance : segno (pip install segno), dans un venv de travail.
"""
import argparse
from pathlib import Path

import segno

ap = argparse.ArgumentParser()
ap.add_argument("slug")
ap.add_argument("--png")
ap.add_argument("--base", required=True, help="adresse publique du quiz")
args = ap.parse_args()

url = f"{args.base.rstrip('/')}/{args.slug}"
# Niveau Q au minimum : le code doit tenir à une projection floue, vu du fond de la salle.
qr = segno.make(url, error="q", micro=False)
svg = Path(__file__).resolve().parent.parent / "static" / "qr" / f"{args.slug}.svg"
svg.parent.mkdir(exist_ok=True)
qr.save(str(svg), kind="svg", scale=10, border=2, dark="#0A192F", light="#F0F0F0", xmldecl=False)
if args.png:
    # Environ 1 200 px : net sur une diapositive plein écran.
    qr.save(args.png, kind="png", scale=max(8, 1200 // qr.symbol_size(border=4)[0]), border=4,
            dark="#0A192F", light="#F0F0F0")
print(url, "->", svg, args.png or "", qr.version, qr.error)
