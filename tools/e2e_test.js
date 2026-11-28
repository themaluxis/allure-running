// Test de bout en bout du dashboard (puppeteer-core + Chromium local) : erreurs JS, débordement
// horizontal, interactions (périodes, tooltips, détail, réglages, thème) et captures d'écran.
// Usage : npm i puppeteer-core ; DASHBOARD_URL=http://127.0.0.1:8099/dashboard.html CHROME=/chemin/vers/Chromium node tools/e2e_test.js [desktop|mobile|all]
// Les captures sont écrites dans $SHOTS_DIR (défaut : ./shots).
const puppeteer = require('puppeteer-core');
const fs = require('fs');
const URL = process.env.DASHBOARD_URL || 'http://127.0.0.1:8099/dashboard.html';
const OUT = process.env.SHOTS_DIR || 'shots';
fs.mkdirSync(OUT, { recursive: true });
const only = process.argv[2] || 'all';

(async () => {
  const browser = await puppeteer.launch({ executablePath: process.env.CHROME || '/Applications/Chromium.app/Contents/MacOS/Chromium', headless: true, args: ['--disable-gpu', '--no-sandbox'] });
  const problems = [];
  const clk = (page, sel) => page.evaluate(s => { const e = document.querySelector(s); if (!e) throw new Error('introuvable ' + s); e.click(); }, sel);
  const check = async (page, label) => {
    const over = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth }));
    if (over.sw > over.iw + 1) problems.push(`${label}: débordement horizontal ${over.sw} > ${over.iw}`);
    const toast = await page.evaluate(() => { const t = document.getElementById('toast'); return t && !t.hidden ? t.textContent : null; });
    if (toast && /Erreur/.test(toast)) problems.push(`${label}: toast ${toast}`);
  };
  const runSuite = async (name, setup) => {
    const page = await browser.newPage();
    await setup(page);
    page.on('pageerror', e => problems.push(`${name}: pageerror ${e.message}`));
    page.on('console', m => { if (m.type() === 'error' && !/tile|leaflet|unpkg|ERR_INTERNET|favicon|net::/i.test(m.text())) problems.push(`${name}: console ${m.text()} ${m.location() ? m.location().url : ''}`); });
    const views = ['accueil', 'progression', 'sorties', 'programme', 'records', 'reglages'];
    for (const v of views) {
      await page.goto(`${URL}#${v}`, { waitUntil: 'networkidle2', timeout: 30000 }).catch(() => {});
      await page.evaluate(h => { location.hash = h; }, v); await new Promise(r => setTimeout(r, 500));
      await check(page, `${name}/${v}`);
      await page.screenshot({ path: `${OUT}/${name}-${v}.png`, fullPage: true });
    }
    // interactions sur l'accueil
    await page.evaluate(() => { location.hash = 'accueil'; }); await new Promise(r => setTimeout(r, 300));
    for (const p of ['7', '84', 'all', '28']) { await clk(page, `#periodRow button[data-period="${p}"]`); await new Promise(r => setTimeout(r, 200)); await check(page, `${name}/period-${p}`); }
    const hit = await page.$('#weeklyChart rect.hit');
    if (hit) { await hit.evaluate(e => e.scrollIntoView({ block: 'center', behavior: 'instant' })); await new Promise(r => setTimeout(r, 200)); const b = await hit.boundingBox(); if (name === 'mobile') await page.touchscreen.tap(b.x + b.width * 0.7, b.y + b.height / 2); else await page.mouse.move(b.x + b.width * 0.7, b.y + b.height / 2); await new Promise(r => setTimeout(r, 200)); const tipShown = await page.evaluate(() => !document.getElementById('tip').hidden && document.getElementById('tip').textContent.length > 5); if (!tipShown) problems.push(`${name}: pas de tooltip sur le graphique hebdo`); await page.screenshot({ path: `${OUT}/${name}-tooltip.png` }); }
    // clic sur la dernière sortie → détail
    await clk(page, '#lastCard'); await new Promise(r => setTimeout(r, 1500));
    const hash = await page.evaluate(() => location.hash);
    if (!/^#sortie\//.test(hash)) problems.push(`${name}: clic dernière sortie n'ouvre pas le détail (${hash})`);
    await check(page, `${name}/detail`);
    const streamsHit = await page.$$('#streams rect.hit');
    if (streamsHit.length) { await streamsHit[0].evaluate(e => e.scrollIntoView({ block: 'center', behavior: 'instant' })); await new Promise(r => setTimeout(r, 200)); const b = await streamsHit[0].boundingBox(); if (name === 'mobile') await page.touchscreen.tap(b.x + b.width * 0.4, b.y + b.height / 2); else await page.mouse.move(b.x + b.width * 0.4, b.y + b.height / 2); await new Promise(r => setTimeout(r, 200)); const ok = await page.evaluate(() => !document.getElementById('tip').hidden); if (!ok) problems.push(`${name}: pas de tooltip sur les flux`); } else problems.push(`${name}: pas de flux dans le détail`);
    const mapKind = await page.evaluate(() => ({ leaflet: !!document.querySelector('.leaflet-container'), svg: !!document.querySelector('.map.svgmap') }));
    await page.screenshot({ path: `${OUT}/${name}-detail.png`, fullPage: true });
    // tours de la montre
    const lapsBtn = await page.$$('.segtabs button'); if (lapsBtn[1]) { await lapsBtn[1].evaluate(b => b.click()); await new Promise(r => setTimeout(r, 200)); await check(page, `${name}/laps`); }
    // précédente
    await clk(page, '#prevRun'); await new Promise(r => setTimeout(r, 800)); await check(page, `${name}/prev`);
    // réglages : enregistrer une FC max
    await page.evaluate(() => { location.hash = 'reglages'; }); await new Promise(r => setTimeout(r, 300));
    await page.$eval('#f_fc_max', e => { e.value = '190'; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); });
    await page.$eval('#f_objectif_km_semaine', e => { e.value = '25'; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); });
    await page.$eval('#f_prenom', e => { e.value = 'Max'; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); });
    await clk(page, '#profileForm button[type=submit]'); await new Promise(r => setTimeout(r, 400));
    const zonesTxt = await page.$eval('#zonesSummary', e => e.textContent);
    if (!/190/.test(zonesTxt)) problems.push(`${name}: la FC max saisie n'est pas prise en compte (${zonesTxt})`);
    await page.type('#shoesBox input[name=nom]', 'Pegasus'); await clk(page, '#shoesBox button[type=submit]'); await new Promise(r => setTimeout(r, 300));
    const shoes = await page.$$('.shoe'); if (!shoes.length) problems.push(`${name}: chaussure non ajoutée`);
    await page.evaluate(() => { location.hash = 'programme'; }); await new Promise(r => setTimeout(r, 300));
    if (!(await page.$('.program-create'))) problems.push(`${name}: formulaire de programme absent`);
    else {
      await page.$eval('.program-create', f => f.requestSubmit()); await new Promise(r => setTimeout(r, 350));
      const plan = await page.evaluate(() => JSON.parse(localStorage.getItem('allure.program.v1') || 'null'));
      if (!plan || plan.sessions.length !== 22) problems.push(`${name}: le plan de 8 semaines ne contient pas 22 séances`);
      else {
        await page.evaluate(() => {
          const p = JSON.parse(localStorage.getItem('allure.program.v1'));
          const d = new Date(); d.setDate(d.getDate() - 1);
          p.sessions[0].date = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
          p.sessions[0].status = 'planned';
          localStorage.setItem('allure.program.v1', JSON.stringify(p));
        });
        await page.reload({ waitUntil: 'networkidle2' }); await new Promise(r => setTimeout(r, 300));
        const missed = await page.$eval('.week-day .psession .pstate', e => e.textContent);
        const pastSession = await page.evaluate(() => JSON.parse(localStorage.getItem('allure.program.v1')).sessions[0]);
        const expectedYesterday = await page.evaluate(() => { const d = new Date(); d.setDate(d.getDate() - 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; });
        if (missed !== 'Manquée' || pastSession.status !== 'planned' || pastSession.date !== expectedYesterday) problems.push(`${name}: une séance passée n’est pas affichée manquée sans déplacement`);
        const pushButton = await page.$('[data-garmin-push]');
        if (!pushButton || await pushButton.evaluate(b => b.disabled)) problems.push(`${name}: le bouton d’envoi Garmin est absent ou indisponible malgré des séances futures`);
        const pushText = await page.$eval('.garmin-push-card', e => e.textContent);
        if (!/Envoyer sur la montre/.test(pushText) || !/séances.*prévu|prévues/i.test(pushText)) problems.push(`${name}: information de destination/portée Garmin absente`);
        await check(page, `${name}/programme`);
        const weekBefore = await page.$eval('.week-heading h2', e => e.textContent);
        const sessionsBeforeNav = await page.evaluate(() => JSON.stringify(JSON.parse(localStorage.getItem('allure.program.v1')).sessions.map(s => [s.id, s.date, s.status])));
        const dayCount = await page.$$('.week-day');
        if (dayCount.length !== 7) problems.push(`${name}: la vue hebdomadaire n’affiche pas 7 jours (${dayCount.length})`);
        const nextWeek = await page.$('[data-week-nav="next"]');
        if (!nextWeek || await nextWeek.evaluate(b => b.disabled)) problems.push(`${name}: navigation vers une semaine enregistrée indisponible`);
        else {
          await nextWeek.evaluate(b => b.click()); await new Promise(r => setTimeout(r, 200));
          const nextTitle = await page.$eval('.week-heading h2', e => e.textContent);
          if (nextTitle === weekBefore) problems.push(`${name}: la navigation n’a pas changé de semaine`);
          await page.$eval('[data-week-nav="prev"]', b => b.click()); await new Promise(r => setTimeout(r, 200));
          const backTitle = await page.$eval('.week-heading h2', e => e.textContent);
          if (backTitle !== weekBefore) problems.push(`${name}: retour à la semaine initiale impossible (${backTitle})`);
          await page.$eval('[data-week-nav="next"]', b => b.click()); await new Promise(r => setTimeout(r, 200));
        }
        const sessionsAfterNav = await page.evaluate(() => JSON.stringify(JSON.parse(localStorage.getItem('allure.program.v1')).sessions.map(s => [s.id, s.date, s.status])));
        if (sessionsAfterNav !== sessionsBeforeNav) problems.push(`${name}: naviguer dans les semaines a modifié des séances enregistrées`);
        await clk(page, 'button[data-action="toggle"]'); await new Promise(r => setTimeout(r, 200));
        const completed = await page.evaluate(() => JSON.parse(localStorage.getItem('allure.program.v1')).sessions.some(s => s.status === 'done'));
        if (!completed) problems.push(`${name}: validation d’une séance non enregistrée`);
        await page.screenshot({ path: `${OUT}/${name}-programme.png`, fullPage: true });
      }
    }
    await page.evaluate(() => { location.hash = 'accueil'; }); await new Promise(r => setTimeout(r, 400));
    const title = await page.$eval('#homeTitle', e => e.textContent); if (!/Max/.test(title)) problems.push(`${name}: prénom non pris en compte (${title})`);
    await page.screenshot({ path: `${OUT}/${name}-accueil-objectif.png`, fullPage: true });
    // thème clair
    await clk(page, '#themeBtn'); await new Promise(r => setTimeout(r, 200)); await clk(page, '#themeBtn'); await new Promise(r => setTimeout(r, 400));
    const theme = await page.evaluate(() => document.documentElement.dataset.theme); if (theme !== 'light') problems.push(`${name}: bascule de thème (${theme})`);
    await page.screenshot({ path: `${OUT}/${name}-light.png`, fullPage: true });
    await page.evaluate(() => { location.hash = 'progression'; }); await new Promise(r => setTimeout(r, 400)); await page.screenshot({ path: `${OUT}/${name}-light-progression.png`, fullPage: true });
    await page.evaluate(h => { location.hash = h; }, hash); await new Promise(r => setTimeout(r, 1500)); await page.screenshot({ path: `${OUT}/${name}-light-detail.png`, fullPage: true });
    await page.evaluate(() => localStorage.clear());
    console.log(`${name}: carte ${JSON.stringify(mapKind)}`);
    await page.close();
  };
  const safe = async (name, fn) => { try { await fn(); } catch (e) { problems.push(`${name}: exception ${e.message}`); } };
  if (only === 'all' || only === 'desktop') await safe('desktop', () => runSuite('desktop', async p => { await p.setViewport({ width: 1360, height: 900 }); await p.emulateMediaFeatures([{ name: 'prefers-color-scheme', value: 'dark' }]); }));
  if (only === 'all' || only === 'mobile') await safe('mobile', () => runSuite('mobile', async p => { await p.setViewport({ width: 390, height: 844, deviceScaleFactor: 2, isMobile: true, hasTouch: true }); await p.setUserAgent('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1'); await p.emulateMediaFeatures([{ name: 'prefers-color-scheme', value: 'dark' }]); }));
  await browser.close();
  console.log(problems.length ? 'PROBLÈMES:\n - ' + problems.join('\n - ') : 'Aucun problème détecté.');
  if (problems.length) process.exitCode = 1;
})().catch(e => { console.error('FATAL', e); process.exit(1); });
