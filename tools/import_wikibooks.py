#!/usr/bin/env python3
"""Liest das deutsche Wikibooks-Kochbuch (CC BY-SA) in eine Rezeptbibliothek ein.

Läuft einmalig auf dem Homeserver (nicht im Container nötig), nur Python-Standardbibliothek:

    python3 tools/import_wikibooks.py --out data/library/wikibooks.json

Der Server liest die Datei beim nächsten Aufruf der Bibliothek automatisch neu ein.
Bilder: Pro Rezept wird das Hauptbild der Seite (falls vorhanden und frei lizenziert) mit Autor und Lizenz
nach <out-Ordner>/images/ geladen. Nur Bilder nachladen (ohne die Rezepte neu zu lesen):
                                 python3 tools/import_wikibooks.py --add-images
Ohne Bilder:                     python3 tools/import_wikibooks.py --no-images
Zum Prüfen des Formats vorher:   python3 tools/import_wikibooks.py --probe 3
Zum Testen ohne Netz:            python3 tools/import_wikibooks.py --from-dir <Ordner mit .wiki-Dateien>

Höflichkeit: eine Anfrage alle 2 Sekunden, eigener User-Agent mit Projektlink, 20 Seiten pro Anfrage,
bei HTTP 429 wird gewartet (Retry-After) und neu versucht; Abbruch ist harmlos, ein neuer Start macht weiter.
Lizenz der Inhalte: Creative Commons Namensnennung – Weitergabe unter gleichen Bedingungen
(Autoren siehe Versionsgeschichte jeder Seite; der Link dorthin wird pro Rezept gespeichert).
"""
import argparse, html, json, re, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

API = "https://de.wikibooks.org/w/api.php"
WIKI = "https://de.wikibooks.org/wiki/"
CATEGORY = "Kategorie:Kochbuch/_Alle_Rezepte"
UA = "Familiendashboard-Import/1.1 (https://github.com/Xstoff0711/family-dashboard; privater, einmaliger Abruf)"
BATCH = 20
LICENSE = "CC BY-SA (Wikibooks-Autoren, siehe Versionsgeschichte)"

MAX_NAME, MAX_ING, MAX_STEPS = 120, 60, 40
MAX_IMG_BYTES = 3 * 1024 * 1024
IMG_EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}

# Zutaten, die für Keto in der Regel nicht passen (grobe Schätzung, nur als Hinweis gedacht)
CARB_WORDS = (
    "mehl", "zucker", "kartoffel", "nudel", "spaghetti", "pasta", "makkaroni", "reis", "brot", "semmel",
    "brötchen", "toast", "haferflocken", "honig", "sirup", "banane", "mais", "linsen", "kichererbsen",
    "couscous", "grieß", "stärke", "speisestärke", "maisstärke", "puddingpulver", "tortilla", "teig",
    "rosinen", "marmelade", "konfitüre", "gelee", "ahornsirup", "agavendicksaft", "cornflakes", "müsli",
    "gnocchi", "knödel", "bulgur", "polenta", "hirse", "baguette", "plätzchen", "kekse", "zwieback",
    "puderzucker", "vanillezucker", "kondensmilch", "datteln", "feigen", "ananas", "orangensaft", "apfelsaft",
)
BREAKFAST_CATS = ("frühstück", "müsli", "marmelade", "brotaufstrich")
NON_MEAL_CATS = ("getränk", "likör", "tee", "cocktail", "bowle", "punsch", "grundrezept", "gewürzmischung")


# ------------------------------------------------------------------ Text aufräumen
def strip_comments(t):
    t = re.sub(r"<!--.*?-->", "", t, flags=re.S)
    t = re.sub(r"<ref[^>]*?/>|<ref[^>]*>.*?</ref>", "", t, flags=re.S)
    t = re.sub(r"</?(nowiki|noinclude|includeonly|onlyinclude|center|small|big|div|span|font|u|s|sup|sub)[^>]*>", "", t, flags=re.I)
    return t


def strip_templates(t):
    """Entfernt {{…}} (auch verschachtelt)."""
    prev = None
    while prev != t:
        prev = t
        t = re.sub(r"\{\{[^{}]*\}\}", "", t)
    return t


def clean_inline(s):
    s = re.sub(r"\[\[(?:Datei|File|Bild|Image):[^\]]*\]\]", "", s, flags=re.I)
    s = re.sub(r"\[\[Kategorie:[^\]]*\]\]", "", s, flags=re.I)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)        # [[a|b]] -> b, [[a]] -> a
    s = re.sub(r"\[(?:https?:)?//\S+\s+([^\]]+)\]", r"\1", s)      # [url text] -> text
    s = re.sub(r"\[(?:https?:)?//\S+\]", "", s)
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = s.replace("'''", "").replace("''", "")
    s = html.unescape(s).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip(" -–:;")


