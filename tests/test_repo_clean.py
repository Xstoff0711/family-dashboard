#!/usr/bin/env python3
"""Schutz vor Rechtsproblemen: keine Bilder, Rezeptdaten, Datenbanken oder Schlüssel im Repo.
Prüft alle von Git verfolgten Dateien (und alle Dateien, die dazukommen würden)."""
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWED_IMAGES = {"static/icon-192.png", "static/icon-512.png", "static/apple-touch-icon.png"}   # eigene App-Symbole
files = set(subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")) - {""}
bad = []
for f in sorted(files):
    low = f.lower()
    if re.search(r"\.(jpe?g|png|webp|gif|avif|bmp|tiff?|heic|svg)$", low) and f not in ALLOWED_IMAGES:
        bad.append((f, "Bild (nicht erlaubt; nur die App-Symbole)"))
    elif re.search(r"\.(db|sqlite3?|pem|key|zip|tar|gz|tgz)$", low) or "-journal" in low:
        bad.append((f, "Datenbank, Schlüssel oder Archiv"))
    elif re.match(r"(data|backups|library|photos|\.deploy)/", low) or "/library/" in low or "/photos/" in low:
        bad.append((f, "Datenordner"))
    elif low.endswith(".json") and not low.startswith(("static/manifest", ".github/")):
        bad.append((f, "JSON-Datei (Rezept-/Bibliotheksdaten gehören nicht ins Repo)"))
    elif f.startswith("data/") or re.search(r"wikibooks.*\.json", low):
        bad.append((f, "Bibliotheksdaten"))
# Rezept-Startdaten sind eigene Formulierungen im Code; eine Datei mit sehr vielen Rezepten wäre verdächtig
for f in sorted(files):
    p = ROOT / f
    if p.is_file() and p.stat().st_size > 1_500_000:
        bad.append((f, "Datei über 1,5 MB (Bilder/Daten?)"))
for f, why in bad:
    print(f"  FEHLER {f}: {why}")
print("FEHLER: verbotene Dateien im Repo" if bad else "Repo sauber: keine Bilder, Rezept- oder Nutzerdaten.")
sys.exit(1 if bad else 0)
