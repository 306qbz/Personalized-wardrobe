// Walk all flows using the seeded tester account.
// Captures console errors, network 4xx/5xx, and UX friction observations.
import { chromium } from 'playwright';

const BASE = 'http://127.0.0.1:5173';
const EMAIL = 'tester@example.com';
const PASS = 'Tester2026!';

const observations = [];
const O = (kind, msg, extra) => observations.push({ kind, msg, ...(extra || {}) });

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 412, height: 915 } });
const page = await ctx.newPage();

const consoleMsgs = [];
page.on('console', (m) => {
  const txt = m.text();
  consoleMsgs.push(`[${m.type()}] ${txt}`);
  if (m.type() === 'error') O('console', `error: ${txt}`);
  if (m.type() === 'warning') O('console', `warning: ${txt}`);
});
page.on('pageerror', (e) => O('pageerror', e.message));
const netErrors = [];
const allRequests = [];
page.on('response', (r) => {
  const url = r.url();
  if (url.includes('/api/') || url.includes(':8000')) {
    const s = r.status();
    const entry = `${s} ${r.request().method()} ${url.replace('http://127.0.0.1:8000', '')}`;
    allRequests.push(entry);
    if (s >= 400) netErrors.push(entry);
  }
});

async function shot(name) {
  await page.screenshot({ path: `.audit/shot-${name}.png`, fullPage: true });
}

async function step(name, fn) {
  const before = observations.length;
  const beforeNet = netErrors.length;
  try {
    await fn();
  } catch (e) {
    O('step-error', `${name}: ${e.message}`);
  }
  const newObs = observations.length - before;
  const newNet = netErrors.length - beforeNet;
  O('step-summary', `${name}: ${newObs} obs, ${newNet} net err`);
}

// ============ LOGIN ============
await step('login', async () => {
  await page.goto(BASE + '/login');
  await page.waitForLoadState('networkidle');
  await page.fill('input[type=email]', EMAIL);
  await page.fill('input[type=password]', PASS);
  await page.click('button[type=submit]');
  await page.waitForURL((u) => !u.pathname.startsWith('/login'), { timeout: 8000 });
  await page.waitForLoadState('networkidle');
  await shot('01-home-after-login');
  O('observation', `landed at ${page.url()}`);
});

// ============ HOME ============
await step('home', async () => {
  const text = await page.locator('body').innerText();
  O('observation', `home text length=${text.length}, contains "推荐"? ${text.includes('推荐')}, contains "今天"? ${text.includes('今天')}`);
  // check bell
  const bell = await page.$('a[href="/inbox"]');
  if (bell) {
    const hasBadge = await page.$('a[href="/inbox"] .bg-rose-500, a[href="/inbox"] [class*="rose"]');
    O('observation', `bell present, has unread badge? ${!!hasBadge}`);
  }
  // check nav bar
  const nav = await page.$$eval('nav a, [role=navigation] a', as => as.map(a => ({ text: a.textContent.trim(), href: a.getAttribute('href') })));
  O('observation', `nav links: ${JSON.stringify(nav)}`);
});

// ============ INBOX (BELL CLICK) ============
await step('inbox', async () => {
  await page.goto(BASE + '/inbox');
  await page.waitForLoadState('networkidle');
  await shot('02-inbox');
  const text = await page.locator('body').innerText();
  O('observation', `inbox text first 200 chars: ${text.slice(0, 200)}`);
  // look for alert
  const alertBtns = await page.$$eval('button', bs => bs.map(b => b.textContent.trim()).filter(t => t.includes('推荐')));
  O('observation', `推荐 buttons in inbox: ${alertBtns.length}`);
});

// ============ ALERT → RECOMMEND ============
await step('alert-to-recommend', async () => {
  const link = await page.$('a[href*="from=alert"], a:has-text("推荐"), button:has-text("推荐")');
  if (link) {
    await link.click();
    await page.waitForLoadState('networkidle');
    await page.waitForTimeout(500);
    await shot('03-alert-recommend');
    O('observation', `alert→recommend URL=${page.url()}`);
    // back to inbox
    const back = await page.$('button:has-text("返回"), a:has-text("返回")');
    if (back) {
      await back.click();
      await page.waitForLoadState('networkidle');
    }
  } else {
    O('observation', 'no alert-recommend link found in inbox');
  }
});