def param(wikitext, name):
    m = re.search(r"\|\s*" + name + r"\s*=\s*([^|}\n]*)", wikitext, flags=re.I)
    return clean_inline(m.group(1)) if m else ""


# ------------------------------------------------------------------ Abschnitte
HEAD = re.compile(r"^(={2,6})\s*(.*?)\s*\1\s*$")


def split_sections(text):
    """Liefert [(Ebene, Titel, [Zeilen])]; Text vor der ersten Überschrift hat Ebene 0."""
    out, cur = [], [0, "", []]
    for line in text.splitlines():
        m = HEAD.match(line.strip())
        if m:
            out.append(tuple(cur))
            cur = [len(m.group(1)), clean_inline(m.group(2)), []]
        else:
            cur[2].append(line)
    out.append(tuple(cur))
    return out


def group_by_kind(sections):
    """Fasst Unterabschnitte (===) unter ihrer Hauptüberschrift (==) zusammen und ordnet sie zu."""
    ing, steps, rest = [], [], []
    mode, base = None, 0
    for level, title, lines in sections:
        low = title.lower()
        if level and re.search(r"zutat", low):
            mode, base = "ing", level
        elif level and re.search(r"zubereit|anleitung|herstell|durchführ|ablauf|so geht", low):
            mode, base = "steps", level
        elif level and mode and level <= base:
            mode = None
        target = {"ing": ing, "steps": steps}.get(mode, rest)
        if level and mode and level > base:
            # Unterüberschrift (z. B. „Teig“, „Füllung“): bei Zutaten als Gruppe merken, nicht als Zutat
            target.append("@@GRUPPE " + title)
        target.extend(lines)
    return ing, steps, rest


# ------------------------------------------------------------------ Zutaten
def table_rows(lines):
    """Zutaten in Wikitabellen: Zeilen zu 'Menge Zutat' zusammenfügen."""
    rows, cur = [], []

    def flush():
        nonlocal cur
        attr = re.compile(r"^\s*(?:style|class|align|valign|width|colspan|rowspan|bgcolor)\b[^|\[]*\|(?!\|)\s*", re.I)
        cells = [clean_inline(attr.sub("", c)) for c in cur]
        cells = [c for c in cells if c]
        if cells:
            rows.append(" ".join(cells))
        cur = []

    for raw in lines:
        s = raw.strip()
        if s.startswith("{|") or s.startswith("|}"):
            flush(); continue
        if s.startswith("|-"):
            flush(); continue
        if s.startswith("!"):
            cur = []; continue                      # Kopfzeile
        if s.startswith("|"):
            body = s[1:]
            if "||" in body:
                cur.extend(body.split("||"))
            else:
                cur.append(body)
            continue
        # Fortsetzungszeile einer Zelle
        if cur and s:
            cur[-1] += " " + s
    flush()
    return rows


def parse_ingredients(lines):
    items, tbl, in_tbl = [], [], False
    for raw in lines:
        s = raw.strip()
        if s.startswith("@@GRUPPE"):
            continue
        if s.startswith("{|"):
            in_tbl = True
        if in_tbl:
            tbl.append(raw)
            if s.startswith("|}"):
                in_tbl = False
                items.extend(table_rows(tbl)); tbl = []
            continue
        if re.match(r"^[*:#;]+\s*", s):
            t = clean_inline(strip_templates(re.sub(r"^[*:#;]+\s*", "", s)))
            if t:
                items.append(t)
    if tbl:
        items.extend(table_rows(tbl))
    # Zeilen, die nur eine Zwischenüberschrift sind (endet auf ':' und keine Menge), nicht als Zutat führen
    out = []
    for i in items:
        if i.lower() in ("zutaten", "menge zutat", "menge zutaten", "für den teig", "für die füllung"):
            continue
        out.append(i[:160])
    return out


# ------------------------------------------------------------------ Zubereitung
def parse_steps(lines):
    numbered, plain = [], []
    for raw in lines:
        s = raw.strip()
        if not s or s.startswith("@@GRUPPE"):
            continue
        if s.startswith(("{|", "|", "!", "{{", "__")) or re.match(r"^\[\[Kategorie", s, flags=re.I):
            continue
        if s.startswith("#"):
            t = clean_inline(strip_templates(re.sub(r"^[#*:]+\s*", "", s)))
            if t:
                numbered.append(t)
        elif s.startswith(("*", ":")):
            t = clean_inline(strip_templates(re.sub(r"^[*:]+\s*", "", s)))
            if t:
                plain.append(t)
        else:
            t = clean_inline(strip_templates(s))
            if t:
                plain.append(t)
    return numbered or plain


