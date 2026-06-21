import { test, expect, request, type Page } from "@playwright/test";

/**
 * E2E seam for issue 12 — outfit public-to-plaza (publish / unpublish
 * / copy-count).
 *
 * Scope (issue 12 only — plaza browse + copy UI lives in issue 13):
 *   - POST /outfits/{id}/publish happy path + already-published 400
 *   - POST /outfits/{id}/unpublish happy path + not-published 400
 *   - GET /outfits/{id}/copy-count owner-only access
 *   - Cross-user 404 on all three endpoints
 *   - Publish with soft-deleted item → 400
 *   - UI: switch ON → modal → confirm → success toast + switch state
 *   - UI: switch OFF → direct unpublish + toast
 *   - UI: copy-count chip renders "被复制 0 次" by default
 *
 * Plaza browse + "复制这套搭配" copy row insertion is owned by issue 13,
 * so this file does NOT verify copy-count growing on a real copy.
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

/**
 * Append marker bytes to the base PNG so two items in the same wardrobe
 * don't collide on `image_hash` (per-user dedupe). The frontend never
 * renders these bytes.
 */
function makePng(seed: number): Buffer {
  return Buffer.concat([TINY_PNG, Buffer.from([0x00, seed & 0xff, (seed >> 8) & 0xff])]);
}

async function newAuthedApiCtx(page: Page) {
  const apiCtx = await request.newContext({
    baseURL: "http://localhost:8000",
    storageState: await page.context().storageState(),
  });
  await apiCtx.get("/auth/csrf");
  return apiCtx;
}

async function seedItem(
  apiCtx: Awaited<ReturnType<typeof request.newContext>>,
  name: string,
  category: string,
  seed: number,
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
      color_primary: "白",
      seasons: "spring,summer",
      thickness: "1",
    },
  });
  expect(res.status(), `seed ${name}`).toBe(201);
  const body = await res.json();
  return body.id;
}

async function seedOutfit(
  apiCtx: Awaited<ReturnType<typeof request.newContext>>,
  itemIds: string[],
  name = "测试搭配",
): Promise<string> {
  const res = await apiCtx.post("/outfits", {
    data: { name, item_ids: itemIds, occasion: "休闲", seasons: ["spring"] },
  });
  expect(res.status(), "seed outfit").toBe(201);
  const body = await res.json();
  return body.id;
}

// ---------- API: publish ----------