// ============ WARDROBE BROWSE ============
await step('wardrobe-browse', async () => {
  await page.goto(BASE + '/wardrobe');
  await page.waitForLoadState('networkidle');
  await shot('04-wardrobe');
  // check item count
  const cards = await page.$$eval('a[href^="/wardrobe/"]', as => as.map(a => a.getAttribute('href')).filter(h => h.match(/^\/wardrobe\/[a-f0-9-]+$/)));
  O('observation', `wardrobe item detail links: ${cards.length}`);
  // check filter chips
  const filterBtns = await page.$$eval('button', bs => bs.map(b => b.textContent.trim()).filter(t => t.length > 0 && t.length < 10));
  O('observation', `filter buttons: ${JSON.stringify(filterBtns.slice(0, 20))}`);
  // try clicking 上装 filter
  const topFilter = await page.$('button:has-text("上装")');
  if (topFilter) {
    await topFilter.click();
    await page.waitForTimeout(500);
    await shot('05-wardrobe-filter-top');
    const filteredCards = await page.$$eval('a[href^="/wardrobe/"]', as => as.map(a => a.getAttribute('href')).filter(h => h.match(/^\/wardrobe\/[a-f0-9-]+$/)));
    O('observation', `after 上装 filter, cards: ${filteredCards.length}`);
  }
});

// ============ ITEM DETAIL / EDIT ============
await step('item-edit', async () => {
  await page.goto(BASE + '/wardrobe');
  await page.waitForLoadState('networkidle');
  // find first item card
  const card = await page.$('a[href^="/wardrobe/"][href*="-"]');
  if (card) {
    const href = await card.getAttribute('href');
    await card.click();
    await page.waitForLoadState('networkidle');
    await shot('06-item-detail-or-edit');
    O('observation', `clicked item: ${href}, landed at ${page.url()}`);
  } else {
    O('observation', 'no item card found');
  }
});

// ============ OUTFIT LIST ============
await step('outfit-list', async () => {
  await page.goto(BASE + '/outfits');
  await page.waitForLoadState('networkidle');
  await shot('07-outfits');
  const cards = await page.$$eval('a[href^="/outfits/"]', as => as.map(a => ({ href: a.getAttribute('href'), text: a.textContent.trim().slice(0, 30) })));
  O('observation', `outfit links: ${JSON.stringify(cards.slice(0, 5))}`);
});

// ============ OUTFIT DETAIL / EDIT ============
await step('outfit-edit', async () => {
  const editLink = await page.$('a[href*="/edit"]');
  if (editLink) {
    const href = await editLink.getAttribute('href');
    await editLink.click();
    await page.waitForLoadState('networkidle');
    await shot('08-outfit-edit');
    O('observation', `outfit edit href=${href}, url=${page.url()}`);
  }
});

// ============ CREATE OUTFIT (item picker) ============
await step('outfit-create', async () => {
  await page.goto(BASE + '/outfits/new');
  await page.waitForLoadState('networkidle');
  await shot('09-outfit-new');
  // fill name
  const nameInput = await page.$('input[placeholder*="搭配"], input[placeholder*="名字"], input[placeholder*="出游"]');
  if (nameInput) await nameInput.fill('测试新搭配');
  // check item picker
  const items = await page.$$eval('button', bs => bs.filter(b => b.textContent.trim().length > 0 && b.textContent.trim().length < 20).map(b => b.textContent.trim()));
  O('observation', `outfit new buttons: ${JSON.stringify(items.slice(0, 15))}`);
  await shot('10-outfit-new-typed');
});

// ============ WEAR TODAY ============
await step('wear-today', async () => {
  await page.goto(BASE + '/wear');
  await page.waitForLoadState('networkidle');
  await shot('11-wear-today');
  const text = await page.locator('body').innerText();
  O('observation', `wear-today text first 200: ${text.slice(0, 200)}`);
  // look for outfit option
  const outfitOpts = await page.$$eval('button', bs => bs.filter(b => b.textContent.trim().length > 0 && b.textContent.length < 30).map(b => b.textContent.trim()));
  O('observation', `wear-today buttons: ${JSON.stringify(outfitOpts.slice(0, 10))}`);
});

// ============ WEAR HISTORY ============
await step('wear-history', async () => {
  await page.goto(BASE + '/wear/history');
  await page.waitForLoadState('networkidle');
  await shot('12-wear-history');
  const text = await page.locator('body').innerText();
  O('observation', `wear-history text first 200: ${text.slice(0, 200)}`);
  // switch to list tab
  const listTab = await page.$('button:has-text("列表")');
  if (listTab) {
    await listTab.click();
    await page.waitForTimeout(500);
    await shot('13-wear-history-list');
    O('observation', 'switched to list tab');
  }
  // switch back to calendar
  const calTab = await page.$('button:has-text("日历")');
  if (calTab) {
    await calTab.click();
    await page.waitForTimeout(500);
    await shot('14-wear-history-cal');
  }
});

