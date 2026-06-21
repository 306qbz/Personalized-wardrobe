// Full UX audit: register a fresh test account, walk every flow, capture
// bugs (console / network / UI) and UX friction. Output is a structured log
// of every observation. Run with: node .audit/01_full_ux_audit.mjs
import { chromium } from 'playwright';
import { writeFileSync } from 'node:fs';
import { deflateSync, crc32 } from 'node:zlib';

const BASE = 'http://127.0.0.1:5173';
const API = 'http://127.0.0.1:8000';
const EMAIL = 'tester@example.com';
const PASS = 'Tester2026!';

// 1x1 RGB PNG, varies per call to dodge per-user image_hash dedupe
function png(r, g, b) {
  const tagData = (tag, data) => {
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length, 0);
    const td = Buffer.concat([Buffer.from(tag), data]);
    const crc = Buffer.alloc(4);
    crc.writeUInt32BE(crc32(td), 0);
    return Buffer.concat([len, td, crc]);
  };
  const sig = Buffer.from([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]);
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(1, 0); ihdr.writeUInt32BE(1, 4); ihdr[8] = 8; ihdr[9] = 2; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;
  const raw = Buffer.concat([Buffer.from([0]), Buffer.from([r, g, b])]);
  const idat = deflateSync(raw);
  return Buffer.concat([sig, tagData('IHDR', ihdr), tagData('IDAT', idat), tagData('IEND', Buffer.alloc(0))]);
}

const observations = [];
const O = (kind, msg, extra) => observations.push({ kind, msg, ...(extra || {}) });

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 412, height: 915 } });
const page = await ctx.newPage();

