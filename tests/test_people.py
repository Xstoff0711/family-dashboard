#!/usr/bin/env python3
"""Prüft Personen ohne Konto und Ernährung pro Person (seit v20) gegen einen frisch gestarteten Server."""
import json, os, re, subprocess, sys, tempfile, urllib.request, urllib.error, http.cookiejar
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 18191
B = f"http://127.0.0.1:{PORT}/"
fails = 0
def ok(n, c, x=""):
    global fails
    print(("  ok    " if c else "  FEHLER ") + n + (f"  [{x}]" if x and not c else ""))
    if not c: fails += 1
def client():
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def call(m, p, b=None):
        req = urllib.request.Request(B + p, method=m, data=json.dumps(b).encode() if b is not None else None, headers={"Content-Type": "application/json"})
        try:
            with op.open(req) as r: return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")
    return call

d = tempfile.mkdtemp()
srv = subprocess.Popen([sys.executable, "-u", str(ROOT / "server.py")], env=dict(os.environ, DB_PATH=f"{d}/f.db", PORT=str(PORT), EVENTS_AUTO="0"),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
try:
    code = None
    for line in srv.stdout:
        m = re.search(r"Einrichtungscode: ([0-9a-f]+)", line)
        if m: code = m.group(1)
        if "läuft auf Port" in line: break
    a = client()
    s, me = a("POST", "api/auth/setup", {"code": code, "family_name": "F", "name": "Ich", "email": "i@x.de", "password": "passwort-12345"})
    ok("people enthält das eigene Konto", [p["name"] for p in me["family"]["people"]] == ["Ich"] and me["family"]["people"][0]["account"], me["family"].get("people"))
    inv = a("POST", "api/invites", {})[1]["token"]
    b = client(); s, pm = b("POST", "api/auth/register", {"token": inv, "email": "p@x.de", "name": "Partnerin", "password": "passwort-12345"})
    pid_b = pm["user"]["id"]
    s, r = b("POST", "api/me", {"diet": "keto"})
    ok("Eigene Ernährung setzen", s == 200 and [p["diet"] for p in r["family"]["people"]] == ["normal", "keto"], (s, r))
    s, r = b("POST", "api/me", {"diet": "vegan"})
    ok("Ungültige Ernährung abgelehnt", s == 400, s)
    s, r = a("POST", "api/family/people", {"name": "Mia", "color": "#14b8a6"})
    ok("Admin legt Kind an", s == 200 and [p["name"] for p in r["family"]["people"]] == ["Ich", "Partnerin", "Mia"] and not r["family"]["people"][2]["account"], r)
    mia = r["family"]["people"][2]["id"]
    s, r = a("POST", "api/family/people", {"name": "Ben", "diet": "normal"})
    ben = r["family"]["people"][3]["id"]
    s, r = b("POST", "api/family/people", {"name": "X"})
    ok("Mitglied ohne Admin-Rolle darf keine Person anlegen", s == 403, s)
    s, r = a("PUT", f"api/family/people/{mia}", {"name": "Mia Sophie", "diet": "keto"})
    p = [x for x in r["family"]["people"] if x["id"] == mia][0]
    ok("Person ändern", s == 200 and p["name"] == "Mia Sophie" and p["diet"] == "keto", r)
    s, r = a("PUT", f"api/family/people/{pid_b}", {"diet": "normal"})
    ok("Admin ändert Ernährung eines Kontos", s == 200 and [x for x in r["family"]["people"] if x["id"] == pid_b][0]["diet"] == "normal", r)
    s, r = a("PUT", f"api/family/people/{mia}", {"color": "rot"})
    ok("Ungültige Farbe abgelehnt", s == 400, s)
    s, r = a("PUT", f"api/family/people/{mia}", {"name": ""})
    ok("Leerer Name abgelehnt", s == 400, s)
    # andere Familie darf nichts sehen/ändern
    inv2 = a("POST", "api/invites", {"new_family": True})[1]["token"]
    c = client(); c("POST", "api/auth/register", {"token": inv2, "email": "c@x.de", "name": "Cara", "password": "passwort-12345", "family_name": "G"})
    s, r = c("PUT", f"api/family/people/{mia}", {"name": "gekapert"})
    ok("Fremde Familie kann Person nicht ändern", s == 404, s)
    s, r = c("PUT", f"api/family/people/{pid_b}", {"diet": "keto"})
    ok("Fremde Familie kann Konto nicht ändern", s == 404, s)
    s, r = c("DELETE", f"api/family/people/{ben}")
    ok("Fremde Familie kann Person nicht löschen", s == 404, s)
    s, r = c("GET", "api/me")
    ok("Fremde Familie sieht nur sich", [x["name"] for x in r["family"]["people"]] == ["Cara"], r["family"]["people"])
    s, r = a("DELETE", f"api/family/people/{ben}")
    ok("Person entfernen", s == 200 and ben not in [x["id"] for x in r["family"]["people"]], r)
finally:
    srv.terminate()
print("\nAlle Personen-Prüfungen bestanden." if not fails else f"\n{fails} Fehler.")
sys.exit(1 if fails else 0)
