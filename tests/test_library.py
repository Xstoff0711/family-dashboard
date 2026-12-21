#!/usr/bin/env python3
"""Prüft den Wikibooks-Importer (Parser) und die Bibliothek-Endpunkte des Servers."""
import json, os, re, subprocess, sys, tempfile, urllib.request, urllib.error, http.cookiejar
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import import_wikibooks as iw

fails = 0
def ok(n, c, x=""):
    global fails
    print(("  ok    " if c else "  FEHLER ") + n + (f"  [{x}]" if x and not c else ""))
    if not c: fails += 1

# --- Variante 1: Listen mit Vorlage-Kopf, Unterüberschriften, nummerierte Schritte
LIST = """{{Rezept|Portionen=4 Personen|Zubereitungszeit=30 min|Schwierigkeitsgrad=Problemlos|Vegetarisch=Ja}}
<!-- Kommentar -->
'''Mousse au chocolat''' ist ein [[w:Dessert|Dessert]].

== Zutaten ==
=== Teig ===
* 200 g [[Zartbitterschokolade]]
* 4 Eier<ref>Quelle</ref>
* 1 Prise ''Salz''
=== Füllung ===
* 250 ml [[Sahne|Schlagsahne]]
== Zubereitung ==
# Schokolade im Wasserbad schmelzen.
# Eier trennen und das Eiweiß steif schlagen.
## Vorsicht: nicht zu lange.
# Alles vorsichtig [http://example.org unterheben].
== Weblinks ==
* [http://x.de Irgendwas]
[[Kategorie:Desserts|Mousse]]
[[Kategorie:Kochbuch/ Alle Rezepte]]
"""
r = iw.parse_recipe("Kochbuch/ Mousse au chocolat", LIST)
ok("Liste: Name ohne Präfix", r and r["name"] == "Mousse au chocolat", r)
ok("Liste: Zutaten bereinigt, Unterüberschriften nicht als Zutat",
   r and r["ing"] == ["200 g Zartbitterschokolade", "4 Eier", "1 Prise Salz", "250 ml Schlagsahne"], r and r["ing"])
ok("Liste: Schritte nummeriert, Weblinks nicht drin", r and len(r["steps"]) == 4 and r["steps"][0] == "Schokolade im Wasserbad schmelzen." and r["steps"][3] == "Alles vorsichtig unterheben.", r and r["steps"])
ok("Liste: Infos", r and r["portions"] == "4 Personen" and r["time"] == "30 min" and r["level"] == "Problemlos" and r["veg"] is True, r)
ok("Liste: Kategorie", r and r["cats"][0] == "Desserts", r and r["cats"])
ok("Liste: Mousse nicht keto (Schokolade ok, Zutaten ohne Zucker) -> Hinweis keto", r and r["keto"] is True, r and r["keto"])

# --- Variante 2: Tabelle
TABLE = """== Zutaten ==
{| class="wikitable"
! Menge !! Zutat
|-
| 500 g || Spaghetti
|-
| 400 g
| Hackfleisch
|-
| style="text-align:right" | 1 Dose || [[Tomate]]n
|}
== Zubereitung ==
Nudeln kochen.

Sauce erhitzen und alles mischen.
[[Kategorie:Nudelgerichte]]
"""
r = iw.parse_recipe("Kochbuch/ Bologneser Sauce", TABLE)
ok("Tabelle: Zeilen zu 'Menge Zutat'", r and r["ing"] == ["500 g Spaghetti", "400 g Hackfleisch", "1 Dose Tomaten"], r and r["ing"])
ok("Tabelle: Fließtext-Schritte", r and r["steps"] == ["Nudeln kochen.", "Sauce erhitzen und alles mischen."], r and r["steps"])
ok("Tabelle: Spaghetti = nicht keto", r and r["keto"] is False, r and r["keto"])

# --- Variante 3: andere Überschriften, Doppelpunkt-Liste, ohne Zubereitungsüberschrift -> keine Schritte, aber Zutaten
ALT = """==Zutaten für 2 Personen==
: 2 EL Öl
: 300 g Hähnchenbrust
==Anleitung==
* Fleisch anbraten.
"""
r = iw.parse_recipe("Kochbuch/ Hähnchenpfanne", ALT)
ok("Alt: 'Zutaten für 2 Personen' und 'Anleitung' erkannt", r and r["ing"] == ["2 EL Öl", "300 g Hähnchenbrust"] and r["steps"] == ["Fleisch anbraten."], r)

