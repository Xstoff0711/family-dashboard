// Oberflächentest: Rezepte-Seite mit EINER Liste (eigene Rezepte + Bibliothek) im Headless-Browser.
// Aufruf: BASE=http://127.0.0.1:18193 CODE=<Einrichtungscode> OUT=/tmp/shots node tests/e2e_library.js
// Erwartet eine Testbibliothek mit: Apfelkuchen (Kuchen), Wikibooks-Zucchinipfanne (mit Foto), Glühwein (Getränke).
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright');
const BASE = process.env.BASE, CODE = process.env.CODE, OUT = process.env.OUT || '/tmp/shots';
require('fs').mkdirSync(OUT, { recursive: true });
let fails = 0;
const ok = (n, c, x = '') => { console.log((c ? '  ok    ' : '  FEHLER ') + n + (!c && x ? `  [${x}]` : '')); if (!c) fails++; };
const LIBROW = '#rl .row:has(.chip:text-is("📚 Bibliothek"))';

(async () => {
  const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', args: ['--no-sandbox'] });
  const ctx = await browser.newContext({ viewport: { width: 420, height: 860 }, locale: 'de-DE' });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', e => errors.push(e.message));
  p.on('console', m => { if (m.type() === 'error' && !/401|403|404|409/.test(m.text())) errors.push(m.text()); });
  const rows = n => p.waitForFunction(k => document.querySelectorAll('#rl .row').length === k, n);
  const libRows = n => p.waitForFunction(k => [...document.querySelectorAll('#rl .row')].filter(r => r.innerText.includes('📚 Bibliothek')).length === k, n);

  await p.goto(BASE);
  await p.waitForSelector('#authform');
  await p.fill('#code', CODE); await p.fill('#family_name', 'Familie Test'); await p.fill('#name', 'Anna');
  await p.fill('#email', 'anna@example.de'); await p.fill('#password', 'passwort-12345'); await p.fill('#password2', 'passwort-12345');
  await p.click('#authform button[type=submit]');
  await p.waitForSelector('#auth', { state: 'hidden' });
  await p.waitForSelector('nav button');
  await p.click('#nav button:nth-child(2)');
  await p.click('text=📖 Rezepte');
  await p.waitForSelector('select[data-in=rfscope]');

  // --- eine Liste
  ok('Kein eigener Bibliotheks-Knopf mehr', await p.locator('button:text-is("📚 Bibliothek")').count() === 0);
  const own = await p.evaluate(() => S.recipes.length);
  await rows(own + 2);
  ok('Eine Liste: eigene + 2 Bibliotheksrezepte (Getränk ausgeblendet)', await p.locator('#rl .row').count() === own + 2);
  ok('Eigene Rezepte stehen oben', !(await p.locator('#rl .row').first().innerText()).includes('📚'));
  ok('Zähler nennt beides', (await p.locator('#rl').innerText()).includes(`${own} von ${own} eigenen · 2 aus der Bibliothek`));
  ok('Bibliotheksrezept mit Foto hat Miniatur, ohne Foto den Teller', await p.locator(LIBROW + ' img.thumb').count() === 1 && await p.locator(LIBROW + ' .thumb.ph').count() === 1);
  await p.locator(LIBROW).first().scrollIntoViewIfNeeded();
  ok('Miniatur wird wirklich geladen', await p.waitForFunction(() => { const i = document.querySelector('#rl .row img.thumb[src^="api/library"]'); return i && i.complete && i.naturalWidth > 0; }).then(() => true));
  await p.screenshot({ path: `${OUT}/lib-1-liste.png` });

  // --- Suche und Zutaten gelten für beides
  await p.fill('#rfq', 'zucchinipfanne');
  await rows(1);
  ok('Namenssuche findet das Bibliotheksrezept', (await p.locator('#rl').innerText()).includes('Wikibooks-Zucchinipfanne'));
  await p.fill('#rfq', 'zucchini');
  await p.waitForFunction(() => document.querySelectorAll('#rl .row').length >= 2);
  ok('Suche findet eigene UND Bibliotheksrezepte gemeinsam', await p.locator(LIBROW).count() === 1 && await p.locator('#rl .row').count() >= 2);
  await p.fill('#rfq', '');
  await p.fill('#rfi', 'mehl');
  await p.waitForFunction(() => [...document.querySelectorAll('#rl .row')].some(r => r.innerText.includes('Apfelkuchen')));
  ok('Zutatensuche findet Apfelkuchen aus der Bibliothek', await p.locator(LIBROW + ':has-text("Apfelkuchen")').count() === 1);
  await p.fill('#rfi', '');
  await rows(own + 2);

  // --- Quelle: nur Bibliothek / nur unsere
  await p.selectOption('select[data-in=rfscope]', 'lib');
  await rows(2);
  ok('„Nur Bibliothek“: nur Bibliotheksrezepte', await p.locator('#rl .row').count() === 2 && await p.locator(LIBROW).count() === 2);
  await p.waitForSelector('select[data-in=rfcat]');
  await p.selectOption('select[data-in=rfcat]', 'Getränke');
  await rows(1);
  ok('Art „Getränke“ zeigt das Getränk', (await p.locator('#rl').innerText()).includes('Glühwein'));
  await p.selectOption('select[data-in=rfcat]', 'Kuchen');
  await rows(1);
  ok('Art „Kuchen“', (await p.locator('#rl').innerText()).includes('Apfelkuchen'));
  await p.selectOption('select[data-in=rfcat]', '');
  await p.click('button:text-is("🌱 Vegetarisch")');
  await rows(1);
  ok('Vegetarisch-Filter', (await p.locator('#rl').innerText()).includes('Apfelkuchen'));
  await p.selectOption('select[data-in=rfscope]', 'own');
  await rows(own);
  ok('„Nur unsere“: keine Bibliotheksrezepte, Art-Auswahl weg', await p.locator(LIBROW).count() === 0 && await p.locator('select[data-in=rfcat]').count() === 0);
  await p.selectOption('select[data-in=rfscope]', 'all');
  await rows(own + 2);

  // --- Filter, die es nur bei eigenen Rezepten gibt
  await p.click('button:text-is("👶 Kindgerecht")');
  await p.waitForFunction(() => !document.querySelector('#rl').innerText.includes('📚 Bibliothek'));
  ok('Kindgerecht blendet die Bibliothek aus (mit Hinweis)', (await p.locator('#rl').innerText()).includes('Bibliothek ausgeblendet'));
  await p.click('button:text-is("👶 Kindgerecht")');
  await rows(own + 2);

  // --- Vorschau
  await p.locator(LIBROW + ':has-text("Wikibooks-Zucchinipfanne") .grow').click();
  await p.waitForSelector('.sheet img.hero');
  const sheet = () => p.locator('.sheet').innerText();
  ok('Vorschau: Foto, Nachweis, Zutaten, Zubereitung', (await sheet()).includes('Foto: Max Muster · CC BY-SA 4.0') && (await sheet()).includes('500 g Hack') && (await sheet()).includes('Braten.'));
  ok('Vorschau: Quelle als Link', (await p.locator('.sheet a.srcline').getAttribute('href')).startsWith('https://de.wikibooks.org/wiki/'));
  await p.screenshot({ path: `${OUT}/lib-2-vorschau.png` });

  // --- Übernehmen aus der Vorschau
  await p.click('.sheet button:text-is("＋ In unsere Rezepte")');
  await p.waitForSelector('#rn');
  ok('Dialog: Name, Foto-Vorschau, Nachweis', (await p.inputValue('#rn')) === 'Wikibooks-Zucchinipfanne' && await p.locator('.sheet img.hero').count() === 1 && (await sheet()).includes('Foto: Max Muster'));
  ok('Dialog: Keto vorbelegt, Kind nicht, Quelle als Link', await p.isChecked('#rk') && !(await p.isChecked('#rc')) && await p.locator('#rsrc').count() === 0 && await p.locator('.sheet a.srcline').count() === 1);
  await p.click('.sheet button:text-is("Abbrechen")');
  await p.waitForSelector('.sheet img.hero');
  ok('Abbrechen führt zurück in die Vorschau', (await sheet()).includes('＋ In unsere Rezepte'));
  await p.click('.sheet button:text-is("＋ In unsere Rezepte")');
  await p.waitForSelector('#rn');
  await p.click('.sheet button:text-is("Speichern")');
  await p.waitForFunction(() => !document.querySelector('.sheet'));
  await rows(own + 2);                                  // 1 eigenes dazu, 1 Bibliotheksrezept weniger
  ok('Nach dem Speichern: Rezept ist jetzt eigenes Rezept, nicht mehr in der Bibliothek', await p.locator(LIBROW + ':has-text("Wikibooks-Zucchinipfanne")').count() === 0 && (await p.evaluate(() => S.recipes.length)) === own + 1);
  ok('Zähler stimmt', (await p.locator('#rl').innerText()).includes(`${own + 1} von ${own + 1} eigenen · 1 aus der Bibliothek`));
  const mine = p.locator('#rl .row:not(:has(.chip:text-is("📚 Bibliothek"))):has(a.srcbtn[href*="wikibooks"])');
  ok('Eigene Zeile hat das übernommene Foto', await mine.locator('img.thumb[src*="photos/"]').count() === 1);
  await mine.locator('.grow').click();
  await p.waitForSelector('.sheet img.hero');
  ok('Ansicht: Foto und Nachweis', (await sheet()).includes('Foto: Max Muster · CC BY-SA 4.0'));
  await p.mouse.click(5, 5);
  await p.waitForFunction(() => !document.querySelector('.sheet'));

  // --- Direkt übernehmen aus der Liste: Abbrechen führt zurück zur Liste
  await p.locator(LIBROW + ':has-text("Apfelkuchen") button[data-a=libPick]').click();
  await p.waitForSelector('#rn');
  ok('Direkt übernehmen: Dialog ohne Foto', (await p.inputValue('#rn')) === 'Apfelkuchen' && await p.locator('.sheet img.hero').count() === 0);
  await p.click('.sheet button:text-is("Abbrechen")');
  await p.waitForFunction(() => !document.querySelector('.sheet'));
  ok('Abbrechen: zurück in der Liste', await p.locator('#rfq').count() === 1);
  await p.screenshot({ path: `${OUT}/lib-3-liste-danach.png` });

  ok('Keine Browser-Fehler', errors.length === 0, errors.join(' | '));
  await browser.close();
  console.log(fails ? `FEHLER: ${fails}` : 'Alles in Ordnung.');
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
