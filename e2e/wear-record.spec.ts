import { test, expect, request, type Page } from "@playwright/test";

/**
 * E2E seam for issue 06 — wear record mark / history / 最近穿过 badge.
 *
 *   register → seed 1 item via API
 *           → create single-item outfit via the API (the "用户从衣橱选 1 件" path)
 *           → POST /wear-records for today
 *           → /wear/history shows the new record
 *           → /wardrobe shows the "最近穿过" badge on the item
 *
 * Plus:
 *   - 422 when outfit_id is missing (ADR-0001)
 *   - 404 when outfit_id belongs to another user
 *   - history row shows "该搭配已删除" when the outfit is soft-deleted
 *   - 400 / 422 on a future date
 */

const TINY_PNG_BASE64 =
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=";
const TINY_PNG = Buffer.from(TINY_PNG_BASE64, "base64");

function uniqueEmail(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`;
}

function todayISO(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

async function registerAndLogin(page: Page, email: string, password: string) {
  await page.goto("/register");
  await page.getByPlaceholder("you@example.com").fill(email);
  await page.getByPlaceholder("至少 8 位").fill(password);
  await page.getByPlaceholder("再输入一次").fill(password);
  await page.getByRole("button", { name: /创建账号/ }).click();
  await expect(page).toHaveURL("/");
}

function makePng(seed: number): Buffer {
  return Buffer.concat([TINY_PNG, Buffer.from([0x00, seed & 0xff, (seed >> 8) & 0xff])]);
}

async function seedItem(
  apiCtx: Awaited<ReturnType<typeof request.newContext>>,
  name: string,
  category = "top",
  color = "白",
): Promise<{ id: string; name: string }> {
  const res = await apiCtx.post("/clothing-items", {
    multipart: {
      file: { name: `${name}.png`, mimeType: "image/png", buffer: makePng(Date.now() & 0xffff) },
      name,
      category,
      color_primary: color,
      seasons: "spring,summer",
      thickness: "1",
    },
  });
  expect(res.status(), `create ${name}`).toBe(201);
  const body = await res.json();
  return { id: body.id, name };
}

test.describe("wear record (issue 06)", () => {
  test("mark today → history shows record → wardrobe shows 最近穿过", async ({
    page,
  }) => {
    const email = uniqueEmail("wear");
    await registerAndLogin(page, email, "longenoughpw1");

    // 1. Seed 1 item and create a single-item outfit via the API.
    const storage = await page.context().storageState();
    const apiCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: storage,
    });
    const item = await seedItem(apiCtx, "白T wear01");

    // CSRF for the state-changing calls.
    await apiCtx.get("/auth/csrf");

    const outfitRes = await apiCtx.post("/outfits", {
      data: {
        name: "周末白T",
        item_ids: [item.id],
        occasion: "单穿",
        seasons: ["spring"],
      },
    });
    expect(outfitRes.status()).toBe(201);
    const outfit = await outfitRes.json();
    expect(outfit.wear_count).toBe(0);

    // 2. Mark today.
    const wearRes = await apiCtx.post("/wear-records", {
      data: { outfit_id: outfit.id, date: todayISO() },
    });
    expect(wearRes.status()).toBe(201);
    const wear = await wearRes.json();
    expect(wear.outfit_id).toBe(outfit.id);
    expect(wear.outfit_name).toBe("周末白T");
    expect(wear.outfit_item_ids).toContain(item.id);

    // 3. /wear/history shows the record at the top, with the outfit name.
    await page.goto("/wear/history");
    await expect(page.getByText("周末白T")).toBeVisible();
    // Date header for today.
    const today = new Date();
    const monthDay = `${String(today.getMonth() + 1).padStart(2, "0")}月${String(today.getDate()).padStart(2, "0")}日`;
    await expect(page.getByText(monthDay).first()).toBeVisible();

    // 4. The outfit's wear_count is now 1 (we refetch via GET /outfits).
    const listRes = await apiCtx.get("/outfits");
    const listBody = await listRes.json();
    const fresh = listBody.items.find((o: { id: string }) => o.id === outfit.id);
    expect(fresh.wear_count).toBe(1);

    // 5. /wardrobe shows the 最近穿过 badge on the item. We re-fetch
    //    confirmed items + recent wear records on mount, so navigating
    //    straight there should populate the set.
    await page.goto("/wardrobe");
    await expect(page.getByText("最近穿过").first()).toBeVisible();
  });

  test("POST /wear-records without outfit_id returns 422 (ADR-0001)", async ({
    page,
  }) => {
    const email = uniqueEmail("wear-missing");
    await registerAndLogin(page, email, "longenoughpw1");

    const storage = await page.context().storageState();
    const apiCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: storage,
    });
    await apiCtx.get("/auth/csrf");
    const res = await apiCtx.post("/wear-records", {
      data: { date: todayISO() },  // no outfit_id
    });
    expect(res.status()).toBe(422);
  });

  test("POST /wear-records with a future date returns 422", async ({ page }) => {
    const email = uniqueEmail("wear-future");
    await registerAndLogin(page, email, "longenoughpw1");

    const storage = await page.context().storageState();
    const apiCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: storage,
    });
    const item = await seedItem(apiCtx, "未来T wear01");
    await apiCtx.get("/auth/csrf");
    const outfitRes = await apiCtx.post("/outfits", {
      data: { name: "未来", item_ids: [item.id], occasion: "单穿", seasons: ["spring"] },
    });
    const outfit = await outfitRes.json();
    const future = new Date();
    future.setDate(future.getDate() + 7);
    const futureISO = `${future.getFullYear()}-${String(future.getMonth() + 1).padStart(2, "0")}-${String(future.getDate()).padStart(2, "0")}`;
    const res = await apiCtx.post("/wear-records", {
      data: { outfit_id: outfit.id, date: futureISO },
    });
    expect(res.status()).toBe(422);
  });

  test("history shows 该搭配已删除 when the outfit is soft-deleted", async ({
    page,
  }) => {
    const email = uniqueEmail("wear-del");
    await registerAndLogin(page, email, "longenoughpw1");

    const storage = await page.context().storageState();
    const apiCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: storage,
    });
    const item = await seedItem(apiCtx, "被删T wear01");
    await apiCtx.get("/auth/csrf");
    const outfitRes = await apiCtx.post("/outfits", {
      data: { name: "待删搭配", item_ids: [item.id], occasion: "单穿", seasons: ["spring"] },
    });
    const outfit = await outfitRes.json();

    // Mark today.
    const wearRes = await apiCtx.post("/wear-records", {
      data: { outfit_id: outfit.id, date: todayISO() },
    });
    expect(wearRes.status()).toBe(201);

    // Soft-delete the outfit.
    const delRes = await apiCtx.delete(`/outfits/${outfit.id}`);
    expect(delRes.status()).toBe(200);

    // History: the record survives, outfit name is the placeholder.
    const list = await apiCtx.get("/wear-records");
    const body = await list.json();
    expect(body.items.length).toBe(1);
    expect(body.items[0].outfit_id).toBe(outfit.id);
    expect(body.items[0].outfit_name).toBe("该搭配已删除");
    expect(body.items[0].outfit_item_ids).toEqual([]);

    // The UI shows the placeholder.
    await page.goto("/wear/history");
    await expect(page.getByText("该搭配已删除")).toBeVisible();
  });

  test("history shows 该衣物已删除 when an item is soft-deleted", async ({
    page,
  }) => {
    const email = uniqueEmail("wear-item-del");
    await registerAndLogin(page, email, "longenoughpw1");

    const storage = await page.context().storageState();
    const apiCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: storage,
    });
    const item = await seedItem(apiCtx, "被删T item01");
    await apiCtx.get("/auth/csrf");
    const outfitRes = await apiCtx.post("/outfits", {
      data: { name: "待删item的搭配", item_ids: [item.id], occasion: "单穿", seasons: ["spring"] },
    });
    const outfit = await outfitRes.json();

    // Mark today.
    await apiCtx.post("/wear-records", {
      data: { outfit_id: outfit.id, date: todayISO() },
    });

    // Soft-delete the item (the outfit keeps the id reference per ADR-0001).
    const delItem = await apiCtx.delete(`/clothing-items/${item.id}`);
    expect(delItem.status()).toBe(200);

    // The history list still includes the record; the item is flagged
    // as deleted, so the UI renders "该衣物已删除" in the thumbnail slot.
    const list = await apiCtx.get("/wear-records");
    const body = await list.json();
    expect(body.items.length).toBe(1);
    expect(body.items[0].outfit_item_ids).toContain(item.id);
    expect(body.items[0].outfit_item_deleted).toContain(true);

    // The "最近穿过" badge must NOT appear on a deleted item — the
    // store filters out soft-deleted items from the recent set, but
    // since the item no longer exists in the wardrobe grid (the
    // wardrobe filters out deleted items by default), there's nothing
    // to badge. Just assert the wardrobe doesn't show the deleted
    // item at all.
    await page.goto("/wardrobe");
    await expect(page.getByText("被删T item01")).toHaveCount(0);

    // /wear/history still shows the record.
    await page.goto("/wear/history");
    await expect(page.getByText("待删item的搭配")).toBeVisible();
    await expect(page.getByText("该衣物已删除")).toBeVisible();
  });

  test("POST /wear-records with cross-user outfit_id returns 404", async ({
    page,
  }) => {
    const email1 = uniqueEmail("wear-owner");
    const email2 = uniqueEmail("wear-attacker");
    // Register both users.
    await registerAndLogin(page, email1, "longenoughpw1");
    const ownerStorage = await page.context().storageState();
    const ownerCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: ownerStorage,
    });
    const item = await seedItem(ownerCtx, "白T cross01");
    await ownerCtx.get("/auth/csrf");
    const outfitRes = await ownerCtx.post("/outfits", {
      data: { name: "我自己的", item_ids: [item.id], occasion: "单穿", seasons: ["spring"] },
    });
    const outfit = await outfitRes.json();

    // Log out and register a second user in the same browser context —
    // but since `registerAndLogin` is per-page, the second registration
    // replaces the session cookie. We need a fresh context for the
    // attacker.
    await page.context().clearCookies();
    await registerAndLogin(page, email2, "longenoughpw1");
    const attackerCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: await page.context().storageState(),
    });
    await attackerCtx.get("/auth/csrf");
    const res = await attackerCtx.post("/wear-records", {
      data: { outfit_id: outfit.id, date: todayISO() },
    });
    expect(res.status()).toBe(404);
  });
});
