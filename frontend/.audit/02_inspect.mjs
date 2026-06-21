// Inspect actual page structure for the things the audit script was clicking
import { chromium } from 'playwright';
import { deflateSync, crc32 } from 'node:zlib';

function png(r, g, b) {
  const tagData = (tag, data) => {
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length, 0);
    const td = Buffer.concat([Buffer.from(tag), data]);
    const crc = Buffer.alloc(4); crc.writeUInt32BE(crc32(td), 0);
    return Buffer.concat([len, td, crc]);
  };
  const sig = Buffer.from([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]);
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(1, 0); ihdr.writeUInt32BE(1, 4); ihdr[8] = 8; ihdr[9] = 2; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;
  const raw = Buffer.concat([Buffer.from([0]), Buffer.from([r, g, b])]);
  const idat = deflateSync(raw);
  return Buffer.concat([sig, tagData('IHDR', ihdr), tagData('IDAT', idat), tagData('IEND', Buffer.alloc(0))]);
}

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 412, height: 915 } });
const page = await ctx.newPage();

// log in
await page.goto('http://127.0.0.1:5173/login');
await page.waitForLoadState('networkidle');
await page.fill('input[type=email]', 'tester@example.com');
await page.fill('input[type=password]', 'Tester2026!');
await page.click('button[type=submit]');
await page.waitForURL((u) => !u.pathname.startsWith('/login'), { timeout: 8000 });
await page.waitForLoadState('networkidle');

// inspect /wardrobe/add
await page.goto('http://127.0.0.1:5173/wardrobe/add');
await page.waitForLoadState('networkidle');

// dump interactive elements
const elements = await page.evaluate(() => {
  const out = [];
  for (const el of document.querySelectorAll('button, input, textarea, select, [role=button], a[href]')) {
    const t = (el.textContent || '').trim().slice(0, 40);
    const ph = el.placeholder || '';
    const ty = el.type || el.tagName;
    out.push({ kind: el.tagName + (ty ? `[${ty}]` : ''), text: t, ph, disabled: el.disabled, name: el.name });
  }
  return out;
});
console.log('=== /wardrobe/add interactive elements ===');
for (const e of elements) console.log(`  ${e.kind.padEnd(15)} text="${e.text}" ph="${e.ph}" name="${e.name}" dis=${e.disabled}`);

// add an item via UI
console.log('\n=== trying to add white T-shirt via UI ===');
const nameInput = await page.$('input[placeholder*="起个名字"]');
if (nameInput) await nameInput.fill('白T恤');
const fileInput = await page.$('input[type=file]');
if (fileInput) await fileInput.setInputFiles({ name: 'top.png', mimeType: 'image/png', buffer: png(245, 245, 245) });
await page.waitForTimeout(500);
// check button text
const allBtns = await page.$$eval('button', bs => bs.map(b => ({ text: b.textContent.trim().slice(0, 30), disabled: b.disabled })));
console.log('all buttons after fill:', JSON.stringify(allBtns, null, 2));

// Try submit
const submit = await page.$('button[type=submit]');
if (submit) {
  const before = { text: (await submit.textContent()).trim(), disabled: await submit.isDisabled() };
  console.log('submit before click:', before);
  if (!before.disabled) {
    await submit.click();
    await page.waitForLoadState('networkidle');
    await page.waitForTimeout(1000);
  }
}
console.log('URL after submit:', page.url());

// Now check wardrobe
await page.goto('http://127.0.0.1:5173/wardrobe');
await page.waitForLoadState('networkidle');
const cards = await page.$$eval('a[href*="/wardrobe/"]', as => as.map(a => ({ href: a.getAttribute('href'), text: a.textContent.trim().slice(0, 30) })));
console.log('wardrobe links:', JSON.stringify(cards.slice(0, 10), null, 2));

// Inspect outfit create
await page.goto('http://127.0.0.1:5173/outfits/new');
await page.waitForLoadState('networkidle');
const outBtns = await page.$$eval('button', bs => bs.map(b => ({ text: b.textContent.trim().slice(0, 30), disabled: b.disabled })));
console.log('\n=== /outfits/new buttons ===');
for (const b of outBtns) console.log(`  "${b.text}" dis=${b.disabled}`);

await browser.close();
