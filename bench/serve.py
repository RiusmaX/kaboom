#!/usr/bin/env python3
"""Lanceur du banc : démarre l'application sur les dossiers jetables du banc.
Le plafond de joueurs se règle par le champ "max_joueurs" des quiz que le banc recopie.
Usage : serve.py PORT QUIZZES DATA"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
from kaboom import cli  # noqa: E402

port, quizzes, data = sys.argv[1:4]
sys.exit(cli.main(["--quizzes", quizzes, "--data", data, "serve", "--host", "127.0.0.1", "--port", port]))
