#!/usr/bin/env python3
"""Prüft deploy/update.sh mit einem vorgetäuschten `docker`-Befehl (kein echtes Docker nötig):
aktuell -> nichts tun, Update ok, Update kaputt -> Rückfall mit Daten, keine Wiederholung, Pull-Fehler.

Aufruf:  python3 tests/test_deploy.py"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
fails = 0


def ok(name, cond, extra=""):
    global fails
    print(("  ok    " if cond else "  FEHLER ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails += 1


FAKE_DOCKER = r'''#!/usr/bin/env bash
# Vorgetäuschtes docker für tests/test_deploy.py. Zustand liegt in $FAKE.
F="$FAKE"
echo "$*" >> "$F/calls.log"
get() { cat "$F/$1" 2>/dev/null; }
case "$1" in
  inspect)  # docker inspect -f FORMAT NAME
    case "$3" in
      *State.Health*) get health ;;
      *) get current_id ;;
    esac ;;
  pull) [ "$(get pull_ok)" = "1" ] || exit 1 ;;
  tag) echo "tag $2 -> $3" >> "$F/tags.log" ;;
  image)
    if [ "$2" = "inspect" ]; then
      case "$4" in
        *Labels*) get "ver_$(echo "$5" | tr ':/' '__')" ;;
        *) get remote_id ;;
      esac
    else exit 0; fi ;;
  compose)
    case "$2" in
      stop) : ;;
      logs) echo "fake log" ;;
      up)
        if [ "$DASHBOARD_IMAGE" = "familiendashboard-rollback:latest" ]; then
          get old_id > "$F/current_id"
        else
          get remote_id > "$F/current_id"
          [ -n "$(get new_breaks_data)" ] && echo kaputt > "$PROJECT/data/kaputt.txt"
        fi
        cur=$(get current_id)
        h=$(get "health_for_$(echo "$cur" | tr ':/' '__')"); echo "${h:-healthy}" > "$F/health" ;;
    esac ;;
  run)
    # notify: ... --entrypoint python IMAGE notify.py TITEL TEXT
    if printf '%s\n' "$@" | grep -qx 'notify.py'; then
      echo "NOTIFY: ${@: -2:1} | ${@: -1}" >> "$F/notify.log"
    else
      # in_image: ... --entrypoint sh IMAGE -c "BEFEHL"  (Projektordner liegt hier unter $PROJECT statt /work)
      cmd="${@: -1}"
      bash -c "${cmd//\/work/$PROJECT}"
    fi ;;
  *) : ;;
esac
exit 0
'''


def scenario(name, current, remote, **opt):
    """Legt ein frisches Projekt und den Zustand an, führt update.sh aus und gibt (rc, Zustandsordner, Projekt) zurück."""
    tmp = Path(tempfile.mkdtemp(prefix="deploy-test-"))
    proj, fake, bin_ = tmp / "familiendashboard", tmp / "fake", tmp / "bin"
    (proj / "deploy").mkdir(parents=True)
    (proj / "data").mkdir()
    (proj / "data" / "familie.db").write_text("daten-alt")
    fake.mkdir()
    bin_.mkdir()
    shutil.copy(ROOT / "deploy" / "update.sh", proj / "deploy" / "update.sh")
    (bin_ / "docker").write_text(FAKE_DOCKER)
    (bin_ / "docker").chmod(0o755)
    (fake / "current_id").write_text(current)
    (fake / "old_id").write_text(current)
    (fake / "remote_id").write_text(remote)
    (fake / "pull_ok").write_text("0" if opt.get("pull_fails") else "1")
    (fake / "ver_sha256_old").write_text("v24")
    (fake / "ver_sha256_new").write_text("v25")
    (fake / "ver_sha256_new2").write_text("v26")
    (fake / "health").write_text("healthy")
    if opt.get("unhealthy"):
        (fake / "health_for_sha256_new").write_text(opt["unhealthy"])
    if opt.get("breaks_data"):
        (fake / "new_breaks_data").write_text("1")
    for i in range(opt.get("old_backups", 0)):
        b = proj / "backups"
        b.mkdir(exist_ok=True)
        f = b / f"data-2020010{i}-000000.tar.gz"
        f.write_text("x")
        os.utime(f, (1_600_000_000 + i, 1_600_000_000 + i))
    return tmp, proj, fake, bin_


def run(proj, fake, bin_, **env):
    e = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}", FAKE=str(fake), PROJECT=str(proj),
             HEALTH_WAIT_SECONDS=env.pop("wait", "6"), **env)
    e.pop("DASHBOARD_IMAGE", None)
    return subprocess.run(["bash", str(proj / "deploy" / "update.sh")], env=e, capture_output=True, text=True, timeout=120)


def calls(fake):
    f = fake / "calls.log"
    return f.read_text() if f.exists() else ""


def notes(fake):
    f = fake / "notify.log"
    return f.read_text() if f.exists() else ""


print("1. Schon aktuell")
tmp, proj, fake, bin_ = scenario("aktuell", "sha256:new", "sha256:new")
r = run(proj, fake, bin_)
ok("beendet ohne Fehler", r.returncode == 0, r.stdout + r.stderr)
ok("startet nichts neu", "compose up" not in calls(fake) and "compose stop" not in calls(fake))
ok("keine Nachricht", notes(fake) == "")

print("2. Neue Version, alles gut")
tmp, proj, fake, bin_ = scenario("ok", "sha256:old", "sha256:new", old_backups=3)
r = run(proj, fake, bin_, BACKUPS_KEEP="2")
ok("beendet ohne Fehler", r.returncode == 0, r.stdout + r.stderr)
ok("läuft mit neuer Version", (fake / "current_id").read_text() == "sha256:new")
ok("alte Version für Rückfall gemerkt", "familiendashboard-rollback:latest" in (fake / "tags.log").read_text())
bk = sorted((proj / "backups").glob("data-2*-*.tar.gz"))
new_bk = [b for b in (proj / "backups").glob("data-*.tar.gz") if b.stat().st_size > 10]
ok("Sicherung angelegt", len(new_bk) == 1, str(list((proj / "backups").iterdir())))
ok("alte Sicherungen aufgeräumt (behalte 2)", len(list((proj / "backups").glob("data-*.tar.gz"))) == 2)
ok("Nachricht 'eingespielt' mit Version", "Update eingespielt" in notes(fake) and "v25" in notes(fake), notes(fake))
ok("Daten unverändert", (proj / "data" / "familie.db").read_text() == "daten-alt")

print("3. Neue Version startet nicht")
tmp, proj, fake, bin_ = scenario("kaputt", "sha256:old", "sha256:new", unhealthy="unhealthy", breaks_data=True)
r = run(proj, fake, bin_)
ok("meldet Fehler (Rückgabe 1)", r.returncode == 1, r.stdout + r.stderr)
ok("alte Version läuft wieder", (fake / "current_id").read_text() == "sha256:old")
ok("Daten zurückgespielt (Datei der neuen Version weg)", not (proj / "data" / "kaputt.txt").exists())
ok("Daten der Sicherung da", (proj / "data" / "familie.db").read_text() == "daten-alt")
ok("fehlgeschlagene Daten aufgehoben", any(p.name.startswith("data.failed-") for p in proj.iterdir()))
ok("Nachricht 'fehlgeschlagen'", "Update fehlgeschlagen" in notes(fake), notes(fake))
ok("Image als fehlerhaft gemerkt", (proj / ".deploy" / "failed").read_text().strip() == "sha256:new")
ok("Protokoll gesichert", (proj / ".deploy" / "failed.log").is_file())
before = calls(fake)
r2 = run(proj, fake, bin_)
ok("nächster Lauf probiert dasselbe Image nicht noch einmal", r2.returncode == 0 and "compose" not in calls(fake)[len(before):], r2.stdout)
ok("… und schickt keine zweite Nachricht", notes(fake).count("fehlgeschlagen") == 1)
# Ein noch neueres Image wird wieder versucht
(fake / "remote_id").write_text("sha256:new2")
(fake / "health").write_text("healthy")
r3 = run(proj, fake, bin_)
ok("ein neueres Image wird wieder versucht und läuft", r3.returncode == 0 and (fake / "current_id").read_text() == "sha256:new2", r3.stdout + r3.stderr)
ok("Fehlermarke danach gelöscht", not (proj / ".deploy" / "failed").exists())

print("4. Startet nie fertig (Zeitüberschreitung)")
tmp, proj, fake, bin_ = scenario("haengt", "sha256:old", "sha256:new", unhealthy="starting")
r = run(proj, fake, bin_, wait="3")
ok("Rückfall nach Zeitüberschreitung", r.returncode == 1 and (fake / "current_id").read_text() == "sha256:old", r.stdout + r.stderr)

print("5. Image nicht abrufbar")
tmp, proj, fake, bin_ = scenario("offline", "sha256:old", "sha256:new", pull_fails=True)
r = run(proj, fake, bin_)
ok("beendet ruhig, nichts angefasst", r.returncode == 0 and "compose" not in calls(fake), r.stdout + r.stderr)

print("6. Nachrichten abschaltbar")
tmp, proj, fake, bin_ = scenario("still", "sha256:old", "sha256:new")
r = run(proj, fake, bin_, DEPLOY_NOTIFY="0")
ok("Update läuft, aber keine Nachricht", r.returncode == 0 and notes(fake) == "", r.stdout + r.stderr)

print("7. notify.py schickt nur an Administratoren")
import base64, http.server, sqlite3, threading
sys.path.insert(0, str(ROOT))
import auth, push
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization

got = []
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        got.append(self.path)
        self.send_response(410 if self.path == "/weg" else 201)
        self.end_headers()
    def log_message(self, *a): pass
srv = http.server.HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}"

d = Path(tempfile.mkdtemp(prefix="notify-test-"))
push.load_key(d)
c = sqlite3.connect(d / "familie.db")
auth.init(c); push.init(c)
fid = auth.create_family(c, "Test")
adm = auth.create_user(c, fid, "admin@example.de", "Admin", "passwort-12345", "admin", True)
mem = auth.create_user(c, fid, "mitglied@example.de", "Mitglied", "passwort-12345", "member", False)
adm_id = adm if isinstance(adm, str) else adm["id"] if isinstance(adm, dict) else c.execute("SELECT id FROM users WHERE email='admin@example.de'").fetchone()[0]
mem_id = c.execute("SELECT id FROM users WHERE email='mitglied@example.de'").fetchone()[0]
adm_id = c.execute("SELECT id FROM users WHERE email='admin@example.de'").fetchone()[0]
def sub(uid, path):
    k = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    c.execute("INSERT INTO push_subs(endpoint,user_id,family_id,p256dh,auth) VALUES(?,?,?,?,?)",
              (base + path, uid, fid, push.b64u(k), push.b64u(os.urandom(16))))
sub(adm_id, "/admin1"); sub(adm_id, "/weg"); sub(mem_id, "/mitglied")
c.commit(); c.close()
r = subprocess.run([sys.executable, str(ROOT / "notify.py"), "Titel", "Text"], env=dict(os.environ, DB_PATH=str(d / "familie.db")), capture_output=True, text=True, timeout=60)
ok("läuft ohne Fehler", r.returncode == 0, r.stdout + r.stderr)
ok("Administrator-Gerät bekommt die Nachricht", "/admin1" in got, got)
ok("Mitglied bekommt nichts", "/mitglied" not in got, got)
c = sqlite3.connect(d / "familie.db")
left = [x[0].replace(base, "") for x in c.execute("SELECT endpoint FROM push_subs")]
ok("abgemeldetes Gerät (410) wird entfernt", "/weg" not in left and "/admin1" in left, left)
c.close()
r = subprocess.run([sys.executable, str(ROOT / "notify.py"), "T", "X"], env=dict(os.environ, DB_PATH=str(d / "gibtsnicht.db")), capture_output=True, text=True, timeout=30)
ok("ohne Datenbank: ruhig beenden", r.returncode == 0, r.stdout + r.stderr)
srv.shutdown()

print("\nAlle Deployment-Prüfungen bestanden." if not fails else f"\n{fails} Fehler.")
sys.exit(1 if fails else 0)
