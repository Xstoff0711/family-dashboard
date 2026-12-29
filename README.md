# Familiendashboard

Mealplaner (mit Keto-Markierung), Rezepte, Einkaufsliste, Ideen nach Jahreszeit (Krefeld) und Haushaltsaufgaben.
Läuft als ein einzelner Container (Python + SQLite, keine Abhängigkeiten).

## Auf den Homeserver bringen (Schritt für Schritt)

1. Zip auf den Server kopieren (vom PC aus, `homeserver` = Tailscale-Name oder IP):
   `scp familiendashboard.zip benutzer@homeserver:~/`
2. Auf dem Server entpacken und starten:
   ```bash
   unzip familiendashboard.zip && cd familiendashboard
   docker compose up -d --build
   curl http://127.0.0.1:8081/healthz     # sollte ok melden
   ```
3. Anschauen: vom PC im Tailnet `http://homeserver:8081` öffnen, falls der Port nicht nur lokal gebunden ist.
   Standardmäßig lauscht der Container nur auf `127.0.0.1`. Für einen ersten Blick ohne Caddy in der
   `docker-compose.yml` `"127.0.0.1:8081:8080"` durch `"8081:8080"` ersetzen (im Tailnet erreichbar), später wieder zurücksetzen.
4. Danach Caddy-Eintrag anlegen (siehe unten) und `caddy reload`.
5. Handy: Seite öffnen und "Zum Startbildschirm hinzufügen".

Auch direkt auf dem eigenen PC ausprobieren: Docker Desktop installieren, Zip entpacken, `docker compose up -d --build`, dann `http://localhost:8081`.

Update später: neue Zip drüberentpacken (`data/` bleibt), dann `docker compose up -d --build`.

## Starten

```bash
docker compose up -d --build
# Test lokal auf dem Server:
curl http://127.0.0.1:8081/healthz
```

Daten liegen in `./data/familie.db`. Backup = diese Datei kopieren.

## Namensvergabe mit Tailscale + Caddy

Es gibt zwei saubere Varianten, je nachdem ob du eine eigene Domain hast.

**A) Eigene Domain, Wildcard per DNS-Challenge (schöne Namen)**
Beispiel: `familie.home.deinedomain.de`, der DNS-Eintrag zeigt auf die Tailscale-IP (100.x.y.z) deines Homeservers.
Dafür braucht Caddy ein DNS-Plugin deines Anbieters für die Zertifikate.

```caddyfile
familie.home.deinedomain.de {
    reverse_proxy 127.0.0.1:8081
}
```

**B) Nur Tailscale, ohne eigene Domain**
Caddy kann Zertifikate von Tailscale nur für den Rechnernamen holen, also `homeserver.dein-tailnet.ts.net`.
Dann bekommt jeder Dienst einen eigenen Port oder Pfad:

```caddyfile
homeserver.dein-tailnet.ts.net:8443 {
    reverse_proxy 127.0.0.1:8081
}
```

Die App nutzt nur relative URLs und läuft deshalb auch unter einem Unterpfad (`handle_path /familie/* { reverse_proxy 127.0.0.1:8081 }`).

Namensvorschlag: **familie** (kurz, auf dem Handy leicht zu tippen). Auf dem Handy: Seite öffnen, "Zum Startbildschirm hinzufügen".

## Hinweise

- Anmeldung (seit v15): E-Mail + Passwort, jede Familie sieht nur ihre eigenen Daten. Den Port trotzdem nie ohne Caddy/TLS ins Internet freigeben.
- Erster Start nach dem Update: `docker compose logs familiendashboard` zeigt den Einrichtungscode. Dann die Seite öffnen und das erste Konto anlegen; alle bisherigen Daten gehören danach zu dieser Familie. Der Server legt vorher `data/familie.db.vor-auth-<Datum>` als Backup an.
- Weitere Familien/Mitglieder: im Profil (Klick auf den Kreis oben rechts) Einladungslink erzeugen (7 Tage gültig, einmal nutzbar). „Neue Familie einladen“ gibt es nur für das erste Konto (Betreiber).
- Rückweg auf v14: alte Zip entpacken. Die Altdaten (`kv`-Tabelle, `data/photos/*.jpg`) bleiben unverändert erhalten.
- Test: `python3 tests/test_auth.py` startet einen Testserver und prüft Anmeldung und Trennung der Familien.
- Zwei Personen gleichzeitig: Es gilt "letzte Änderung gewinnt" pro Bereich (Rezepte, Plan, ...). Beim Zurückkehren in die App wird neu geladen.