test.describe("issue 12.1 — publish / unpublish / copy-count endpoints", () => {
  test("publish happy path: outfit becomes public + published_at is set", async ({ page }) => {
    const email = uniqueEmail("pub-happy");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await newAuthedApiCtx(page);
    const itemId = await seedItem(apiCtx, "上衣A", "top", 1);
    const outfitId = await seedOutfit(apiCtx, [itemId]);

    const res = await apiCtx.post(`/outfits/${outfitId}/publish`);
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(body.is_public).toBe(true);
    expect(body.published_at).toBeTruthy();

    // GET /outfits/{id} echoes the same state.
    const getRes = await apiCtx.get(`/outfits/${outfitId}`);
    const got = await getRes.json();
    expect(got.is_public).toBe(true);
    expect(got.published_at).toBe(body.published_at);
  });

  test("publish twice → 400 already published, published_at preserved", async ({ page }) => {
    const email = uniqueEmail("pub-twice");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await newAuthedApiCtx(page);
    const itemId = await seedItem(apiCtx, "上衣B", "top", 2);
    const outfitId = await seedOutfit(apiCtx, [itemId]);

    const first = await apiCtx.post(`/outfits/${outfitId}/publish`);
    expect(first.status()).toBe(200);
    const firstBody = await first.json();

    const second = await apiCtx.post(`/outfits/${outfitId}/publish`);
    expect(second.status()).toBe(400);
    const errBody = await second.json();
    expect(errBody.detail).toContain("already published");

    // The timestamp is preserved — no silent overwrite.
    const check = await apiCtx.get(`/outfits/${outfitId}`);
    const got = await check.json();
    expect(got.published_at).toBe(firstBody.published_at);
  });

  test("unpublish happy: clears is_public + published_at", async ({ page }) => {
    const email = uniqueEmail("unpub-happy");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await newAuthedApiCtx(page);
    const itemId = await seedItem(apiCtx, "上衣C", "top", 3);
    const outfitId = await seedOutfit(apiCtx, [itemId]);
    await apiCtx.post(`/outfits/${outfitId}/publish`);

    const res = await apiCtx.post(`/outfits/${outfitId}/unpublish`);
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(body.is_public).toBe(false);
    expect(body.published_at).toBeNull();
  });

  test("unpublish when not published → 400 not published", async ({ page }) => {
    const email = uniqueEmail("unpub-400");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await newAuthedApiCtx(page);
    const itemId = await seedItem(apiCtx, "上衣D", "top", 4);
    const outfitId = await seedOutfit(apiCtx, [itemId]);

    const res = await apiCtx.post(`/outfits/${outfitId}/unpublish`);
    expect(res.status()).toBe(400);
    const err = await res.json();
    expect(err.detail).toContain("not published");
  });

  test("cross-user publish → 404", async ({ page }) => {
    // Owner
    const ownerEmail = uniqueEmail("owner");
    await registerAndLogin(page, ownerEmail, "longenoughpw1");
    const ownerCtx = await newAuthedApiCtx(page);
    const itemId = await seedItem(ownerCtx, "上衣E", "top", 5);
    const outfitId = await seedOutfit(ownerCtx, [itemId]);

    // Log out the owner, register a second user in the same browser
    // context, then attempt to publish.
    await page.goto("/login");
    await page.getByPlaceholder("you@example.com").fill(ownerEmail);
    await page.getByPlaceholder("至少 8 位").fill("longenoughpw1");
    await page.getByRole("button", { name: /登录/ }).click();

    const intruderEmail = uniqueEmail("intruder");
    await page.goto("/register");
    await page.getByPlaceholder("you@example.com").fill(intruderEmail);
    await page.getByPlaceholder("至少 8 位").fill("longenoughpw1");
    await page.getByPlaceholder("再输入一次").fill("longenoughpw1");
    await page.getByRole("button", { name: /创建账号/ }).click();
    await expect(page).toHaveURL("/");

    const intruderCtx = await newAuthedApiCtx(page);
    const res = await intruderCtx.post(`/outfits/${outfitId}/publish`);
    expect(res.status()).toBe(404);
  });

  test("cross-user unpublish → 404", async ({ page }) => {
    const ownerEmail = uniqueEmail("ownerU");
    await registerAndLogin(page, ownerEmail, "longenoughpw1");
    const ownerCtx = await newAuthedApiCtx(page);
    const itemId = await seedItem(ownerCtx, "上衣F", "top", 6);
    const outfitId = await seedOutfit(ownerCtx, [itemId]);
    await ownerCtx.post(`/outfits/${outfitId}/publish`);

    // Swap session.
    await page.goto("/login");
    await page.getByPlaceholder("you@example.com").fill(ownerEmail);
    await page.getByPlaceholder("至少 8 位").fill("longenoughpw1");
    await page.getByRole("button", { name: /登录/ }).click();

    const intruderEmail = uniqueEmail("intruderU");
    await page.goto("/register");
    await page.getByPlaceholder("you@example.com").fill(intruderEmail);
    await page.getByPlaceholder("至少 8 位").fill("longenoughpw1");
    await page.getByPlaceholder("再输入一次").fill("longenoughpw1");
    await page.getByRole("button", { name: /创建账号/ }).click();
    await expect(page).toHaveURL("/");

    const intruderCtx = await newAuthedApiCtx(page);
    const res = await intruderCtx.post(`/outfits/${outfitId}/unpublish`);
    expect(res.status()).toBe(404);

    // Owner still public (intruder's 404 didn't touch the row).
    const ownerCheck = await ownerCtx.get(`/outfits/${outfitId}`);
    const got = await ownerCheck.json();
    expect(got.is_public).toBe(true);
  });

  test("publish with soft-deleted item → 400", async ({ page }) => {
    const email = uniqueEmail("soft-del-item");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await newAuthedApiCtx(page);

    // Seed two items, build an outfit referencing both.
    const itemA = await seedItem(apiCtx, "上衣G", "top", 7);
    const itemB = await seedItem(apiCtx, "下装G", "bottom", 8);
    const outfitId = await seedOutfit(apiCtx, [itemA, itemB]);

    // Soft-delete itemB via DELETE /clothing-items/{id}.
    const del = await apiCtx.delete(`/clothing-items/${itemB}`);
    expect(del.status()).toBe(200);

    const res = await apiCtx.post(`/outfits/${outfitId}/publish`);
    expect(res.status()).toBe(400);
    const err = await res.json();
    expect(err.detail).toContain("soft-deleted");
  });
});

// ---------- API: copy-count ----------