const consoleMsgs = [];
page.on('console', (m) => {
  const txt = m.text();
  consoleMsgs.push(`[${m.type()}] ${txt}`);
  if (m.type() === 'error' || m.type() === 'warning') O('console', `${m.type()}: ${txt}`);
});
page.on('pageerror', (e) => O('pageerror', e.message));
const netErrors = [];
page.on('response', (r) => {
  if (r.url().includes('/api/') || r.url().includes(':8000')) {
    const s = r.status();
    if (s >= 400) netErrors.push(`${s} ${r.request().method()} ${r.url()}`);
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
  O('step-summary', `${name}: ${newObs} observations, ${newNet} net errors`);
}

// ============ FRESH REGISTRATION FLOW ============
await step('1.1 fresh-registration', async () => {
  await page.goto(BASE + '/login');
  await page.waitForLoadState('networkidle');
  // The user "tester" already exists in DB from earlier API call, so we'll
  // hit login instead. To simulate a brand-new user, log in and note the
  // "no items / no outfits" empty states.
  await page.fill('input[type=email]', EMAIL);
  await page.fill('input[type=password]', PASS);
  await page.click('button[type=submit]');
  // Wait for the URL to leave /login (login click navigates to / or to ?next=)
  try {
    await page.waitForURL((u) => !u.pathname.startsWith('/login'), { timeout: 8000 });
  } catch (e) {
    O('step-error', `login never redirected: ${e.message}, url=${page.url()}`);
  }
  await page.waitForLoadState('networkidle');
  await shot('01-after-login');
});

await step('1.2 home-as-empty-user', async () => {
  if (!page.url().endsWith('/')) {
    O('redirect', 'after login, URL=' + page.url());
  }
  const text = await page.locator('body').innerText();
  // Note what's empty vs shown
  const hasInbox = text.includes('🔔');
  O('observation', `home: bell icon present=${hasInbox}`);
  await shot('02-home-empty');
});

// ============ WARDROBE - EMPTY STATE ============
await step('2.1 wardrobe-empty', async () => {
  await page.goto(BASE + '/wardrobe');
  await page.waitForLoadState('networkidle');
  await shot('03-wardrobe-empty');
  const text = await page.locator('body').innerText();
  if (text.includes('还没有') || text.includes('空') || text.includes('没有')) {
    O('observation', 'wardrobe empty state shown');
  } else {
    O('ux-issue', 'wardrobe empty state not explicit — user may not know they need to add items');
  }
});

// ============ ADD CLOTHING - MANUAL ENTRY ============
await step('2.2 add-clothing-manual', async () => {
  await page.goto(BASE + '/wardrobe/add');
  await page.waitForLoadState('networkidle');
  await shot('04-add-clothing-empty');
  // Try to submit without filling
  const submitBtn = await page.$('button[type=submit]');
  if (submitBtn) {
    const disabled = await submitBtn.isDisabled();
    O('observation', `add-clothing submit disabled when empty: ${disabled}`);
  }
});

// Add a TOP item
await step('2.3 add-first-item-TOP', async () => {
  // Go back to wardrobe
  await page.goto(BASE + '/wardrobe/add');
  await page.waitForLoadState('networkidle');
  // Fill name
  const nameInput = await page.$('input[placeholder*="起个名字"]');
  if (nameInput) await nameInput.fill('白T恤');
  // File upload
  const fileInput = await page.$('input[type=file]');
  if (fileInput) {
    await fileInput.setInputFiles({ name: 'top.png', mimeType: 'image/png', buffer: png(245, 245, 245) });
  }
  // Select category=上装
  const catBtn = await page.$('button:has-text("上装")');
  if (catBtn) await catBtn.click();
  // Color white
  const colorBtn = await page.$('button:has-text("白")');
  if (colorBtn) await colorBtn.click();
  // Season summer
  const seasonBtn = await page.$('button:has-text("夏")');
  if (seasonBtn) await seasonBtn.click();
  await page.waitForTimeout(300);
  await shot('05-add-clothing-filled');
  // Submit
  const submitBtn = await page.$('button[type=submit]');
  if (submitBtn) {
    await submitBtn.click();
    await page.waitForLoadState('networkidle');
  }
  O('observation', `after submit, URL=${page.url()}`);
  await shot('06-after-first-add');
});

// ============ BROWSE WARDROBE ============
await step('2.4 wardrobe-with-1-item', async () => {
  await page.goto(BASE + '/wardrobe');
  await page.waitForLoadState('networkidle');
  await shot('07-wardrobe-1-item');
});

// Add a BOTTOM and SHOE so we can create an outfit
for (const [cat, name, color, r, g, b] of [
  ['bottom', '牛仔裤', '蓝', 50, 70, 110],
  ['shoe', '运动鞋', '白', 250, 250, 250],
]) {
  await step(`2.5 add-${cat}`, async () => {
    await page.goto(BASE + '/wardrobe/add');
    await page.waitForLoadState('networkidle');
    const nameInput = await page.$('input[placeholder*="起个名字"]');
    if (nameInput) await nameInput.fill(name);
    const fileInput = await page.$('input[type=file]');
    if (fileInput) await fileInput.setInputFiles({ name: `${cat}.png`, mimeType: 'image/png', buffer: png(r, g, b) });
    const catBtn = await page.$('button:has-text("' + (cat === 'bottom' ? '下装' : '鞋') + '")');
    if (catBtn) await catBtn.click();
    const colorBtn = await page.$('button:has-text("' + color + '")');
    if (colorBtn) await colorBtn.click();
    const seasonBtn = await page.$('button:has-text("夏")');
    if (seasonBtn) await seasonBtn.click();
    await page.waitForTimeout(300);
    const submitBtn = await page.$('button[type=submit]');
    if (submitBtn) {
      await submitBtn.click();
      await page.waitForLoadState('networkidle');
    }
    O('observation', `add ${cat}, URL=${page.url()}`);
  });
}

// ============ FILTER ============
await step('2.6 wardrobe-filter', async () => {
  await page.goto(BASE + '/wardrobe');
  await page.waitForLoadState('networkidle');
  // Click filter "上装"
  const topFilter = await page.$('button:has-text("上装")');
  if (topFilter) {
    await topFilter.click();
    await page.waitForTimeout(500);
    await shot('08-filter-top');
  }
  const bottomFilter = await page.$('button:has-text("下装")');
  if (bottomFilter) {
    await bottomFilter.click();
    await page.waitForTimeout(500);
    await shot('09-filter-bottom');
  }
});

// ============ EDIT CLOTHING ============
await step('2.7 edit-clothing', async () => {
  await page.goto(BASE + '/wardrobe');
  await page.waitForLoadState('networkidle');
  // Click first card
  const card = await page.$('[data-testid^="clothing-card"], a[href*="/wardrobe/"][href*="/edit"]');
  if (card) {
    await card.click();
    await page.waitForLoadState('networkidle');
    O('observation', `edit page URL=${page.url()}`);
    await shot('10-edit-page');
    // Try to go back
    const back = await page.$('a:has-text("返回")');
    if (back) {
      await back.click();
      await page.waitForLoadState('networkidle');
    }
  } else {
    O('observation', 'no clothing card / edit link found');
  }
});

// ============ CREATE OUTFIT ============
await step('3.1 outfit-create', async () => {
  await page.goto(BASE + '/outfits/new');
  await page.waitForLoadState('networkidle');
  await shot('11-outfit-new-empty');
  // Fill name
  const nameInput = await page.$('input[placeholder*="周末出游"], input[placeholder*="名字"]');
  if (nameInput) await nameInput.fill('日常上课');
  // Click 3 items
  const items = await page.$$('button:has-text("白T恤"), button:has-text("牛仔裤"), button:has-text("运动鞋")');
  O('observation', `outfit item-picker found ${items.length} items`);
  for (const item of items) {
    await item.click();
    await page.waitForTimeout(200);
  }
  // Pick occasion
  const occBtn = await page.$('button:has-text("上课")');
  if (occBtn) await occBtn.click();
  // Pick season
  const seaBtn = await page.$('button:has-text("夏")');
  if (seaBtn) await seaBtn.click();
  await shot('12-outfit-new-filled');
  const submit = await page.$('button[type=submit]');
  if (submit) {
    await submit.click();
    await page.waitForLoadState('networkidle');
  }
  O('observation', `after outfit create, URL=${page.url()}`);
  await shot('13-after-outfit-create');
});

// ============ OUTFIT LIST ============
await step('3.2 outfit-list', async () => {
  await page.goto(BASE + '/outfits');
  await page.waitForLoadState('networkidle');
  await shot('14-outfit-list');
});

// ============ EDIT OUTFIT ============
await step('3.3 outfit-edit', async () => {
  const editLink = await page.$('a[href*="/outfits/"][href*="/edit"]');
  if (editLink) {
    await editLink.click();
    await page.waitForLoadState('networkidle');
    O('observation', `outfit edit URL=${page.url()}`);
    await shot('15-outfit-edit');
    const back = await page.$('a:has-text("返回")');
    if (back) {
      await back.click();
      await page.waitForLoadState('networkidle');
    }
  } else {
    O('observation', 'no outfit edit link');
  }
});

// ============ WEAR TODAY ============
await step('4.1 wear-today', async () => {
  await page.goto(BASE + '/wear');
  await page.waitForLoadState('networkidle');
  await shot('16-wear-today');
  // Try to submit
  const submit = await page.$('button:has-text("保存"), button[type=submit]');
  if (submit) {
    const disabled = await submit.isDisabled();
    O('observation', `wear-today submit disabled when empty: ${disabled}`);
  }
});

// ============ WEAR HISTORY ============
await step('4.2 wear-history', async () => {
  await page.goto(BASE + '/wear/history');
  await page.waitForLoadState('networkidle');
  await shot('17-wear-history');
  // Switch to list tab
  const listTab = await page.$('button:has-text("列表")');
  if (listTab) {
    await listTab.click();
    await page.waitForTimeout(300);
    await shot('18-wear-history-list');
  }
});

// ============ RECOMMEND ============
await step('5.1 recommend', async () => {
  await page.goto(BASE + '/recommend');
  await page.waitForLoadState('networkidle');
  await shot('19-recommend');
  const submit = await page.$('button:has-text("推荐"), button[type=submit]');
  if (submit) {
    await submit.click();
    await page.waitForLoadState('networkidle');
    await shot('20-recommend-result');
  }
});

// ============ PLAZA ============
await step('6.1 plaza-empty-for-test-user', async () => {
  await page.goto(BASE + '/plaza');
  await page.waitForLoadState('networkidle');
  await shot('21-plaza');
});

// ============ INBOX ============
await step('7.1 inbox', async () => {
  await page.goto(BASE + '/inbox');
  await page.waitForLoadState('networkidle');
  await shot('22-inbox');
});

// ============ ACCOUNT ============
await step('8.1 account', async () => {
  await page.goto(BASE + '/account');
  await page.waitForLoadState('networkidle');
  await shot('23-account');
  // Toggle weather alert
  const toggle = await page.$('input[type=checkbox]');
  if (toggle) {
    const before = await toggle.isChecked();
    await toggle.click();
    await page.waitForTimeout(500);
    const after = await toggle.isChecked();
    O('observation', `weather-alert toggle: ${before} -> ${after}`);
    await shot('24-account-toggled');
  }
});

// ============ 404 / unknown route ============
await step('9.1 unknown-route', async () => {
  await page.goto(BASE + '/no-such-page');
  await page.waitForLoadState('networkidle');
  O('observation', `unknown route goes to: ${page.url()}`);
});

// ============ Final summary ============
await browser.close();
writeFileSync('.audit/01_observations.json', JSON.stringify({
  observations,
  consoleErrors: consoleMsgs.filter(m => m.startsWith('[error]') || m.startsWith('[warning]')),
  netErrors,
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
for (const c of consoleMsgs.filter(m => m.startsWith('[error]') || m.startsWith('[warning]'))) console.log('  ' + c);
console.log(`\n=== Key UX/UI observations ===`);
for (const o of observations.filter(o => ['observation', 'ux-issue', 'pageerror', 'step-error', 'redirect'].includes(o.kind))) {
  console.log(`  [${o.kind}] ${o.msg}`);
}