## Rezeptfotos

Fotos pro Rezept liegen als Dateien in `./data/photos/`. Sie werden im Browser auf 1000 px verkleinert, bevor sie hochgeladen werden.
Backup: den ganzen Ordner `./data` sichern (Datenbank + Fotos).

## Events (Familie) und Ausgehen (Erwachsene)

Die Events kommen direkt von der Veranstaltungsseite der Stadt Krefeld (`krefeld.de/events`).
Der Server ruft sie höchstens einmal täglich ab (beim Öffnen der Seite oder per Knopf "↻ Aktualisieren") und
liest Titel, Datum, Uhrzeit, Kurzbeschreibung und den Link zur Detailseite aus.

- Tab **Heute**: bis zu 3 Vorschläge, zuerst Events der Kategorie "Kinder & Familie", dann feste Ideen der Jahreszeit. Tab **Ideen**: vollständige Liste aller Veranstaltungen des nächsten Monats (Terminserien mit jedem Datum), filter- und durchsuchbar.
- Tab **Ausgehen**: Konzerte, Theater, Märkte, Party, Film/Lesungen und Ausstellungen des nächsten Monats, filterbar, mit "Nur Fr–So".
  Mit 📍 merkst du dir Termine für einen Abend zu zweit.

Hinweise:
- Es gibt keinen offiziellen Feed. Ändert die Stadt ihr Seitenlayout, muss der Auslesecode angepasst werden (`parse_krefeld` in `server.py`).
- Die Stadtseite nennt in der Liste keinen Ort. Details stehen hinter dem Link.
- Daten und Zeiten bitte immer kurz auf der Webseite gegenprüfen.
- `EVENTS_AUTO=0` in `.env` schaltet die tägliche Automatik aus.

Weitere Einstellungen in `.env`: `EVENTS_WINDOW_DAYS` (Standard 31), `EVENTS_REFRESH_HOURS` (24).

## Orte und Zeitraum (v11)

Der Server liest krefeld.de und kindaling.de (Regionen Düsseldorf und Köln) und speichert alle Events
aus rund 26 Städten der Region. In der App wählst du unter „Ideen" und „Ausgehen" per Dropdown
**📍 Orte** aus, woher Events angezeigt werden: Umkreis-Schnellwahl (10/25/40/60 km um Krefeld, Luftlinie grob),
einzelne Städte an-/abhaken, „Alle"/„Keine". Die Auswahl ist für alle Geräte gleich. Darunter schaltest du
zwischen „Diese Woche" und „Ganzer Monat" um. Es werden immer ALLE Events des Zeitraums gezeigt, nach Tag gruppiert, mit Uhrzeit.
Die „3 Vorschläge für heute" nutzen dieselbe Ortsauswahl.

Optional per Umgebungsvariable: `KINDALING_REGIONS` (Standard `duesseldorf,koeln`), `EVENTS_CITIES`.

Vergangenes wird ausgeblendet (v13): Events, die vor heute geendet haben, und eintägige Events von heute,
deren Startzeit schon vorbei ist. Mehrtägige, noch laufende Events stehen unter „Läuft gerade".

## Haushalt (v14)