# --- Variante 4: ohne Zutaten -> None; Frühstück/Getränk
ok("Ohne Zutaten -> None", iw.parse_recipe("Kochbuch/ Leer", "== Zubereitung ==\n# Nichts.") is None)
r = iw.parse_recipe("Kochbuch/ Müsli", "== Zutaten ==\n* 50 g Nüsse\n[[Kategorie:Frühstück]]")
ok("Frühstück erkannt", r and r["meal"] == "breakfast", r)
r = iw.parse_recipe("Kochbuch/ Glühwein", "== Zutaten ==\n* 1 l Wein\n[[Kategorie:Getränke]]")
ok("Getränk als 'kein Gericht' markiert", r and r["nonmeal"] is True, r)

# --- Bibliothek bauen aus Ordner, Quelle/Verlauf-Links
d = tempfile.mkdtemp()
(Path(d) / "Kochbuch__Mousse au chocolat.wiki").write_text(LIST, encoding="utf-8")
(Path(d) / "Kochbuch__Leer.wiki").write_text("nichts", encoding="utf-8")
lib = Path(d) / "out" / "w.json"
subprocess.run([sys.executable, str(ROOT / "tools" / "import_wikibooks.py"), "--from-dir", d, "--out", str(lib)], check=True, capture_output=True)
data = json.loads(lib.read_text(encoding="utf-8"))
ok("Datei: 1 Rezept, 1 übersprungen", data["count"] == 1 and len(data["items"]) == 1, data["count"])
it = data["items"][0]
ok("Datei: Quelle und Versionsgeschichte als Wikibooks-Link", it["src"].startswith("https://de.wikibooks.org/wiki/") and it["history"].endswith("?action=history"), it["src"])
ok("Datei: Lizenzhinweis", "CC BY-SA" in data["license"], data["license"])

# --- Abruf: HTTP 429 wird abgewartet, Zwischenspeicher macht weiter
import io, urllib.error
calls = {"n": 0, "urls": []}
class FakeResp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False
def fake_urlopen(req, timeout=0):
    calls["n"] += 1; calls["urls"].append(req.full_url)
    q = urllib.parse.parse_qs(urllib.parse.urlparse(req.full_url).query)
    if calls["n"] <= 2:
        raise urllib.error.HTTPError(req.full_url, 429, "Too Many", {"Retry-After": "3"}, None)
    titles = q["titles"][0].split("|")
    pages = [{"pageid": 100 + i, "title": t, "revisions": [{"slots": {"main": {"content": "== Zutaten ==\n* 1 Ei"}}}]} for i, t in enumerate(titles)]
    return FakeResp(json.dumps({"query": {"pages": pages}}).encode())
import urllib.parse
real_open, real_sleep, sleeps = iw.urllib.request.urlopen, iw.time.sleep, []
iw.urllib.request.urlopen, iw.time.sleep = fake_urlopen, sleeps.append
try:
    cpath = Path(tempfile.mkdtemp()) / "c.json"
    got = list(iw.fetch_pages([f"Kochbuch/ R{i}" for i in range(25)], 0, cpath))
    ok("429: nach Wartezeit weitergemacht, alle 25 Seiten da", len(got) == 25 and calls["n"] == 4, (len(got), calls["n"]))
    ok("429: wartet mindestens Retry-After+1", any(s >= 4 for s in sleeps), sleeps)
    ok("Pakete à 20: 2 erfolgreiche Anfragen für 25 Seiten", calls["n"] - 2 == 2, calls["n"])
    ok("User-Agent nennt das Projekt", "github.com/Xstoff0711" in iw.UA)
    before = calls["n"]
    got2 = list(iw.fetch_pages([f"Kochbuch/ R{i}" for i in range(25)], 0, cpath))
    ok("Zwischenspeicher: zweiter Lauf ohne neue Anfragen", len(got2) == 25 and calls["n"] == before, calls["n"] - before)
finally:
    iw.urllib.request.urlopen, iw.time.sleep = real_open, real_sleep

# --- Server-Endpunkte
PORT = 18192
B = f"http://127.0.0.1:{PORT}/"
def client():
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def call(m, p, b=None):
        req = urllib.request.Request(B + p, method=m, data=json.dumps(b).encode() if b is not None else None, headers={"Content-Type": "application/json"})
        try:
            with op.open(req) as r: return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")
    return call

