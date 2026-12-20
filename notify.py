#!/usr/bin/env python3
"""Schickt eine Push-Nachricht an die Geräte der Administratoren (Konten mit Superadmin-Recht).
Wird vom Deployment-Skript benutzt: "vXX ist online" oder "Update fehlgeschlagen".

Aufruf im Container:  python notify.py "Titel" "Text"
Braucht DB_PATH (Standard /data/familie.db); der Schlüssel liegt im selben Ordner.
Gibt immer 0 zurück, außer bei falschem Aufruf: eine fehlende Nachricht darf kein Update stoppen."""
import os
import sqlite3
import sys
from pathlib import Path

import push


def main(argv):
    if len(argv) < 3:
        print("Aufruf: python notify.py TITEL TEXT")
        return 2
    title, body = argv[1], argv[2]
    db_path = Path(os.environ.get("DB_PATH", "/data/familie.db"))
    if not db_path.is_file() or not (db_path.parent / "vapid_private.pem").is_file():
        print("notify: keine Datenbank oder kein Push-Schlüssel – nichts zu senden")
        return 0
    if not push.AVAILABLE or not push.load_key(db_path.parent):
        print("notify: Push nicht verfügbar (Bibliothek fehlt)")
        return 0
    c = sqlite3.connect(db_path, timeout=10)
    try:
        subject = push._subject(c)
        rows = c.execute("SELECT s.endpoint, s.user_id, s.p256dh, s.auth FROM push_subs s "
                         "JOIN users u ON u.id = s.user_id AND u.family_id = s.family_id "
                         "WHERE u.superadmin = 1").fetchall()
        ok = gone = failed = 0
        for r in rows:
            sub = {"endpoint": r[0], "user_id": r[1], "p256dh": r[2], "auth": r[3]}
            status = push.send_one(sub, {"title": title, "body": body, "url": "/#profile"}, subject)
            if 200 <= status < 300:
                ok += 1
            elif status in (404, 410):
                gone += 1
                c.execute("DELETE FROM push_subs WHERE endpoint=?", (r[0],))
            else:
                failed += 1
        c.commit()
        print(f"notify: {ok} zugestellt, {gone} abgemeldet, {failed} fehlgeschlagen")
    except sqlite3.Error as e:
        print(f"notify: Datenbankfehler ({e})")
    finally:
        c.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
