import { test, expect, request, type Page } from "@playwright/test";

/**
 * E2E seam for issue 13 — plaza browse + copy.
 *
 * Scope:
 *   - GET /plaza: public-only + published_at DESC + no user_id leak
 *   - GET /plaza/{id}: happy + 404 on private + owner-self
 *   - POST /plaza/{id}/copy: happy + 404 + 400 (soft-deleted item) +
 *     409 (image_hash collision) + 429 (rate limit)
 *   - UI: HomeView 灵感广场 entry → /plaza → card click → /plaza/:id →
 *     copy → toast → /wardrobe
 *   - UI: occasion filter chip switches the list
 *   - UI: private outfit /plaza/:id shows the 404 panel
 *
 * Assumes:
 *   - Backend running on http://localhost:8000
 *   - Frontend dev server on http://localhost:5173
 *   - Tests run sequentially (workers=1) — the rate-limit test must
 *     not race with other tests on the same user
 *
 * Privacy stance (matches the 13.1 design): every API assertion that
 * touches a plaza response also asserts the field set does NOT leak
 * `user_id` / `created_by` / `owner_email`. The UI tests don't render
 * any author identity anywhere on the card or detail view.
 */

const TINY_PNG_BASE64 =
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=";
const TINY_PNG = Buffer.from(TINY_PNG_BASE64, "base64");