# ------------------------------------------------------------------ Einschätzung
def estimate_keto(ing):
    text = " ".join(ing).lower()
    return not any(w in text for w in CARB_WORDS)


def categories(wikitext):
    cats = []
    for m in re.finditer(r"\[\[Kategorie:([^\]|]+)", wikitext, flags=re.I):
        c = clean_inline(m.group(1)).replace("Kochbuch/ ", "").replace("Kochbuch/", "").strip()
        if c and c.lower() not in ("rezepte", "alle rezepte") and c not in cats:
            cats.append(c)
    return cats


def parse_recipe(title, wikitext):
    """Wikitext einer Rezeptseite -> Rezept-Dict oder None (keine brauchbaren Zutaten)."""
    raw = strip_comments(wikitext or "")
    sections = split_sections(raw)
    ing_lines, step_lines, rest = group_by_kind(sections)
    ing = parse_ingredients(strip_templates_keep_tables(ing_lines))
    steps = parse_steps(strip_templates_keep_tables(step_lines))
    if not ing:
        return None
    name = clean_inline(re.sub(r"^Kochbuch/\s*", "", title))
    cats = categories(raw)
    lowcats = " ".join(cats).lower()
    veg = param(raw, "Vegetarisch").lower()
    meal = "breakfast" if any(w in lowcats for w in BREAKFAST_CATS) else "main"
    return {
        "name": name[:MAX_NAME],
        "ing": ing[:MAX_ING],
        "steps": [s[:600] for s in steps[:MAX_STEPS]],
        "cats": cats[:6],
        "veg": veg.startswith("ja"),
        "portions": param(raw, "Portionen")[:40],
        "time": param(raw, "Zubereitungszeit")[:40],
        "level": param(raw, "Schwierigkeitsgrad")[:30],
        "keto": estimate_keto(ing),
        "meal": meal,
        "nonmeal": any(w in lowcats for w in NON_MEAL_CATS),
    }


def strip_templates_keep_tables(lines):
    """Vorlagen {{…}} entfernen, aber Tabellenzeilen ('{|', '|}') nicht anfassen."""
    out = []
    for l in lines:
        if l.lstrip().startswith(("{|", "|}", "|", "!")):
            out.append(l)
        else:
            out.append(strip_templates(l))
    return out


# ------------------------------------------------------------------ Abruf
def api_get(params, retries=8):
    """Ruft die API ab; bei 429/503 wird so lange gewartet, wie der Server verlangt (sonst steigend)."""
    url = API + "?" + urllib.parse.urlencode({**params, "maxlag": "5"})
    last = None
    for i in range(retries):
        wait = 5 * 2 ** i
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.loads(r.read().decode("utf-8"))
            if isinstance(d, dict) and d.get("error", {}).get("code") == "maxlag":   # Wikimedia ist ausgelastet
                last = "maxlag"
                time.sleep(wait)
                continue
            return d
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 503):
                ra = e.headers.get("Retry-After", "") if e.headers else ""
                wait = max(wait, int(ra) + 1) if ra.isdigit() else wait
                print(f"  Wikimedia bremst (HTTP {e.code}), warte {min(wait, 300)} s …", file=sys.stderr)
            elif 400 <= e.code < 500:
                break
            time.sleep(min(wait, 300))
        except Exception as e:  # Netz/JSON
            last = e
            time.sleep(min(wait, 60))
    raise SystemExit(f"Abruf fehlgeschlagen: {last!r}\nNochmal starten: bereits geladene Seiten sind gemerkt und werden nicht erneut abgerufen.")


def list_titles(delay):
    titles, cont = [], {}
    while True:
        d = api_get({"action": "query", "list": "categorymembers", "cmtitle": CATEGORY.replace("_", " "),
                     "cmlimit": "500", "cmnamespace": "0", "format": "json", "formatversion": "2", **cont})
        titles += [m["title"] for m in d["query"]["categorymembers"]]
        if "continue" not in d:
            return titles
        cont = d["continue"]
        time.sleep(delay)


