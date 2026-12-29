#!/usr/bin/env python3
"""Prüft das Foto beim Link-Import: Bildadresse finden (ld+json / og:image) und den Bild-Endpunkt."""
import json, os, re, struct, subprocess, sys, tempfile, threading, urllib.request, urllib.error, http.cookiejar, zlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DB_PATH", tempfile.mkdtemp() + "/x.db")
import server

fails = 0
def ok(n, c, x=""):
    global fails
    print(("  ok   " if c else "  FEHLER ") + n + ("" if c else f"  -> {x}"))
    if not c: fails += 1

def ld(extra): return '<script type="application/ld+json">' + json.dumps({"@type": "Recipe", "name": "Test", "recipeIngredient": ["1 Ei"], "recipeInstructions": "Kochen.", **extra}) + "</script>"
P = "https://blog.example/rezept/x"
def img(html): return (server.parse_recipe_page(html, P) or {}).get("image")

print("Bildadresse finden")
ok("ld+json image als Text", img(ld({"image": "https://c.example/a.jpg"})) == "https://c.example/a.jpg")
ok("Liste, erstes Bild", img(ld({"image": ["https://c.example/1.jpg", "https://c.example/2.jpg"]})) == "https://c.example/1.jpg")
ok("ImageObject mit url", img(ld({"image": {"@type": "ImageObject", "url": "https://c.example/o.webp"}})) == "https://c.example/o.webp")
ok("relative Adresse wird aufgelöst", img(ld({"image": "/bilder/a.jpg"})) == "https://blog.example/bilder/a.jpg")
ok("Fallback og:image", img(ld({}) + '<meta property="og:image" content="https://c.example/og.jpg?a=1&amp;b=2">') == "https://c.example/og.jpg?a=1&b=2")
ok("kein Bild -> kein Feld", "image" not in server.parse_recipe_page(ld({}), P))
ok("javascript: wird verworfen", img(ld({"image": "javascript:alert(1)"})) in (None, ""))

print("Endpunkt /api/import-image")
def png(n=8):
    raw = b"".join(b"\x00" + b"\xc8\x28\x28" * n for _ in range(n))
    ch = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b"")
PNG = png()
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        base = f"http://127.0.0.1:{self.server.server_port}"
        if self.path == "/rezept":
            body = ld({"image": base + "/bild.png"}).encode(); ct = "text/html"
        elif self.path == "/bild.png": body, ct = PNG, "image/png"
        elif self.path == "/text": body, ct = b"hallo", "text/plain"
        elif self.path == "/svg": body, ct = b"<svg/>", "image/svg+xml"
        elif self.path == "/gross": body, ct = b"x" * (9 * 1024 * 1024), "image/png"
        else: self.send_response(404); self.end_headers(); return
        self.send_response(200); self.send_header("Content-Type", ct); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
web = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=web.serve_forever, daemon=True).start()
W = f"http://127.0.0.1:{web.server_port}"

PORT = 18195; B = f"http://127.0.0.1:{PORT}/"
def client():
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def call(m, p, b=None, raw=False):
        req = urllib.request.Request(B + p, method=m, data=json.dumps(b).encode() if b is not None else None, headers={"Content-Type": "application/json"})
        try:
            with op.open(req) as r: return r.status, (r.read() if raw else json.loads(r.read() or b"{}")), r.headers.get("Content-Type")
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}"), None
    return call
dd = tempfile.mkdtemp()
def start(private):
    return subprocess.Popen([sys.executable, "-u", str(ROOT / "server.py")], env=dict(os.environ, DB_PATH=f"{dd}/f{private}.db", PORT=str(PORT), EVENTS_AUTO="0", IMPORT_ALLOW_PRIVATE=private),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
def wait(srv):
    code = None
    for line in srv.stdout:
        m = re.search(r"Einrichtungscode: ([0-9a-f]+)", line)
        if m: code = m.group(1)
        if "läuft auf Port" in line: break
    return code
def stop(srv):
    srv.terminate()
    try: srv.wait(5)
    except Exception: srv.kill()

srv = start("1")
try:
    code = wait(srv)
    s, _, _ = client()("POST", "api/import-image", {"url": W + "/bild.png"})
    ok("ohne Anmeldung 401", s == 401, s)
    a = client(); a("POST", "api/auth/setup", {"code": code, "family_name": "F", "name": "Ich", "email": "i@x.de", "password": "passwort-12345"})
    s, d, _ = a("POST", "api/import-url", {"url": W + "/rezept"})
    ok("Import liefert Bildadresse", s == 200 and d.get("image") == W + "/bild.png", d)
    s, b, ct = a("POST", "api/import-image", {"url": W + "/bild.png"}, raw=True)
    ok("Bild kommt unverändert mit Bildtyp", s == 200 and b == PNG and ct == "image/png", (s, ct))
    for name, path in (("Text", "/text"), ("SVG", "/svg"), ("zu groß", "/gross"), ("404", "/nix")):
        s, d, _ = a("POST", "api/import-image", {"url": W + path})
        ok(f"{name} wird abgelehnt (422)", s == 422 and d.get("message"), (s, d))
    s, d, _ = a("POST", "api/import-image", {"url": "ftp://x/y.png"})
    ok("ftp:// abgelehnt", s == 422, s)
finally:
    stop(srv)

srv = start("0")   # ohne Testerlaubnis: interne Adressen gesperrt
try:
    code = wait(srv)
    a = client(); a("POST", "api/auth/setup", {"code": code, "family_name": "F", "name": "Ich", "email": "i@x.de", "password": "passwort-12345"})
    s, d, _ = a("POST", "api/import-image", {"url": W + "/bild.png"})
    ok("interne Adresse gesperrt (kein offener Proxy)", s == 422 and "nicht erlaubt" in d.get("message", ""), (s, d))
finally:
    stop(srv)

print("FEHLER:", fails) if fails else print("Alles in Ordnung.")
sys.exit(1 if fails else 0)