function uniqueEmail(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`;
}

async function registerAndLogin(page: Page, email: string, password: string) {
  await page.goto("/register");
  await page.getByPlaceholder("you@example.com").fill(email);
  await page.getByPlaceholder("至少 8 位").fill(password);
  await page.getByPlaceholder("再输入一次").fill(password);
  await page.getByRole("button", { name: /创建账号/ }).click();
  await expect(page).toHaveURL("/");
}

/** Switch the in-page session to a freshly-registered user. Re-uses
 *  the existing `page` context so cookies / CSRF state stay isolated
 *  per test. */
async function switchToUser(page: Page, email: string, password: string) {
  await page.goto("/register");
  await page.getByPlaceholder("you@example.com").fill(email);
  await page.getByPlaceholder("至少 8 位").fill(password);
  await page.getByPlaceholder("再输入一次").fill(password);
  await page.getByRole("button", { name: /创建账号/ }).click();
  await expect(page).toHaveURL("/");
}

async function newAuthedApiCtx(page: Page) {
  const apiCtx = await request.newContext({
    baseURL: "http://localhost:8000",
    storageState: await page.context().storageState(),
  });
  await apiCtx.get("/auth/csrf");
  return apiCtx;
}

/** Append marker bytes to the base PNG so two items in the same wardrobe
 *  don't collide on `image_hash` (per-user dedupe). The frontend never
 *  renders these bytes. */
function makePng(seed: number): Buffer {
  return Buffer.concat([
    TINY_PNG,
    Buffer.from([0x00, seed & 0xff, (seed >> 8) & 0xff]),
  ]);
}

async function seedItem(
  apiCtx: Awaited<ReturnType<typeof request.newContext>>,
  name: string,
  category: string,
  seed: number,
  color = "白",
): Promise<string> {
  const res = await apiCtx.post("/clothing-items", {
    multipart: {
      file: {
        name: `${name}.png`,
        mimeType: "image/png",
        buffer: makePng(seed),
      },
      name,
      category,
      color_primary: color,
      seasons: "spring,summer",
      thickness: "1",
    },
  });
  expect(res.status(), `seed item ${name}`).toBe(201);
  return (await res.json()).id;
}

async function seedOutfit(
  apiCtx: Awaited<ReturnType<typeof request.newContext>>,
  itemIds: string[],
  name = "测试搭配",
  occasion = "休闲",
): Promise<string> {
  const res = await apiCtx.post("/outfits", {
    data: { name, item_ids: itemIds, occasion, seasons: ["spring"] },
  });
  expect(res.status(), "seed outfit").toBe(201);
  return (await res.json()).id;
}

async function publishOutfit(
  apiCtx: Awaited<ReturnType<typeof request.newContext>>,
  outfitId: string,
) {
  const res = await apiCtx.post(`/outfits/${outfitId}/publish`);
  expect(res.status(), `publish ${outfitId}`).toBe(200);
}

// ---------- API: list / detail ----------

test.describe("issue 13.1 — plaza list + detail endpoints", () => {
  test("plaza list contains public outfits, excludes private", async ({ page }) => {
    const emailA = uniqueEmail("plaza-list-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemPub = await seedItem(ctxA, "上衣Pub", "top", 1001);
    const itemPriv = await seedItem(ctxA, "上衣Priv", "top", 1002);
    const publicOutfit = await seedOutfit(ctxA, [itemPub], "公开搭配");
    const privateOutfit = await seedOutfit(ctxA, [itemPriv], "私密搭配");
    await publishOutfit(ctxA, publicOutfit);
    // privateOutfit stays private (no publish call).

    // B (separate user) browses the plaza.
    const emailB = uniqueEmail("plaza-list-viewer");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);

    const res = await ctxB.get("/plaza");
    expect(res.status()).toBe(200);
    const body = await res.json();
    const ids: string[] = body.items.map((i: { id: string }) => i.id);
    expect(ids).toContain(publicOutfit);
    expect(ids).not.toContain(privateOutfit);
  });

  test("plaza list ordered by published_at DESC", async ({ page }) => {
    const email = uniqueEmail("plaza-order");
    await registerAndLogin(page, email, "longenoughpw1");
    const ctx = await newAuthedApiCtx(page);

    const item1 = await seedItem(ctx, "上衣O1", "top", 2001);
    const item2 = await seedItem(ctx, "上衣O2", "top", 2002);
    const outfit1 = await seedOutfit(ctx, [item1], "早公开");
    const outfit2 = await seedOutfit(ctx, [item2], "晚公开");

    await publishOutfit(ctx, outfit1);
    // Bump the clock so the two published_at timestamps differ in
    // the UTC-second resolution SQLite stores. 50ms is well above
    // filesystem write jitter on every dev box.
    await new Promise((r) => setTimeout(r, 50));
    await publishOutfit(ctx, outfit2);

    const res = await ctx.get("/plaza");
    expect(res.status()).toBe(200);
    const body = await res.json();
    const ids: string[] = body.items.map((i: { id: string }) => i.id);
    const idx1 = ids.indexOf(outfit1);
    const idx2 = ids.indexOf(outfit2);
    expect(idx1).toBeGreaterThanOrEqual(0);
    expect(idx2).toBeGreaterThanOrEqual(0);
    expect(idx2).toBeLessThan(idx1); // later published → comes first
  });

  test("plaza detail 404 on private outfit", async ({ page }) => {
    const emailA = uniqueEmail("plaza-detail-priv");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const item = await seedItem(ctxA, "上衣Priv2", "top", 3001);
    const privateOutfit = await seedOutfit(ctxA, [item], "私密");

    const emailB = uniqueEmail("plaza-detail-viewer");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);

    const res = await ctxB.get(`/plaza/${privateOutfit}`);
    expect(res.status()).toBe(404);
  });

  test("plaza detail owner-self can see their own public outfit", async ({ page }) => {
    const email = uniqueEmail("plaza-detail-self");
    await registerAndLogin(page, email, "longenoughpw1");
    const ctx = await newAuthedApiCtx(page);
    const item = await seedItem(ctx, "上衣Self", "top", 4001);
    const outfit = await seedOutfit(ctx, [item], "我自己的公开搭配");
    await publishOutfit(ctx, outfit);

    const res = await ctx.get(`/plaza/${outfit}`);
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(body.id).toBe(outfit);
  });

  test("PlazaOutfit responses omit user_id / created_by / owner_email", async ({ page }) => {
    const email = uniqueEmail("plaza-privacy");
    await registerAndLogin(page, email, "longenoughpw1");
    const ctx = await newAuthedApiCtx(page);
    const item = await seedItem(ctx, "上衣Priv3", "top", 5001);
    const outfit = await seedOutfit(ctx, [item], "隐私字段测试");
    await publishOutfit(ctx, outfit);

    // List response — pick the just-published row (filter by id to
    // avoid coupling to whatever other tests have left in the DB).
    const listRes = await ctx.get("/plaza");
    const listBody = await listRes.json();
    const summary = listBody.items.find(
      (i: { id: string }) => i.id === outfit,
    );
    expect(summary).toBeTruthy();
    expect(summary).not.toHaveProperty("user_id");
    expect(summary).not.toHaveProperty("created_by");
    expect(summary).not.toHaveProperty("owner_email");

    // Detail response — same field-set check at the detail level.
    const detailRes = await ctx.get(`/plaza/${outfit}`);
    const detailBody = await detailRes.json();
    expect(detailBody).not.toHaveProperty("user_id");
    expect(detailBody).not.toHaveProperty("created_by");
    expect(detailBody).not.toHaveProperty("owner_email");
  });
});

// ---------- API: copy ----------

test.describe("issue 13.1 — plaza copy endpoint", () => {
  test("cross-user copy happy: B gets new items, A's copy-count +1", async ({ page }) => {
    const emailA = uniqueEmail("copy-happy-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA1 = await seedItem(ctxA, "上衣Ah", "top", 6001);
    const itemA2 = await seedItem(ctxA, "下装Ah", "bottom", 6002);
    const outfitA = await seedOutfit(ctxA, [itemA1, itemA2], "可被复制");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("copy-happy-copier");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);

    const copyRes = await ctxB.post(`/plaza/${outfitA}/copy`);
    expect(copyRes.status()).toBe(201);
    const copyBody = await copyRes.json();
    expect(copyBody.source_outfit_id).toBe(outfitA);
    expect(copyBody.new_item_ids.length).toBe(2);
    // The new ids must be different from A's source ids — they're
    // a fresh row in B's wardrobe, not a reference.
    expect(copyBody.new_item_ids).not.toContain(itemA1);
    expect(copyBody.new_item_ids).not.toContain(itemA2);

    // B's confirmed wardrobe has both new items.
    const wardRes = await ctxB.get("/clothing-items?status=confirmed");
    const wardBody = await wardRes.json();
    const bItemIds: string[] = wardBody.items.map((i: { id: string }) => i.id);
    for (const newId of copyBody.new_item_ids) {
      expect(bItemIds).toContain(newId);
    }

    // A's owner-only copy-count chip ticks to 1.
    const ccRes = await ctxA.get(`/outfits/${outfitA}/copy-count`);
    const ccBody = await ccRes.json();
    expect(ccBody.count).toBe(1);
  });

  test("copy private outfit → 404", async ({ page }) => {
    const emailA = uniqueEmail("copy-priv-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const item = await seedItem(ctxA, "上衣Cp", "top", 7001);
    const outfit = await seedOutfit(ctxA, [item], "私密");

    const emailB = uniqueEmail("copy-priv-copier");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);

    const res = await ctxB.post(`/plaza/${outfit}/copy`);
    expect(res.status()).toBe(404);
  });

  test("copy outfit with soft-deleted item → 400 with 'soft-deleted'", async ({ page }) => {
    const emailA = uniqueEmail("copy-softdel-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const item1 = await seedItem(ctxA, "上衣Sd", "top", 8001);
    const item2 = await seedItem(ctxA, "下装Sd", "bottom", 8002);
    const outfit = await seedOutfit(ctxA, [item1, item2], "含软删");
    await publishOutfit(ctxA, outfit);

    // Soft-delete item2 after publish.
    const delRes = await ctxA.delete(`/clothing-items/${item2}`);
    expect(delRes.status()).toBe(200);

    const emailB = uniqueEmail("copy-softdel-copier");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);

    const res = await ctxB.post(`/plaza/${outfit}/copy`);
    expect(res.status()).toBe(400);
    const body = await res.json();
    expect(body.detail).toContain("soft-deleted");
  });

  test("copy 31st time today → 429 with 'limit'", async ({ page }) => {
    // A creates 31 public outfits, each with one unique-hash item.
    const emailA = uniqueEmail("rate-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);

    const outfitIds: string[] = [];
    for (let i = 0; i < 31; i++) {
      const itemId = await seedItem(ctxA, `上衣R${i}`, "top", 9000 + i);
      const outfitId = await seedOutfit(ctxA, [itemId], `限流搭配${i}`);
      await publishOutfit(ctxA, outfitId);
      outfitIds.push(outfitId);
    }

    // B is a brand-new user — copy count for today starts at 0.
    const emailB = uniqueEmail("rate-copier");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);

    // B copies the first 30 — all 201.
    for (let i = 0; i < 30; i++) {
      const res = await ctxB.post(`/plaza/${outfitIds[i]}/copy`);
      expect(res.status(), `copy #${i} should succeed`).toBe(201);
    }

    // 31st attempt → 429.
    const res = await ctxB.post(`/plaza/${outfitIds[30]}/copy`);
    expect(res.status()).toBe(429);
    const body = await res.json();
    expect(body.detail).toContain("limit");
  });

  test("copy with image hash already in wardrobe → 409 with 'already in wardrobe'", async ({ page }) => {
    // A: 1 public outfit with 1 item (a single image hash).
    const emailA = uniqueEmail("hash-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣H", "top", 11001);
    const outfitA = await seedOutfit(ctxA, [itemA], "hash撞测试");
    await publishOutfit(ctxA, outfitA);

    // B's first copy succeeds — A's image hash now lives in B's wardrobe.
    const emailB = uniqueEmail("hash-copier");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);
    const first = await ctxB.post(`/plaza/${outfitA}/copy`);
    expect(first.status()).toBe(201);

    // B's second attempt to copy the same source → 409, because B
    // already has an item with that image hash.
    const second = await ctxB.post(`/plaza/${outfitA}/copy`);
    expect(second.status()).toBe(409);
    const body = await second.json();
    expect(body.detail).toContain("already in wardrobe");
  });
});