def fetch_pages(titles, delay, cache_path=None):
    """Liefert (pageid, Titel, Wikitext); geladene Seiten werden laufend in cache_path gemerkt (Wiederaufnahme)."""
    cache = {}
    if cache_path and Path(cache_path).exists():
        try:
            cache = json.loads(Path(cache_path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
    todo = [t for t in titles if t not in cache]
    if cache:
        print(f"  {len(titles) - len(todo)} Seiten aus dem Zwischenspeicher, {len(todo)} fehlen noch", file=sys.stderr)
    for i in range(0, len(todo), BATCH):
        chunk = todo[i:i + BATCH]
        d = api_get({"action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main",
                     "titles": "|".join(chunk), "format": "json", "formatversion": "2"})
        for p in d["query"]["pages"]:
            revs = p.get("revisions") or []
            if revs:
                cache[p["title"]] = [p["pageid"], revs[0]["slots"]["main"]["content"]]
        if cache_path:
            tmp = Path(str(cache_path) + ".tmp")
            tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
            tmp.replace(cache_path)
        print(f"  {min(i + BATCH, len(todo))}/{len(todo)} geladen", file=sys.stderr)
        time.sleep(delay)
    for t in titles:
        if t in cache:
            yield cache[t][0], t, cache[t][1]


def http_bytes(url, retries=6):
    """Lädt eine Datei (Bild); bei 429/503 wird gewartet wie bei der API."""
    last = None
    for i in range(retries):
        wait = 5 * 2 ** i
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read(MAX_IMG_BYTES + 1)
            return data if len(data) <= MAX_IMG_BYTES else None
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 503):
                ra = e.headers.get("Retry-After", "") if e.headers else ""
                wait = max(wait, int(ra) + 1) if ra.isdigit() else wait
                print(f"  Wikimedia bremst (HTTP {e.code}), warte {min(wait, 300)} s …", file=sys.stderr)
            elif 400 <= e.code < 500:
                return None
            time.sleep(min(wait, 300))
        except Exception as e:
            last = e
            time.sleep(min(wait, 60))
    print(f"  Bild nicht ladbar: {last!r}", file=sys.stderr)
    return None


def looks_like(data, mime):
    return (mime == "image/jpeg" and data[:3] == b"\xff\xd8\xff") or (mime == "image/png" and data[:8] == b"\x89PNG\r\n\x1a\n") \
        or (mime == "image/webp" and data[:4] == b"RIFF" and data[8:12] == b"WEBP")


def meta_text(ext, key, limit=140):
    v = (ext.get(key) or {}).get("value", "")
    return clean_inline(re.sub(r"<[^>]+>", " ", str(v)))[:limit]


def title_of(item):
    m = re.search(r"/wiki/(.+)$", item.get("src", ""))
    return urllib.parse.unquote(m.group(1)).replace("_", " ") if m else ""


def add_images(items, img_dir, delay):
    """Ergänzt jedes Rezept mit Hauptbild um img (Dateiname) und imgby (Autor, Lizenz, Dateiseite)."""
    img_dir.mkdir(parents=True, exist_ok=True)
    titles = [title_of(x) for x in items]
    byname, thumbs = {}, {}
    for i in range(0, len(titles), BATCH):
        chunk = [t for t in titles[i:i + BATCH] if t]
        d = api_get({"action": "query", "prop": "pageimages", "piprop": "name|thumbnail", "pithumbsize": "800",
                     "titles": "|".join(chunk), "format": "json", "formatversion": "2"})
        for p in d.get("query", {}).get("pages", []):
            if p.get("pageimage") and p.get("thumbnail", {}).get("source"):
                thumbs[p["title"]] = (p["pageimage"], p["thumbnail"]["source"])
        time.sleep(delay)
    for x in items:
        x.pop("img", None); x.pop("imgby", None)
    files = sorted({f for f, _ in thumbs.values()})
    info = {}
    for i in range(0, len(files), BATCH):
        chunk = files[i:i + BATCH]
        d = api_get({"action": "query", "prop": "imageinfo", "iiprop": "url|mime|extmetadata",
                     "iiextmetadatafilter": "Artist|LicenseShortName|LicenseUrl", "format": "json", "formatversion": "2",
                     "titles": "|".join("File:" + f for f in chunk)})
        for p in d.get("query", {}).get("pages", []):
            ii = (p.get("imageinfo") or [None])[0]
            if ii:
                info[p["title"].split(":", 1)[-1].replace("_", " ")] = ii
        time.sleep(delay)
    got = skipped_license = failed = 0
    for x, t in zip(items, titles):
        if t not in thumbs:
            continue
        fname, url = thumbs[t]
        ii = info.get(fname.replace("_", " "))
        mime = (ii or {}).get("mime", "")
        ext = (ii or {}).get("extmetadata", {})
        lic = meta_text(ext, "LicenseShortName", 60)
        if not ii or mime not in IMG_EXT or not lic:       # ohne erkennbare freie Lizenz kein Bild
            skipped_license += 1
            continue
        path = img_dir / f"{x['id']}.{IMG_EXT[mime]}"
        if not (path.exists() and path.stat().st_size > 0):
            data = http_bytes(url)
            if not data or not looks_like(data, mime):
                failed += 1
                continue
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(path)
            time.sleep(delay)
        x["img"] = path.name
        x["imgby"] = {"author": meta_text(ext, "Artist") or "Wikibooks-Autoren", "license": lic,
                      "license_url": meta_text(ext, "LicenseUrl", 200), "page": ii.get("descriptionurl", "")}
        got += 1
    return got, skipped_license, failed


def page_url(title):
    return WIKI + urllib.parse.quote(title.replace(" ", "_"), safe="/_:()")


def build_library(pages):
    items, skipped = [], []
    for pid, title, text in pages:
        rec = parse_recipe(title, text)
        if not rec:
            skipped.append(title)
            continue
        rec["id"] = f"wb{pid}"
        rec["src"] = page_url(title)
        rec["history"] = page_url(title) + "?action=history"
        items.append(rec)
    items.sort(key=lambda r: r["name"].lower())
    return items, skipped


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="data/library/wikibooks.json")
    ap.add_argument("--probe", type=int, default=0, help="nur N Rezepte laden und Rohtext + Ergebnis zeigen")
    ap.add_argument("--no-images", action="store_true", help="keine Bilder laden")
    ap.add_argument("--add-images", action="store_true", help="nur Bilder zur vorhandenen Bibliotheksdatei laden")
    ap.add_argument("--from-dir", help="statt Abruf: Ordner mit <Titel>.wiki-Dateien lesen (Test)")
    ap.add_argument("--delay", type=float, default=2.0, help="Pause zwischen Anfragen in Sekunden")
    a = ap.parse_args()

    if a.add_images:
        out = Path(a.out)
        data = json.loads(out.read_text(encoding="utf-8"))
        got, skl, failed = add_images(data["items"], out.parent / "images", a.delay)
        tmp = out.with_suffix(".tmp"); tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8"); tmp.replace(out)
        print(f"{got} von {len(data['items'])} Rezepten haben jetzt ein Bild (ohne freie Lizenz übersprungen: {skl}, nicht ladbar: {failed})")
        return

    if a.from_dir:
        pages = [(i + 1, p.stem.replace("__", "/ "), p.read_text(encoding="utf-8")) for i, p in enumerate(sorted(Path(a.from_dir).glob("*.wiki")))]
    else:
        titles = list_titles(a.delay)
        print(f"{len(titles)} Seiten in der Kategorie", file=sys.stderr)
        if a.probe:
            titles = titles[:a.probe]
        cache = None if a.probe else Path(a.out).with_name(".wikibooks-zwischenspeicher.json")
        if cache:
            cache.parent.mkdir(parents=True, exist_ok=True)
        pages = list(fetch_pages(titles, a.delay, cache))

    if a.probe:
        for pid, title, text in pages:
            print("=" * 70, f"\n{title}  (id {pid})\n" + "-" * 70)
            print(text[:2500])
            print("-" * 70, "\nERGEBNIS:")
            print(json.dumps(parse_recipe(title, text), ensure_ascii=False, indent=1))
        return

    items, skipped = build_library(pages)
    n = len(items)
    img_info = ""
    if not a.no_images and not a.from_dir:
        got, skl, failed = add_images(items, Path(a.out).parent / "images", a.delay)
        img_info = f"; mit Bild: {got} (ohne freie Lizenz übersprungen: {skl}, nicht ladbar: {failed})"
    no_steps = sum(1 for r in items if not r["steps"])
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps({
        "source": "Wikibooks Kochbuch (de.wikibooks.org)", "license": LICENSE,
        "fetched": time.strftime("%Y-%m-%d"), "count": n, "items": items,
    }, ensure_ascii=False), encoding="utf-8")
    tmp.replace(out)
    cache_file = out.with_name(".wikibooks-zwischenspeicher.json")
    if cache_file.exists():
        cache_file.unlink()
    print(f"{n} Rezepte gespeichert in {out}  (ohne Zubereitung: {no_steps}; übersprungen ohne Zutaten: {len(skipped)}{img_info})")
    if skipped:
        print("Übersprungen (Auszug):", ", ".join(skipped[:10]))
    if n < 50:
        print("WARNUNG: auffällig wenige Rezepte. Mit --probe 3 das Format prüfen.", file=sys.stderr)


if __name__ == "__main__":
    main()