Feste Woche Mo–So mit ‹ › zum Blättern, Fortschrittsbalken, ＋ an jedem Tag. 🔁 kennzeichnet wiederkehrende
Aufgaben, ein Farbpunkt zeigt die Zuständigkeit (blau = Ich, pink = Partnerin, beide = Beide).
Über ⋯ an jeder Aufgabe: auf morgen/anderes Datum verschieben, diesmal überspringen (unten „Übersprungen“ → wieder einblenden),
bearbeiten, Serie löschen. Rhythmen: täglich, wöchentlich, alle 2 Wochen, monatlich, einmalig.
Offenes aus den letzten 14 Tagen steht als „Überfällig“ oben (auch auf „Heute“ als Hinweis).
Sonntags gibt es den Wochenabschluss. 📋 Vorlagen: fertige Aufgaben zum Antippen (auch „Alle Aufgaben entfernen“).
Aufgaben mit 🛒 öffnen direkt die Einkaufsliste.

## Benachrichtigungen (v17)

Wenn jemand aus der Familie eine Aufgabe abhakt, etwas auf die Einkaufsliste setzt oder den
Essensplan ändert, bekommen die anderen eine Push-Nachricht. Jeder schaltet das im Profil unter
🔔 pro Gerät ein und wählt, worüber er informiert werden will. Eigene Änderungen melden nichts;
mehrere Änderungen innerhalb von 20 Sekunden kommen gesammelt; ein sofort wieder entfernter
Haken meldet gar nichts.

Voraussetzungen:
- **Sichere Verbindung:** Das Gerät muss dem Zertifikat vertrauen (siehe Einrichtungsseite unten).
- **iPhone/iPad:** ab iOS 16.4 und nur, wenn das Dashboard über *Teilen → Zum Home-Bildschirm*
  hinzugefügt wurde und von dort geöffnet wird.
- **Server:** braucht ausgehenden Zugang ins Internet zu den Push-Diensten
  (`fcm.googleapis.com`, `*.push.apple.com`, `*.push.services.mozilla.com`, `*.notify.windows.com`).
- **Kontaktadresse:** Apple verlangt eine echte Adresse (keine `.lan`/`.local`). Standard ist die
  E-Mail des ersten Admin-Kontos; ändern über `PUSH_CONTACT=mailto:du@example.de` in der `.env`.

Der Schlüssel liegt in `./data/vapid_private.pem`. Bleibt er erhalten (Backup!), bleiben alle
Geräte angemeldet. Geht er verloren, muss jeder die Benachrichtigungen einmal neu einschalten.
Fehler beim Versand stehen im Container-Log (`Push: …`).

### Einrichtungsseite und Caddyfile

`http://family-dashboard.lan/einrichten` (ohne „s“) prüft, ob das Gerät dem Caddy-Zertifikat
vertraut, bietet es zum Herunterladen an und zeigt die Schritte für iPhone, Android, Windows, Mac und
Linux. Diesen Link schickst du an neue Familienmitglieder. Dafür im Caddyfile **zusätzlich** zum
bestehenden Block:

```caddyfile
family-dashboard.lan {
	tls internal
	reverse_proxy familiendashboard:8080
}

http://family-dashboard.lan {
	handle /caddy-root.crt {
		root * /data/caddy/pki/authorities/local
		rewrite * /root.crt
		header Content-Type application/x-x509-ca-cert
		file_server
	}
	handle /einrichten {
		reverse_proxy familiendashboard:8080
	}
	handle /icon-192.png {
		reverse_proxy familiendashboard:8080
	}
	handle {
		redir https://{host}{uri} 308
	}
}
```

`/data/caddy/pki/...` ist der Pfad im offiziellen Caddy-Container. Läuft Caddy anders, liegt
`root.crt` unter `<Caddy-Datenordner>/pki/authorities/local/`. Über HTTP geht nur das öffentliche
Root-Zertifikat raus, keine Daten. Danach `docker exec caddy caddy reload --config /etc/caddy/Caddyfile`
(Containername ggf. anpassen).

## Einkauf abschließen (v18)

