// Verify P1-B and P1-C with a fresh account (wardrobe = 0 items).
import { chromium } from 'playwright';

const BASE = 'http://127.0.0.1:5173';
const EMAIL = `p1verify_${Date.now()}@example.com`;
const PASS = 'P1verify2026!';

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 412, height: 915 } });
const page = await ctx.newPage();

const consoleErr = [];
page.on('console', (m) => { if (m.type() === 'error') consoleErr.push(m.text()); });
const netErr = [];
page.on('response', (r) => { if (r.status() >= 400 && r.url().includes('/api/')) netErr.push(`${r.status()} ${r.url()}`); });

async function shot(name) { await page.screenshot({ path: `.audit/p1-${name}.png`, fullPage: true }); }

// Register fresh account (3 fields: email, password, confirm)
await page.goto(BASE + '/register');
await page.waitForLoadState('networkidle');
await page.fill('input[type=email]', EMAIL);
const passwordInputs = await page.$$('input[type=password]');
await passwordInputs[0].fill(PASS);
await passwordInputs[1].fill(PASS);
await page.click('button[type=submit]');
await page.waitForURL((u) => !u.pathname.startsWith('/register'), { timeout: 12000 });
await page.waitForLoadState('networkidle');
await shot('01-home-empty');
const homeText = await page.locator('body').innerText();
console.log('--- HOME (empty wardrobe) ---');
console.log('contains "衣橱还是空的"?', homeText.includes('衣橱还是空的'));
console.log('contains "拍照录入第一件"?', homeText.includes('拍照录入第一件'));
console.log('plaza card has "先录入衣物"?', homeText.includes('先录入衣物'));

// Check TabBar on home
const tabbarOnHome = await page.$$eval('nav[aria-label="主导航"] a', as => as.map(a => a.textContent.trim()));
console.log('TabBar tabs on home:', tabbarOnHome);

// Recommend
await page.goto(BASE + '/recommend');
await page.waitForLoadState('networkidle');
await page.waitForTimeout(500);
await shot('02-recommend-empty');
const recText = await page.locator('body').innerText();
console.log('\n--- RECOMMEND (empty wardrobe) ---');
console.log('contains "衣橱里还差"?', recText.includes('衣橱里还差'));
console.log('contains "上装 / 下装 / 鞋"?', recText.includes('上装'));
console.log('contains "下装"?', recText.includes('下装'));
console.log('contains "鞋"?', recText.includes('鞋'));
const submitBtn = await page.$('button:has-text("推荐"):not(:has-text("推荐中"))');
if (submitBtn) {
  const disabled = await submitBtn.isDisabled();
  console.log('推荐 button disabled?', disabled);
}
const tabbarOnRec = await page.$$eval('nav[aria-label="主导航"] a', as => as.map(a => a.textContent.trim()));
console.log('TabBar tabs on recommend:', tabbarOnRec);

// Click tabbar to navigate
await page.click('nav[aria-label="主导航"] a:has-text("衣橱")');
await page.waitForLoadState('networkidle');
console.log('clicked 衣橱 tab, URL=', page.url());

// Login (guest) page should not have tabbar
await ctx.clearCookies();
await page.goto(BASE + '/login');
await page.waitForLoadState('networkidle');
await shot('03-login');
const loginTabbar = await page.$$('nav[aria-label="主导航"]');
console.log('\n--- LOGIN page ---');
console.log('TabBar on login? (should be 0):', loginTabbar.length);

console.log('\n--- Errors ---');
console.log('Net errors:', netErr.length, netErr);
console.log('Console errors:', consoleErr.length, consoleErr);

await browser.close();
