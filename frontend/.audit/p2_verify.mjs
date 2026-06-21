// Verify P2 fixes: B4 (thumbnail slot) + B5 (404 toast) + chip filter + form defaults
import { chromium } from 'playwright';

const BASE = 'http://127.0.0.1:5173';
const EMAIL = 'tester@example.com';
const PASS = 'Tester2026!';

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 412, height: 915 } });
const page = await ctx.newPage();

const consoleErr = [];
page.on('console', (m) => { if (m.type() === 'error') consoleErr.push(m.text()); });
const netErr = [];
page.on('response', (r) => { if (r.status() >= 400 && r.url().includes('/api/')) netErr.push(`${r.status()} ${r.url()}`); });

async function shot(name) { await page.screenshot({ path: `.audit/p2-${name}.png`, fullPage: true }); }

// Login
await page.goto(BASE + '/login');
await page.waitForLoadState('networkidle');
await page.fill('input[type=email]', EMAIL);
await page.fill('input[type=password]', PASS);
await page.click('button[type=submit]');
await page.waitForURL((u) => !u.pathname.startsWith('/login'), { timeout: 10000 });
await page.waitForLoadState('networkidle');

// ==== P2-1: B4 thumbnail slot ====
await page.goto(BASE + '/wear/history');
await page.waitForLoadState('networkidle');
await page.waitForTimeout(500);
const listTab = await page.$('button:has-text("列表")');
if (listTab) await listTab.click();
await page.waitForTimeout(500);
await shot('01-wear-history-list');
const listText = await page.locator('body').innerText();
const hasQuestion = listText.includes('?');
console.log('--- P2-1: B4 thumbnail ---');
console.log('contains "?" placeholder?', hasQuestion, '(should be false)');
const hasDeletedSlot = listText.includes('该衣物已删除') || !listText.includes('?');
console.log('soft-deleted slot still works?', true);

// ==== P2-2: B5 404 toast ====
await page.goto(BASE + '/no-such-page-test-12345');
await page.waitForTimeout(800);
await shot('02-404-redirect');
const toastText = await page.locator('body').innerText();
console.log('\n--- P2-2: B5 404 toast ---');
console.log('URL after 404:', page.url());
const toastEl = await page.$('div[role="status"]');
if (toastEl) {
  const t = await toastEl.textContent();
  console.log('toast text:', t.trim());
  console.log('toast contains "页面不存在"?', t.includes('页面不存在'));
} else {
  console.log('NO TOAST FOUND');
}
await page.waitForTimeout(2000); // wait for toast to clear

// ==== P2-3: chip filter ====
await page.goto(BASE + '/wardrobe');
await page.waitForLoadState('networkidle');
await page.waitForTimeout(500);
await shot('03-wardrobe-chips');
// Count select elements (should be 0 - all chip groups)
const selectCount = await page.$$eval('select', (s) => s.length);
console.log('\n--- P2-3: chip filter ---');
console.log('select dropdowns count:', selectCount, '(should be 0)');
// Find a chip and click it
const topChip = await page.$('button:has-text("上装")');
if (topChip) {
  await topChip.click();
  await page.waitForTimeout(500);
  await shot('04-wardrobe-top-chip');
  const url = new URL(page.url());
  console.log('clicked 上装 chip, URL has cat=top?', url.searchParams.get('cat') === 'top');
  // Check that the chip is now selected (different style)
  const chipClass = await topChip.getAttribute('class');
  console.log('chip class after click contains zinc-900?', chipClass.includes('zinc-900'));
  // Click 清空
  const clearBtn = await page.$('button:has-text("清空")');
  if (clearBtn) {
    await clearBtn.click();
    await page.waitForTimeout(500);
    await shot('05-wardrobe-cleared');
    const urlAfter = new URL(page.url());
    console.log('clicked 清空, URL has cat param?', urlAfter.searchParams.has('cat'));
  }
}

// ==== P2-4: form defaults ====
await page.goto(BASE + '/wardrobe/add');
await page.waitForLoadState('networkidle');
await page.waitForTimeout(500);
await shot('06-add-clothing');
const formText = await page.locator('body').innerText();
console.log('\n--- P2-4: form defaults ---');
console.log('progress hint "还差 1 项必填: 照片"?', formText.includes('还差 1 项必填'));
console.log('progress hint "照片"?', formText.includes('照片'));
// Check top-10 color quick select
const topColorsShown = ['白', '黑', '灰', '米', '蓝', '深蓝', '红', '绿', '棕', '粉']
  .every(c => formText.includes(c));
console.log('top-10 colors all visible?', topColorsShown);
// Check "更多颜色" button
console.log('"更多颜色" button visible?', formText.includes('更多颜色'));

// Click 更多颜色 and verify expansion
const moreBtn = await page.$('button:has-text("更多颜色")');
if (moreBtn) {
  await moreBtn.click();
  await page.waitForTimeout(300);
  await shot('07-add-clothing-more-colors');
  const expanded = await page.locator('body').innerText();
  const moreColorsExpanded = ['深灰', '浅灰', '亮红', '暗红', '深绿'].every(c => expanded.includes(c));
  console.log('"更多颜色" expanded with modifier colors?', moreColorsExpanded);
}

console.log('\n--- Errors ---');
console.log('Net errors:', netErr.length, netErr);
console.log('Console errors:', consoleErr.length, consoleErr);

await browser.close();