Seit v24 zählen nur Gerichte ab heute; vergangene Tage der Woche werden ausgeblendet.
Abhaken legt einen Artikel in den eingeklappten Abschnitt „✓ Im Wagen“; Haken dort entfernen legt
ihn zurück. „Einkauf abschließen“ löscht eigene Artikel im Wagen, merkt Rezeptzutaten für diese
Woche als gekauft (`shopping.bought`, sie erscheinen nicht wieder), hakt die nächste offene Aufgabe
mit 🛒-Knopf (z. B. Wocheneinkauf) im Haushalt ab und meldet „Einkauf erledigt“ an die Familie
(Ereignis `shopdone`, im Profil abschaltbar; die Wocheneinkauf-Meldung wird dann verschluckt).
Danach einige Sekunden „Rückgängig“; wer das nutzt, löst keine Nachricht aus. Sind alle Artikel
abgehakt, erscheint oben „Alles im Wagen 🎉“. „Häkchen zurücksetzen“ holt alles dieser Woche zurück.

## Mehrere Geräte gleichzeitig (v19)

Jeder Bereich (Aufgaben, Einkauf, Essensplan, Rezepte, Ideen, Einstellungen) hat pro Familie eine
Versionsnummer (`fkv.ver`). Ein Gerät speichert mit `If-Match: <Version>`; hat inzwischen jemand
anderes gespeichert, antwortet der Server mit 409 und dem aktuellen Stand. Das Gerät führt dann seine
eigenen Änderungen in diesen Stand ein (3-Wege-Vergleich: letzter bekannter Stand, eigener Stand,
Server-Stand; Listen mit `id` pro Eintrag, Haken/Schlüssel einzeln) und speichert erneut. So gehen
gleichzeitige Haken nicht mehr verloren. Ändern zwei Personen genau denselben Wert, gewinnt die
neuere Eingabe.

Solange die Seite sichtbar ist, fragt sie alle 5 Sekunden `GET /api/versions` ab und lädt nur bei
Änderungen nach. Offene Dialoge und laufende Eingaben werden dabei nicht unterbrochen; die Anzeige
wird danach aktualisiert.

Tests: `python3 tests/test_sync.py`, `node tests/test_merge.js`, Zwei-Geräte-Test
`BASE=http://127.0.0.1:18085 CODE=<Code> node tests/e2e_sync.js` gegen einen frischen Server.

## Personen und Ernährung (v20)

Zuweisen kann man im Essensplan und bei Aufgaben „Alle“ oder beliebige Personen per Namen. Personen
sind alle Konten der Familie plus Personen ohne Konto (z. B. Kinder), die Admins im Profil unter
„Familie“ anlegen, ändern und entfernen (Tabelle `persons`). Jede Person hat eine Ernährung
(`normal`/`keto`, `users.diet` bzw. `persons.diet`); jeder stellt seine eigene im Profil ein, Admins
auch für andere. „nicht keto“ erscheint, wenn eine zugewiesene Person keto isst; der
Wochenvorschlag trennt an einzelnen Abenden nach Ernährung.

Gespeichert wird `who: "all"` oder eine Liste von Personen-IDs. Alte Werte aus v19 und früher
(`me`, `partner`, `both`, `kids`) bleiben erhalten und werden bei der Anzeige aufgelöst: „Ich“ =
erstes Konto, „Partnerin“ = zweites Konto, Kinder = alle Personen ohne Konto. Beim Bearbeiten eines
Eintrags wird daraus eine feste Namensliste. Test: `python3 tests/test_people.py`.

## Rezepte teilen und Quelle (v23)

**Teilen ins Dashboard (Android):** Die installierte App (Chrome → „App installieren“ bzw. „Zum
Startbildschirm hinzufügen“) erscheint im Teilen-Menü als „Familie“. Ein geteilter Link landet unter
`/teilen?url=…&text=…`; das Dashboard sucht darin den ersten Link, öffnet die Rezepte und startet den
Link-Import (bei Bedarf nach der Anmeldung). War die App schon vor v23 installiert, einmal entfernen
und neu hinzufügen, damit Android das Teilen-Ziel übernimmt. iPhone/iPad unterstützen Teilen-Ziele für
Web-Apps nicht.

**Quelle:** Per Link importierte Rezepte speichern den Link (`src`). Liste und Rezeptansicht zeigen
dafür einen Knopf ↗ (öffnet das Original in neuem Tab) und „Quelle: <Seite>“. Im Bearbeiten-Dialog
lässt sich der Link auch nachtragen oder ändern.