// ============ RECOMMEND ============
await step('recommend', async () => {
  await page.goto(BASE + '/recommend');
  await page.waitForLoadState('networkidle');
  await shot('15-recommend');
  const text = await page.locator('body').innerText();
  O('observation', `recommend text first 200: ${text.slice(0, 200)}`);
  // look for submit / recommend button
  const submit = await page.$('button[type=submit], button:has-text("推荐"), button:has-text("生成")');
  if (submit) {
    const text = (await submit.textContent()).trim();
    const disabled = await submit.isDisabled();
    O('observation', `recommend submit btn: "${text}" disabled=${disabled}`);
    if (!disabled) {
      await submit.click();
      await page.waitForLoadState('networkidle');
      await page.waitForTimeout(1000);
      await shot('16-recommend-result');
      const resultText = await page.locator('body').innerText();
      O('observation', `result text first 200: ${resultText.slice(0, 200)}`);
    }
  }
});

// ============ PLAZA ============
await step('plaza', async () => {
  await page.goto(BASE + '/plaza');
  await page.waitForLoadState('networkidle');
  await shot('17-plaza');
  const text = await page.locator('body').innerText();
  O('observation', `plaza text first 200: ${text.slice(0, 200)}`);
  // look for outfit cards
  const cards = await page.$$eval('a[href*="/plaza/"]', as => as.map(a => ({ href: a.getAttribute('href'), text: a.textContent.trim().slice(0, 30) })));
  O('observation', `plaza outfit links: ${JSON.stringify(cards.slice(0, 5))}`);
});

// ============ ACCOUNT ============
await step('account', async () => {
  await page.goto(BASE + '/account');
  await page.waitForLoadState('networkidle');
  await shot('18-account');
  const text = await page.locator('body').innerText();
  O('observation', `account text first 300: ${text.slice(0, 300)}`);
  // toggle weather alert
  const toggle = await page.$('input[type=checkbox]');
  if (toggle) {
    const before = await toggle.isChecked();
    await toggle.click();
    await page.waitForTimeout(500);
    const after = await toggle.isChecked();
    O('observation', `weather-alert toggle: ${before} -> ${after}`);
  }
});

// ============ 404 ============
await step('404', async () => {
  await page.goto(BASE + '/no-such-page');
  await page.waitForLoadState('networkidle');
  await shot('19-404');
  O('observation', `404 lands at: ${page.url()}`);
});

// ============ MOBILE MENU / NAV ============
await step('mobile-nav', async () => {
  // resize to test bottom nav
  await ctx.close();
  const ctx2 = await browser.newContext({ viewport: { width: 412, height: 915 } });
  const p2 = await ctx2.newPage();
  await p2.goto(BASE + '/login');
  await p2.fill('input[type=email]', EMAIL);
  await p2.fill('input[type=password]', PASS);
  await p2.click('button[type=submit]');
  await p2.waitForURL((u) => !u.pathname.startsWith('/login'), { timeout: 8000 });
  await p2.waitForLoadState('networkidle');
  const nav = await p2.$$eval('nav a, [class*="TabBar"] a, [class*="tabbar"] a', as => as.map(a => ({ text: a.textContent.trim(), href: a.getAttribute('href') })));
  O('observation', `mobile nav: ${JSON.stringify(nav)}`);
});

// ============ DONE ============
await browser.close();

import { writeFileSync } from 'node:fs';
writeFileSync('.audit/03_observations.json', JSON.stringify({
  observations,
  consoleErrors: consoleMsgs.filter(m => m.startsWith('[error]') || m.startsWith('[warning]')),
  netErrors,
  allRequests: allRequests.slice(-50),
}, null, 2));

console.log(`\n=== SUMMARY ===`);
console.log(`Total observations: ${observations.length}`);
console.log(`Net errors: ${netErrors.length}`);
console.log(`Console errors/warnings: ${consoleMsgs.filter(m => m.startsWith('[error]') || m.startsWith('[warning]')).length}`);
console.log(`\n=== Step summaries ===`);
for (const o of observations.filter(o => o.kind === 'step-summary')) console.log('  ' + o.msg);
console.log(`\n=== Net errors ===`);
for (const n of netErrors) console.log('  ' + n);
console.log(`\n=== Console errors/warnings ===`);
for (const c of consoleMsgs.filter(m => m.startsWith('[error]') || m.startsWith('[warning]')).slice(0, 30)) console.log('  ' + c);
console.log(`\n=== Key observations ===`);
for (const o of observations.filter(o => ['observation', 'ux-issue', 'pageerror', 'step-error', 'redirect'].includes(o.kind))) {
  console.log(`  [${o.kind}] ${o.msg}`);
}
