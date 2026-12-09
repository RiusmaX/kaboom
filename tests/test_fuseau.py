"""Sans base des fuseaux horaires (Windows sans tzdata), l'application se charge et prend l'heure du système."""
import subprocess
import sys
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
CODE = """
import sys, zoneinfo
sys.path.insert(0, sys.argv[1])
def absent(nom):
    raise zoneinfo.ZoneInfoNotFoundError(nom)
zoneinfo.ZoneInfo = absent
from datetime import datetime
from kaboom import valeurs
assert valeurs.PARIS is None
print(datetime.now(valeurs.PARIS).strftime("%Y"))
"""


class Fuseau(unittest.TestCase):
    def test_repli_sur_l_heure_locale(self):
        r = subprocess.run([sys.executable, "-c", CODE, str(APP)], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