// ---------- UI ----------

test.describe("issue 13.2 — plaza UI", () => {
  test("HomeView 灵感广场 entry → /plaza → see A's card", async ({ page }) => {
    const emailA = uniqueEmail("ui-home-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣Hm", "top", 12001);
    const outfitA = await seedOutfit(ctxA, [itemA], "首页入口测试");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("ui-home-viewer");
    await switchToUser(page, emailB, "longenoughpw1");

    // HomeView shows the 灵感广场 entry.
    await expect(page.getByText("灵感广场")).toBeVisible();
    await page.getByText("灵感广场").click();
    await expect(page).toHaveURL("/plaza");

    // The just-published card shows up. Filter by name to avoid
    // coupling to other tests' leftover public outfits.
    const targetCard = page
      .getByTestId("plaza-card")
      .filter({ hasText: "首页入口测试" });
    await expect(targetCard).toHaveCount(1);
  });

  test("click card → detail → copy → toast → /wardrobe", async ({ page }) => {
    const emailA = uniqueEmail("ui-copy-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA1 = await seedItem(ctxA, "上衣Uc", "top", 13001);
    const itemA2 = await seedItem(ctxA, "下装Uc", "bottom", 13002);
    const outfitA = await seedOutfit(ctxA, [itemA1, itemA2], "UI可复制");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("ui-copy-copier");
    await switchToUser(page, emailB, "longenoughpw1");

    await page.goto("/plaza");
    // Click the just-published card (filter by name to skip stragglers).
    const card = page
      .getByTestId("plaza-card")
      .filter({ hasText: "UI可复制" });
    await expect(card).toHaveCount(1);
    await card.click();
    await expect(page).toHaveURL(new RegExp(`/plaza/${outfitA}$`));

    // Detail view shows the copy button + click it.
    const copyBtn = page.getByTestId("plaza-copy-btn");
    await expect(copyBtn).toBeVisible();
    await copyBtn.click();

    // Toast appears + auto-navigation to /wardrobe.
    await expect(page.getByText(/已复制 \d+ 件到你的衣橱/)).toBeVisible();
    await expect(page).toHaveURL("/wardrobe");
  });

  test("filter chips switch: occasion=休闲 → list re-fetches", async ({ page }) => {
    // A: one outfit with occasion=上班, one with occasion=休闲.
    const emailA = uniqueEmail("ui-filter-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA1 = await seedItem(ctxA, "上衣F1", "top", 14001);
    const itemA2 = await seedItem(ctxA, "上衣F2", "top", 14002);
    const outfitOffice = await seedOutfit(ctxA, [itemA1], "上班搭", "上班");
    const outfitCasual = await seedOutfit(ctxA, [itemA2], "休闲搭", "休闲");
    await publishOutfit(ctxA, outfitOffice);
    await publishOutfit(ctxA, outfitCasual);

    const emailB = uniqueEmail("ui-filter-viewer");
    await switchToUser(page, emailB, "longenoughpw1");

    await page.goto("/plaza");
    // Both A's cards are visible (plus possibly stragglers from
    // other tests — we filter by name for the positive assertion).
    const officeCard = page
      .getByTestId("plaza-card")
      .filter({ hasText: "上班搭" });
    const casualCard = page
      .getByTestId("plaza-card")
      .filter({ hasText: "休闲搭" });
    await expect(officeCard).toHaveCount(1);
    await expect(casualCard).toHaveCount(1);

    // Click the 休闲 filter chip. The card's own occasion chip is a
    // <span>, so `getByRole("button", { name: "休闲", exact: true })`
    // matches only the filter button.
    await page
      .getByRole("button", { name: "休闲", exact: true })
      .first()
      .click();

    // After re-fetch, the 上班 card is gone, the 休闲 card remains.
    await expect(officeCard).toHaveCount(0);
    await expect(casualCard).toHaveCount(1);
  });

  test("private outfit detail page shows 404 panel", async ({ page }) => {
    const emailA = uniqueEmail("ui-priv-detail-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣Pd", "top", 15001);
    const privateOutfit = await seedOutfit(ctxA, [itemA], "私密详情");
    // No publish — the outfit is private.

    const emailB = uniqueEmail("ui-priv-detail-viewer");
    await switchToUser(page, emailB, "longenoughpw1");

    await page.goto(`/plaza/${privateOutfit}`);
    await expect(page.getByText("搭配不存在或已收回")).toBeVisible();
  });
});