**Foto beim Link-Import (v31):** Der Import liest das Hauptbild der Seite (schema.org `image`, sonst `og:image`).
Der Server holt es (`POST /api/import-image`, nur angemeldet, nur öffentliche Adressen, nur JPEG/PNG/WebP/GIF,
max. 8 MB), der Browser rechnet es auf höchstens 800 px als JPEG (Qualität 72) um, meist 30–100 KB, und legt es
wie ein eigenes Foto ins Rezept. Im Dialog lässt es sich ändern oder entfernen; klappt das Laden nicht, geht der
Import ohne Foto weiter. Hinweis: Fotos auf Rezeptseiten gehören den Seitenbetreibern; für die private
Familiensammlung gedacht, nicht zum Weitergeben.

## Rezeptbibliothek (v27)

Die Rezepte-Seite zeigt **eine** Liste: zuerst eure Rezepte, darunter die freien Rezepte aus dem **deutschen Wikibooks-Kochbuch** (Lizenz CC BY-SA, ca. 600 Rezepte) mit Bild, Stichwort „📚 Bibliothek“ und einem ＋. Suche, Zutaten und Filter gelten für beides; ein Auswahlfeld stellt auf „Nur unsere Rezepte“ oder „Nur Bibliothek“ um (dann auch mit Art, z. B. Desserts, Getränke, und „Vegetarisch“). Antippen öffnet eine Vorschau mit Zutaten, Zubereitung und Foto; „＋ In unsere Rezepte“ öffnet den gewohnten Rezept-Dialog (prüfen, speichern). Übernommene Rezepte verschwinden aus dem Bibliotheksteil. „Kindgerecht“, „Thermomix“ und „Frühstück + Hauptgericht“ gibt es nur bei euren Rezepten und blenden die Bibliothek aus.

Einmalig auf dem Homeserver einlesen (im Ordner `~/familiendashboard`, nur Python nötig, kein Container-Neustart):

```
python3 tools/import_wikibooks.py --out data/library/wikibooks.json
```

- Der Server liest die Datei beim nächsten Öffnen automatisch neu. Ohne Datei zeigt die Bibliothek einen Hinweis.
- Vorher das Format prüfen: `python3 tools/import_wikibooks.py --probe 3` zeigt den Rohtext von drei Rezepten und was daraus gelesen wurde.
- Das Skript ruft die Wikibooks-Schnittstelle höflich ab (1 Anfrage pro Sekunde, 50 Seiten je Anfrage) und meldet am Ende, wie viele Rezepte ohne Zubereitung sind.
- **Keto** ist nur geschätzt (Zutaten mit Mehl, Zucker, Kartoffeln, Nudeln, Reis usw. gelten als „nicht keto“) und wird im Dialog nur vorbelegt. **Kindgerecht** wird nie vorbelegt.
- Namensnennung: Jedes übernommene Rezept speichert den Wikibooks-Link (`src`); dort steht in der Versionsgeschichte, wer es geschrieben hat. Eigene Änderungen an übernommenen Rezepten bleiben euer Privatgebrauch; wer Rezepte weitergibt, muss Quelle und Lizenz mitgeben.
- **Bilder (v29):** Der Import lädt pro Rezept das Hauptbild der Wikibooks-Seite nach `data/library/images/`, aber nur, wenn eine freie Lizenz erkennbar ist. Autor, Lizenz und Dateiseite werden mitgespeichert. Beim Übernehmen wird das Bild wie ein eigenes Foto verkleinert und im Rezept gespeichert; in der Rezeptansicht steht „Foto: Autor · Lizenz · Dateiseite“. Ersetzt oder entfernt ihr das Foto, verschwindet der Nachweis. Nur Bilder nachladen, ohne die Rezepte neu zu lesen: `python3 tools/import_wikibooks.py --add-images`. Ohne Bilder: `--no-images`.
- Pfad änderbar mit `LIBRARY_PATH`. Test: `tests/test_library.py`, `tests/e2e_library.js`.

## Automatisch aktualisieren (v25)

