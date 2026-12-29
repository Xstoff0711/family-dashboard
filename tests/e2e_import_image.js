// Oberflächentest: Link-Import übernimmt das Foto der Seite, klein umgerechnet.
// Aufruf: BASE=... CODE=... WEB=<Basis der Testseite> OUT=/tmp/shots node tests/e2e_import_image.js
// Die Testseite WEB/rezept enthält ein Rezept mit großem Foto (WEB/gross.jpg), WEB/ohnefoto ein Rezept ohne Foto.
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright');
const BASE = process.env.BASE, CODE = process.env.CODE, WEB = process.env.WEB, OUT = process.env.OUT || '/tmp/shots';
require('fs').mkdirSync(OUT, { recursive: true });
let fails = 0;
const ok = (n, c, x = '') => { console.log((c ? '  ok    ' : '  FEHLER ') + n + (!c && x ? `  [${x}]` : '')); if (!c) fails++; };
(async () => {
  const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', args: ['--no-sandbox'] });
  const p = await (await browser.newContext({ viewport: { width: 420, height: 860 }, locale: 'de-DE' })).newPage();
  const errors = [];
  p.on('pageerror', e => errors.push(e.message));
  await p.goto(BASE); await p.waitForSelector('#authform');
  await p.fill('#code', CODE); await p.fill('#family_name', 'Familie Test'); await p.fill('#name', 'Anna');
  await p.fill('#email', 'anna@example.de'); await p.fill('#password', 'passwort-12345'); await p.fill('#password2', 'passwort-12345');
  await p.click('#authform button[type=submit]'); await p.waitForSelector('#auth', { state: 'hidden' });
  await p.waitForSelector('nav button'); await p.click('#nav button:nth-child(2)'); await p.click('text=📖 Rezepte');
  await p.waitForSelector('[data-a=linkImp]');

  await p.click('[data-a=linkImp]'); await p.fill('#urlin', WEB + '/rezept'); await p.click('[data-a=doLinkImp]');
  await p.waitForSelector('img.hero', { timeout: 15000 });
  ok('Foto erscheint im Rezept-Dialog', true);
  const info = await p.evaluate(() => ({ d: ui.modal.photoData, w: 0 }));
  const bytes = Buffer.from(info.d, 'base64').length;
  ok('Foto ist JPEG', Buffer.from(info.d, 'base64').slice(0, 3).equals(Buffer.from([0xff, 0xd8, 0xff])));
  ok(`Foto klein (${Math.round(bytes / 1024)} KB, Original groß)`, bytes < 150 * 1024, bytes);
  const dim = await p.evaluate(async () => { const im = new Image(); im.src = 'data:image/jpeg;base64,' + ui.modal.photoData; await im.decode(); return [im.width, im.height]; });
  ok(`Größe höchstens 800 px (${dim})`, Math.max(...dim) <= 800 && Math.max(...dim) >= 700, dim);
  await p.screenshot({ path: OUT + '/import-foto.png' });
  await p.click('button:text-is("Speichern")');
  await p.waitForSelector('.modal, .sheet', { state: 'detached', timeout: 15000 }).catch(() => {});
  await p.waitForFunction(() => S.recipes.some(r => r.name === 'Bildertest' && r.photo));
  ok('Rezept mit Foto gespeichert', true);
  const r = await p.evaluate(async () => { const rec = S.recipes.find(r => r.name === 'Bildertest'); const x = await fetch('photos/' + rec.id + '.jpg'); return [x.status, (await x.blob()).size, rec.src]; });
  ok('Foto vom Server abrufbar', r[0] === 200 && r[1] < 150 * 1024, r);
  ok('Quelle gespeichert', r[2] === WEB + '/rezept', r[2]);

  await p.click('[data-a=linkImp]'); await p.fill('#urlin', WEB + '/ohnefoto'); await p.click('[data-a=doLinkImp]');
  await p.waitForFunction(() => ui.modal && ui.modal.type === 'recipe', null, { timeout: 15000 });
  ok('Rezept ohne Foto: kein Bild, Dialog öffnet trotzdem', (await p.locator('img.hero').count()) === 0 && (await p.evaluate(() => ui.modal.type)) === 'recipe');
  ok('keine Browserfehler', errors.length === 0, errors.join(' | '));
  await browser.close();
  console.log(fails ? `FEHLER: ${fails}` : 'Alles in Ordnung.'); process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
