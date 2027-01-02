// node strumenti/prova_lingue.cjs — richiede Playwright e Chromium (oppure CHROMIUM=/percorso).
// Tutte le richieste sono simulate. Non servono server, archivio o scanner.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');

const read = file => fs.readFileSync(path.join(__dirname, '../programma', file), 'utf8');
const ui = read('ui.html').replace('<html lang="en">', '<html lang="en" data-lingua="it">');
const dictionaries = {};
for (const lang of ['it', 'de', 'fr', 'es']) dictionaries[lang] = JSON.parse(read('lingue/'+lang+'.json'));

async function test(browser) {
  const page = await browser.newPage({viewport:{width:1450,height:940}});
  const errors = [];
  page.on('pageerror', err => errors.push(String(err)));
  page.setDefaultTimeout(5000);
  await page.addInitScript(() => { window.EventSource = class {}; });
  await page.route('**/*', route => {
    const {pathname} = new URL(route.request().url());
    const match = pathname.match(/^\/lingue\/(it|de|es|fr)\.json$/);
    if (match) return route.fulfill({json:dictionaries[match[1]]});
    if (pathname === '/') return route.fulfill({contentType:'text/html', body:ui});
    if (pathname === '/api/devices') return route.fulfill({json:{devices:[{backend:'ica', name:'Close', id:'1'}]}});
    return route.fulfill({json:{}});
  });
  await page.goto('http://127.0.0.1/');
  await page.waitForFunction(() => SCN_I18N.ready);
  assert.equal(await page.locator('html').getAttribute('lang'), 'it');
  await page.evaluate(() => openDevs('first'));
  await page.locator('#devs button.ica').waitFor();
  assert.equal(await page.textContent('#devTtl'), 'BENVENUTO');
  assert.match(await page.textContent('#devs button.ica b'), /^Close +← trovato$/);
  assert.match(await page.textContent('#devs'), /FOLDER · qualsiasi scanner e qualsiasi programma/);
  await page.evaluate(() => closeDevs());
  await page.evaluate(() => {
    PPL = {ready:false, gruppi:[{id:'p1', nome:'Close', facce:[], n:0, foto:0}], da_fare:1};
    pplPaint();
    document.querySelector('#ip_description').placeholder = 'different in each photo';
    document.querySelector('#ip_description').value = 'Close';
    setMsg('Done: 4 pages in SCANS/documents · PDF in SCANS/export · 1 blank skipped · searchable text on 4');
  });
  assert.equal(await page.textContent('#vMsg'),
    'Fatto: 4 pagine in SCANS/documents · PDF in SCANS/export · 1 pagina bianca saltata · testo ricercabile su 4 pagine');
  assert.deepEqual(await page.evaluate(() => [
    'Done: 1 page in SCANS/documents · PDF in SCANS/export · 2 blank skipped · searchable text on 1',
    'Cash$&.pdf: could not read image 29 in this PDF', '1 selected', '0 of 1 scan', '1 of 2', 'House of Cards'
  ].map(SCN_I18N.t)), [
    'Fatto: 1 pagina in SCANS/documents · PDF in SCANS/export · 2 pagine bianche saltate · testo ricercabile su 1 pagina',
    'Cash$&.pdf: impossibile leggere l’immagine 29 di questo PDF', '1 selezionata', '0 di 1 scansione', '1 di 2', 'House of Cards'
  ]);

  const log = 'The log of every scan: when, which photo, side, dpi, size, notes';
  const suffix = Object.keys(dictionaries.it).find(key => key.startsWith(': you write the names,'));
  for (const lang of ['it', 'de', 'fr', 'es', 'en', 'it']) {
    const translated = key => lang === 'en' ? key : dictionaries[lang][key];
    await page.evaluate(async code => { if (SCN_I18N.lang !== code) await SCN_I18N.set(code); }, lang);
    assert.equal(await page.textContent('#bLog'), 'Log');
    assert.equal(await page.getAttribute('#ip_title','placeholder'), translated('one short name for the photo'));
    assert.equal(await page.getAttribute('#ip_description','placeholder'), translated('different in each photo'));
    assert.equal(await page.inputValue('#ip_description'), 'Close');
    assert.equal(await page.textContent('#bPreN'), translated('choose a preset'));
    assert.equal(await page.textContent('#pplScan'), 'find faces '+translated('(first time: 39 MB download)'));
    assert.equal(await page.inputValue('#pplBody input'), 'Close');
    assert.equal(await page.getAttribute('#pplBody input','placeholder'), translated('person {} · write a name').replace('{}','1'));
    assert.equal(await page.locator('#pplBody .pnote').first().evaluate(n => n.lastChild.nodeValue), translated(suffix));
    await page.mouse.move(20,220);
    await page.locator('#bLog').hover();
    await page.waitForFunction(() => document.querySelector('#tip').classList.contains('on'));
    assert.equal(await page.textContent('#tip'), translated(log));
    if (lang !== 'en') assert.doesNotMatch(await page.textContent('#vMsg'), /Done:|blank skipped|searchable text/);
  }
  // Il dizionario tedesco raggiunge il browser dopo il secondo cambio, verso l'inglese.
  await page.evaluate(async () => { await Promise.all([SCN_I18N.set('de'), SCN_I18N.set('en')]); });
  assert.equal(await page.locator('html').getAttribute('lang'), 'en');
  assert.equal(await page.textContent('#bPreN'), 'choose a preset');
  assert.deepEqual(errors, []);
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM || undefined});
  try { await test(browser); console.log('OK · interfaccia e cambi lingua it/de/fr/es/en'); }
  finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
