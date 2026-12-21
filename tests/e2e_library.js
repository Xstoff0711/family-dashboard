// Oberflächentest der Rezeptbibliothek im Headless-Browser.
// Aufruf: BASE=http://127.0.0.1:18193 CODE=<Einrichtungscode> OUT=/tmp/shots node tests/e2e_library.js
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright');
const BASE = process.env.BASE, CODE = process.env.CODE, OUT = process.env.OUT || '/tmp/shots';
require('fs').mkdirSync(OUT, { recursive: true });
let fails = 0;
const ok = (n, c, x = '') => { console.log((c ? '  ok    ' : '  FEHLER ') + n + (!c && x ? `  [${x}]` : '')); if (!c) fails++; };

(async () => {
  const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', args: ['--no-sandbox'] });
  const ctx = await browser.newContext({ viewport: { width: 420, height: 860 }, locale: 'de-DE' });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', e => errors.push(e.message));
  p.on('console', m => { if (m.type() === 'error' && !/401|403|404|409/.test(m.text())) errors.push(m.text()); });
  await p.goto(BASE);
  await p.waitForSelector('#authform');
  await p.fill('#code', CODE); await p.fill('#family_name', 'Familie Test'); await p.fill('#name', 'Anna');
  await p.fill('#email', 'anna@example.de'); await p.fill('#password', 'passwort-12345'); await p.fill('#password2', 'passwort-12345');
  await p.click('#authform button[type=submit]');
  await p.waitForSelector('#auth', { state: 'hidden' });
  await p.waitForSelector('nav button');

  // Rezepte-Tab öffnen (über „📖 Rezepte“ im Essen-Tab)
  await p.click('#nav button:nth-child(2)');
  await p.click('text=📖 Rezepte');
  const before = await p.locator('#rl .row').count();
  ok('Rezepte-Tab zeigt „📚 Bibliothek“', await p.locator('text=📚 Bibliothek').count() === 1);

  await p.click('text=📚 Bibliothek');
  await p.waitForSelector('#ll .pickrow');
  ok('Bibliothek zeigt Rezepte und Anzahl', (await p.locator('#ll').innerText()).includes('3 Rezepte'));
  await p.screenshot({ path: `${OUT}/lib-1-liste.png` });

  ok('Liste: Miniatur nur beim Rezept mit Bild', await p.locator('#ll img.thumb').count() === 1);
  ok('Liste: Miniatur wird wirklich geladen', await p.evaluate(() => { const i = document.querySelector('#ll img.thumb'); return i && i.complete && i.naturalWidth > 0; }) || await p.waitForFunction(() => { const i = document.querySelector('#ll img.thumb'); return i && i.complete && i.naturalWidth > 0; }).then(() => true));
  // Suche (entprellt)
  await p.fill('#libq', 'zucchini');
  await p.waitForFunction(() => document.querySelectorAll('#ll .pickrow').length === 1);
  ok('Suche findet Hack-Zucchini-Pfanne', (await p.locator('#ll').innerText()).includes('Hack-Zucchini-Pfanne'));
  ok('Keto-Hinweis als „evtl. keto“ (nicht fest)', (await p.locator('#ll').innerText()).includes('evtl. keto'));

  // Art-Auswahl
  await p.fill('#libq', '');
  await p.waitForFunction(() => document.querySelectorAll('#ll .pickrow').length === 3);
  await p.selectOption('select[data-in=libcat]', 'Kuchen');
  await p.waitForFunction(() => document.querySelectorAll('#ll .pickrow').length === 1);
  ok('Art-Filter „Kuchen“', (await p.locator('#ll').innerText()).includes('Apfelkuchen'));
  await p.selectOption('select[data-in=libcat]', '');
  await p.waitForFunction(() => document.querySelectorAll('#ll .pickrow').length === 3);

  // Rezept übernehmen: Dialog mit vorbefüllten Feldern
  await p.fill('#libq', 'zucchini');
  await p.waitForFunction(() => document.querySelectorAll('#ll .pickrow').length === 1);
  await p.click('#ll .pickmain');
  await p.waitForSelector('#rn');
  ok('Dialog: Bibliotheksfoto als Vorschau da', await p.locator('.sheet img.hero').count() === 1 && (await p.locator('.sheet img.hero').getAttribute('src')).startsWith('data:image/jpeg'));
  ok('Dialog: Fotonachweis mit Autor, Lizenz und Dateiseite', (await p.locator('.sheet').innerText()).includes('Foto: Max Muster · CC BY-SA 4.0') && await p.locator('.sheet a:text-is("Dateiseite")').count() === 1);
  ok('Dialog: Name übernommen', (await p.inputValue('#rn')) === 'Hack-Zucchini-Pfanne');
  ok('Dialog: Keto-Haken vorbelegt (Schätzung)', await p.isChecked('#rk'));
  ok('Dialog: Kind-Haken nicht gesetzt', !(await p.isChecked('#rc')));
  ok('Dialog: Zutaten und Zubereitung', (await p.inputValue('#ri')).includes('2 Zucchini') && (await p.inputValue('#rs')).includes('Braten.'));
  ok('Dialog: Quelle ist ein anklickbarer Link (kein Textfeld)', await p.locator('#rsrc').count() === 0 && (await p.locator('.sheet a.srcline').getAttribute('href')).startsWith('https://de.wikibooks.org/wiki/'));
  ok('Dialog: Link öffnet in neuem Tab', (await p.locator('.sheet a.srcline').getAttribute('target')) === '_blank' && (await p.locator('.sheet a.srcline').innerText()).includes('de.wikibooks.org'));
  await p.fill('#rn', 'Hack-Zucchini-Pfanne (meine)');
  await p.click('.sheet button:text-is("Ändern")');
  await p.waitForSelector('#rsrc');
  ok('„Ändern“ zeigt das Textfeld mit dem Link, Eingaben bleiben', (await p.inputValue('#rsrc')).startsWith('https://de.wikibooks.org/wiki/') && (await p.inputValue('#rn')) === 'Hack-Zucchini-Pfanne (meine)');
  await p.fill('#rn', 'Hack-Zucchini-Pfanne');
  ok('Dialog: Hinweis auf Wikibooks und Lizenz', (await p.locator('.sheet').innerText()).includes('CC BY-SA'));
  await p.screenshot({ path: `${OUT}/lib-2-dialog.png` });

  // Abbrechen führt zurück in die Bibliothek (Suche bleibt)
  await p.click('.sheet button:text-is("Abbrechen")');
  await p.waitForSelector('#libq');
  ok('Abbrechen: zurück in der Bibliothek mit Suchtext', (await p.inputValue('#libq')) === 'zucchini');

  // Speichern
  await p.click('#ll .pickmain');
  await p.waitForSelector('#rn');
  await p.click('.sheet button:text-is("Speichern")');
  await p.waitForSelector('#libq');
  ok('Nach Speichern: „✓ schon da“', (await p.locator('#ll').innerText()).includes('schon da'));
  await p.click('.sheet button:text-is("Schließen")');
  await p.waitForSelector('#rl');
  await p.click('#rl .row:has(a.srcbtn[href*="wikibooks"]) .link');
  await p.waitForSelector('.sheet img.hero');
  ok('Rezeptansicht: Foto da (vom Server geladen)', await p.evaluate(() => new Promise(r => { const i = document.querySelector('.sheet img.hero'); const f = () => r(i.naturalWidth > 0); i.complete ? f() : i.addEventListener('load', f); })));
  ok('Rezeptansicht: Fotonachweis sichtbar', (await p.locator('.sheet').innerText()).includes('Foto: Max Muster · CC BY-SA 4.0'));
  await p.screenshot({ path: `${OUT}/lib-4-ansicht.png` });
  await p.mouse.click(5, 5);
  await p.waitForFunction(() => !document.querySelector('.sheet'));
  ok('Rezept ist jetzt in der Rezeptliste', await p.locator('#rl .row').count() === before + 1);
  await p.screenshot({ path: `${OUT}/lib-3-liste-danach.png` });

  ok('Keine Browser-Fehler', errors.length === 0, errors.join(' | '));
  await browser.close();
  console.log(fails ? `FEHLER: ${fails}` : 'Alles in Ordnung.');
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