test.describe("issue 12.1 — copy-count endpoint", () => {
  test("returns 0 for an outfit with no copies", async ({ page }) => {
    const email = uniqueEmail("cc-zero");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await newAuthedApiCtx(page);
    const itemId = await seedItem(apiCtx, "上衣H", "top", 9);
    const outfitId = await seedOutfit(apiCtx, [itemId]);

    const res = await apiCtx.get(`/outfits/${outfitId}/copy-count`);
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(body.count).toBe(0);
  });

  test("returns 0 even before publish (owner-only endpoint)", async ({ page }) => {
    const email = uniqueEmail("cc-pre");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await newAuthedApiCtx(page);
    const itemId = await seedItem(apiCtx, "上衣I", "top", 10);
    const outfitId = await seedOutfit(apiCtx, [itemId]);

    // Don't publish — endpoint should still answer (0), not 404.
    const res = await apiCtx.get(`/outfits/${outfitId}/copy-count`);
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(body.count).toBe(0);
  });

  test("cross-user copy-count → 404", async ({ page }) => {
    const ownerEmail = uniqueEmail("ownerCC");
    await registerAndLogin(page, ownerEmail, "longenoughpw1");
    const ownerCtx = await newAuthedApiCtx(page);
    const itemId = await seedItem(ownerCtx, "上衣J", "top", 11);
    const outfitId = await seedOutfit(ownerCtx, [itemId]);

    // Swap session.
    await page.goto("/login");
    await page.getByPlaceholder("you@example.com").fill(ownerEmail);
    await page.getByPlaceholder("至少 8 位").fill("longenoughpw1");
    await page.getByRole("button", { name: /登录/ }).click();

    const intruderEmail = uniqueEmail("intruderCC");
    await page.goto("/register");
    await page.getByPlaceholder("you@example.com").fill(intruderEmail);
    await page.getByPlaceholder("至少 8 位").fill("longenoughpw1");
    await page.getByPlaceholder("再输入一次").fill("longenoughpw1");
    await page.getByRole("button", { name: /创建账号/ }).click();
    await expect(page).toHaveURL("/");

    const intruderCtx = await newAuthedApiCtx(page);
    const res = await intruderCtx.get(`/outfits/${outfitId}/copy-count`);
    expect(res.status()).toBe(404);
  });
});

// ---------- UI ----------

test.describe("issue 12.2 — publish toggle UI", () => {
  test("switch OFF → modal → confirm → ON + success toast", async ({ page }) => {
    const email = uniqueEmail("ui-toggle-on");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await newAuthedApiCtx(page);
    const itemId = await seedItem(apiCtx, "上衣K", "top", 12);
    const outfitId = await seedOutfit(apiCtx, [itemId]);

    await page.goto(`/outfits/${outfitId}/edit`);
    // Wait for the toggle to appear (post-load).
    const toggle = page.getByTestId("publish-toggle");
    await expect(toggle).toBeVisible();
    await expect(toggle).toHaveAttribute("aria-checked", "false");

    await toggle.click();
    // Modal pops.
    await expect(page.getByRole("dialog", { name: "公开到灵感广场?" })).toBeVisible();
    await expect(
      page.getByText("一旦被复制,原作者后续修改不会影响已复制的版本。"),
    ).toBeVisible();

    await page.getByRole("button", { name: "确认公开" }).click();

    // Modal closes, toggle flips, toast appears.
    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(toggle).toHaveAttribute("aria-checked", "true");
    await expect(page.getByText("已公开")).toBeVisible();

    // Server-side confirmation via the API we own.
    const check = await apiCtx.get(`/outfits/${outfitId}`);
    const got = await check.json();
    expect(got.is_public).toBe(true);
  });

  test("switch ON → OFF directly → toast 已收回 (no modal)", async ({ page }) => {
    const email = uniqueEmail("ui-toggle-off");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await newAuthedApiCtx(page);
    const itemId = await seedItem(apiCtx, "上衣L", "top", 13);
    const outfitId = await seedOutfit(apiCtx, [itemId]);
    // Pre-publish via API so the toggle starts ON.
    await apiCtx.post(`/outfits/${outfitId}/publish`);

    await page.goto(`/outfits/${outfitId}/edit`);
    const toggle = page.getByTestId("publish-toggle");
    await expect(toggle).toHaveAttribute("aria-checked", "true");

    await toggle.click();

    // No modal — unpublish is reversible, runs immediately.
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(toggle).toHaveAttribute("aria-checked", "false");
    await expect(page.getByText("已收回")).toBeVisible();

    const check = await apiCtx.get(`/outfits/${outfitId}`);
    const got = await check.json();
    expect(got.is_public).toBe(false);
  });

  test("modal cancel / backdrop click → no API call", async ({ page }) => {
    const email = uniqueEmail("ui-modal-cancel");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await newAuthedApiCtx(page);
    const itemId = await seedItem(apiCtx, "上衣M", "top", 14);
    const outfitId = await seedOutfit(apiCtx, [itemId]);

    await page.goto(`/outfits/${outfitId}/edit`);
    const toggle = page.getByTestId("publish-toggle");

    await toggle.click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.getByRole("button", { name: "取消" }).click();
    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(toggle).toHaveAttribute("aria-checked", "false");

    // Server still says private.
    const check = await apiCtx.get(`/outfits/${outfitId}`);
    const got = await check.json();
    expect(got.is_public).toBe(false);
  });

  test("copy-count chip renders '被复制 0 次' for a fresh outfit", async ({ page }) => {
    const email = uniqueEmail("ui-cc-zero");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await newAuthedApiCtx(page);
    const itemId = await seedItem(apiCtx, "上衣N", "top", 15);
    const outfitId = await seedOutfit(apiCtx, [itemId]);

    await page.goto(`/outfits/${outfitId}/edit`);
    const chip = page.getByTestId("copy-count-chip");
    await expect(chip).toBeVisible();
    await expect(chip).toContainText("被复制 0 次");
  });
});