Ablauf: Du mergst auf `main` → GitHub führt die Tests aus → bei grün wird ein Docker-Image gebaut und
in die GitHub-Registry (`ghcr.io/xstoff0711/family-dashboard`) gelegt → der Homeserver holt es sich selbst
(alle 5 Minuten schaut `deploy/update.sh` nach, das ist eine winzige Abfrage; nur bei einem neuen Image passiert etwas).
Feature-Branches werden getestet, aber nie ausgeliefert.

Beim Einspielen: Sicherung von `./data` nach `./backups/` (die letzten 7 bleiben) → neues Image starten →
Healthcheck → bei Fehler zurück auf die alte Version samt alter Daten. Ein gescheitertes Image wird nicht
immer wieder probiert, erst ein neueres. Danach kommt eine Push-Nachricht an die Administratoren
(„Update eingespielt“ bzw. „Update fehlgeschlagen“; abschaltbar mit `DEPLOY_NOTIFY=0`). Das Protokoll eines Fehlers
liegt in `.deploy/failed.log`.

Einmal einrichten (auf dem Server, im Projektordner):

1. Diese Version (v25) wie gewohnt per Zip einspielen (`docker compose up -d --build`), damit die neue `docker-compose.yml` da ist.
2. Auf GitHub: nach dem ersten erfolgreichen Lauf von **Actions → Tests und Image** unter dem Repo bei
   **Packages → family-dashboard → Package settings → Change visibility** auf *Public* stellen
   (neue Pakete sind zuerst privat; öffentlich, damit der Server ohne Anmeldung laden kann).
3. `sudo bash deploy/install.sh` (richtet den systemd-Timer ein).
4. Sofort prüfen: `sudo systemctl start familiendashboard-update.service`, Protokoll: `journalctl -u familiendashboard-update.service -n 50`.

Hinweise:
- Das Image enthält nur den öffentlichen Code. Daten, `.env` und der Push-Schlüssel bleiben im Ordner auf dem Server.
- Das Image ist für `amd64` (normale PCs und Mini-PCs). Bei einem Raspberry Pi wäre `linux/arm64` nötig.
- Änderungen an `docker-compose.yml` oder `.env` kommen nicht automatisch mit, nur der Code im Image. Die Datei weiterhin per Zip einspielen.
- Kosten: keine, solange das Repository öffentlich ist (Actions und Registry sind dafür kostenlos).
- Von Hand auf eine ältere Version: `DASHBOARD_IMAGE=ghcr.io/xstoff0711/family-dashboard:v24 docker compose up -d --no-build`
  (danach `sudo systemctl stop familiendashboard-update.timer`, sonst wird wieder auf die neueste gewechselt).

## Keine fremden Inhalte im Repo
Rezeptbibliothek (`data/library`), Fotos (`data/photos`), Datenbank, Sicherungen und Schlüssel liegen nur auf dem
Homeserver und sind per `.gitignore` ausgeschlossen. Bilder dürfen nur die drei App-Symbole sein. `tests/test_repo_clean.py`
läuft in jedem GitHub-Lauf und schlägt fehl, sobald Bilder, JSON-Daten, Datenbanken, Schlüssel oder große Dateien
verfolgt werden. Die Startrezepte im Code sind eigene Formulierungen.

## App-Symbol (v32)
Vier Kacheln (Haus, Teller, Häkchen, Baum) auf hellem Grund für Startbildschirm, Browser-Tab und Apple-Symbol
(`static/icon-192.png`, `icon-512.png`, `apple-touch-icon.png`). Eigene Zeichnung aus einfachen Formen, kein fremdes Material.
Die Kacheln liegen im Sicherheitsbereich (maskable): Android darf das Symbol rund oder abgerundet zuschneiden.
Die Symbol-Adressen tragen eine Versionsnummer (`?v=32`, in Manifest, `index.html`, `einrichten.html`, `sw.js`); bei jedem neuen Symbol hochzählen, damit Browser und Android-Chrome es nachladen. Auf Handys, die es schon installiert haben, kann das dauern; sicher geht es mit Entfernen und erneutem Hinzufügen (iPhone: nur so).