# größere Testbibliothek (3 Rezepte)
items = [
    {"id": "wb1", "name": "Apfelkuchen", "ing": ["3 Äpfel", "200 g Mehl"], "steps": ["Backen."], "cats": ["Kuchen"], "veg": True, "keto": False, "meal": "main", "nonmeal": False, "src": "https://de.wikibooks.org/wiki/Kochbuch/_Apfelkuchen", "history": "x"},
    {"id": "wb2", "name": "Hack-Zucchini-Pfanne", "ing": ["500 g Hack", "2 Zucchini"], "steps": ["Braten."], "cats": ["Pfannengerichte"], "veg": False, "keto": True, "meal": "main", "nonmeal": False, "src": "https://de.wikibooks.org/wiki/Kochbuch/_Hack", "history": "x"},
    {"id": "wb3", "name": "Glühwein", "ing": ["1 l Wein"], "steps": [], "cats": ["Getränke"], "veg": True, "keto": False, "meal": "main", "nonmeal": True, "src": "https://de.wikibooks.org/wiki/Kochbuch/_Gl", "history": "x"},
]
dd = tempfile.mkdtemp()
(Path(dd) / "library").mkdir()
(Path(dd) / "library" / "wikibooks.json").write_text(json.dumps({"source": "Wikibooks", "license": iw.LICENSE, "fetched": "2026-12-21", "count": 3, "items": items}), encoding="utf-8")
srv = subprocess.Popen([sys.executable, "-u", str(ROOT / "server.py")], env=dict(os.environ, DB_PATH=f"{dd}/f.db", PORT=str(PORT), EVENTS_AUTO="0"),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
try:
    code = None
    for line in srv.stdout:
        m = re.search(r"Einrichtungscode: ([0-9a-f]+)", line)
        if m: code = m.group(1)
        if "läuft auf Port" in line: break
    anon = client()
    s, _ = anon("GET", "api/library")
    ok("Ohne Anmeldung kein Zugriff", s == 401, s)
    a = client()
    a("POST", "api/auth/setup", {"code": code, "family_name": "F", "name": "Ich", "email": "i@x.de", "password": "passwort-12345"})
    s, r = a("GET", "api/library")
    ok("Liste: Gesamtzahl, Lizenz, Arten", s == 200 and r["total"] == 3 and "CC BY-SA" in r["license"] and "Kuchen" in r["cats"], r)
    ok("Liste: Getränke bleiben enthalten (Filter über Art)", any(x["name"] == "Glühwein" for x in r["items"]))
    ok("Liste: ohne Zutaten/Schritte-Volltext (leicht)", all("ing" not in x and x["steps"] in (True, False) for x in r["items"]), r["items"][0])
    s, r = a("GET", "api/library?q=zucchini")
    ok("Suche im Namen", r["total"] == 1 and r["items"][0]["id"] == "wb2", r)
    s, r = a("GET", "api/library?q=mehl")
    ok("Suche in den Zutaten", r["total"] == 1 and r["items"][0]["id"] == "wb1", r)
    s, r = a("GET", "api/library?cat=Getr%C3%A4nke")
    ok("Filter nach Art", r["total"] == 1 and r["items"][0]["id"] == "wb3", r)
    s, r = a("GET", "api/library?keto=1")
    ok("Filter 'evtl. keto'", r["total"] == 1 and r["items"][0]["id"] == "wb2", r)
    s, r = a("GET", "api/library?limit=1&offset=1")
    ok("Seitenweise", len(r["items"]) == 1 and r["total"] == 3 and r["offset"] == 1, r)
    s, r = a("GET", "api/library/wb2")
    ok("Einzelnes Rezept mit Zutaten und Schritten", s == 200 and r["ing"] == ["500 g Hack", "2 Zucchini"] and r["steps"] == ["Braten."] and r["src"].startswith("https://de.wikibooks.org/"), r)
    s, r = a("GET", "api/library/..%2Fetc")
    ok("Ungültige ID abgelehnt", s in (400, 404), s)
    s, r = a("GET", "api/library/wb999")
    ok("Unbekannte ID 404", s == 404, s)
    # Datei fehlt -> freundliche Antwort statt Fehler
    os.remove(Path(dd) / "library" / "wikibooks.json")
    s, r = a("GET", "api/library")
    ok("Ohne Datei: available=false", s == 200 and r["available"] is False and r["total"] == 0, r)
finally:
    srv.terminate()
    try: srv.wait(5)
    except Exception: srv.kill()

print("FEHLER:", fails) if fails else print("Alles in Ordnung.")
sys.exit(1 if fails else 0)
