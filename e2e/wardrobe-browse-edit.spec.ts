import { test, expect, request, type Page } from "@playwright/test";

/**
 * E2E seam for issue 04 — wardrobe browse / filter / edit / delete.
 *
 *   register → add 3 items → URL filter (?cat= + ?color=) survives refresh
 *           → open edit page → change name + color → save → see updated card
 *           → delete (with confirm) → wardrobe shrinks by one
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

test.describe("wardrobe browse / filter / edit / delete (issue 04)", () => {
  test("URL filter persists; edit updates the card; delete removes it", async ({
    page,
    request: apiReq,
  }) => {
    const email = uniqueEmail("browse");
    await registerAndLogin(page, email, "longenoughpw1");

    // 1. Seed three items directly via the API. We can't go through the UI
    //    for all three (slow + image-hash dedupe would reject repeats of the
    //    same 1x1 PNG), so we bypass dedupe by using 3 distinct PNG bytes.
    //    Simplest trick: vary the filename so the dedupe hash check (which
    //    is on bytes, not name) would still trigger — so we vary the bytes
    //    themselves by appending a varying trailing byte.
    const storage = await page.context().storageState();
    const apiCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: storage,
    });

    // Make 3 distinct bytes by appending a comment marker to the same PNG.
    // PNG ends with IEND chunk + CRC; most parsers tolerate extra bytes
    // appended, but to be safe we just vary the IDAT-less payload bytes.
    // We use a simple suffix that produces a different SHA-256 but stays
    // a valid upload.
    function makePng(seed: number): Buffer {
      // Append a trailing 0x00 byte plus the seed as a single byte. The
      // resulting bytes still hash differently. (The frontend's <input
      // type=file> doesn't care about trailing bytes for image rendering
      // in this test — Playwright doesn't actually render the image.)
      return Buffer.concat([TINY_PNG, Buffer.from([0x00, seed & 0xff])]);
    }

    const items: Array<{ id: string; name: string }> = [];
    const fixtures = [
      { name: "白T 001", category: "top", color: "白", seasons: "spring,summer" },
      { name: "黑裤 001", category: "bottom", color: "黑", seasons: "spring,autumn" },
      { name: "蓝外套 001", category: "outer", color: "蓝", seasons: "autumn,winter" },
    ];
    for (let i = 0; i < fixtures.length; i++) {
      const f = fixtures[i];
      const res = await apiCtx.post("/clothing-items", {
        multipart: {
          file: { name: `${f.name}.png`, mimeType: "image/png", buffer: makePng(i + 1) },
          name: f.name,
          category: f.category,
          color_primary: f.color,
          seasons: f.seasons,
          thickness: "1",
        },
      });
      expect(res.status(), `create ${f.name}`).toBe(201);
      const body = await res.json();
      items.push({ id: body.id, name: f.name });
    }

    // 2. Wardrobe shows all 3 (status=confirmed by default).
    await page.goto("/wardrobe");
    for (const it of items) {
      await expect(page.getByText(it.name)).toBeVisible();
    }

    // 3. URL filter — pick category=bottom from the <select>. The select is
    //    bound to v-model.categoryFilter which the watcher pushes into the
    //    URL as ?cat=bottom.
    await page.locator("select").nth(0).selectOption("bottom");
    await expect(page).toHaveURL(/[?&]cat=bottom/);
    await expect(page.getByText("黑裤 001")).toBeVisible();
    await expect(page.getByText("白T 001")).toHaveCount(0);
    await expect(page.getByText("蓝外套 001")).toHaveCount(0);

    // 4. URL survives a refresh — the watcher on route.query pulls the
    //    query back into the local refs, and the items refetch.
    await page.reload();
    await expect(page).toHaveURL(/[?&]cat=bottom/);
    await expect(page.getByText("黑裤 001")).toBeVisible();
    await expect(page.getByText("白T 001")).toHaveCount(0);

    // 5. Combine color filter on top of the category filter.
    await page.locator("select").nth(2).selectOption("黑");
    await expect(page).toHaveURL(/cat=bottom/);
    await expect(page).toHaveURL(/color=%E9%BB%91|%E9%BB%91/);  // 黑 url-encoded
    await expect(page.getByText("黑裤 001")).toBeVisible();

    // 6. Open the edit page by clicking the card.
    await page.getByText("黑裤 001").click();
    await expect(page).toHaveURL(/\/wardrobe\/[^/]+\/edit/);

    // 7. Change the name and color, save.
    await page.getByPlaceholder("给这件衣服起个名字").fill("黑裤 002");
    await page.locator('button:has-text("黑")').first().click();
    await page.getByRole("button", { name: /^保存$/ }).click();

    // 8. Back on wardrobe, the updated card shows the new name.
    await expect(page).toHaveURL(/\/wardrobe/);
    await expect(page.getByText("黑裤 002")).toBeVisible();

    // 9. Delete the updated item (auto-accept the confirm dialog). The
    //    delete button is on the card, separate from the RouterLink-wrapped
    //    click target, so event.stopPropagation keeps the click from
    //    navigating to the edit page.
    page.once("dialog", (d) => d.accept());
    await page.getByRole("button", { name: "删除" }).first().click();

    // 10. Wardrobe now has 2 items.
    await expect(page.getByText("黑裤 002")).toHaveCount(0);
    const remaining = page.locator("ul > li");
    await expect(remaining).toHaveCount(2);
  });

  test("pending items appear in the wardrobe banner, not the grid", async ({
    page,
    request: apiReq,
  }) => {
    const email = uniqueEmail("pending");
    await registerAndLogin(page, email, "longenoughpw1");

    const storage = await page.context().storageState();
    const apiCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: storage,
    });

    // 1. Quick-create one item — lands in pending status with mock CV
    //    filling fields almost immediately.
    const quickRes = await apiCtx.post("/clothing-items/quick", {
      multipart: {
        file: { name: "hat.png", mimeType: "image/png", buffer: TINY_PNG },
      },
    });
    expect(quickRes.status()).toBe(201);

    // 2. Wardrobe shows the pending banner linking to the confirm screen.
    await page.goto("/wardrobe");
    await expect(page.getByText(/待确认\s*\d+\s*件/)).toBeVisible();
    // The grid should still be empty (default confirmed-only list).
    const items = page.locator("ul > li");
    await expect(items).toHaveCount(0);

    // 3. Filter by status=pending via the API directly to confirm the
    //    list endpoint still returns pending items (the wardrobe just
    //    chooses not to render them in the grid).
    const listRes = await apiCtx.get("/clothing-items", { params: { status: "pending" } });
    expect(listRes.status()).toBe(200);
    const body = await listRes.json();
    expect(body.items.length).toBe(1);
    expect(body.items[0].status).toBe("pending");

    // 4. Confirm the item — banner disappears, item moves to the grid.
    const itemId: string = body.items[0].id;
    // Wait briefly for CV to finish writing the suggestion fields.
    for (let i = 0; i < 30; i++) {
      const fresh = await apiCtx.get(`/clothing-items/${itemId}`);
      const j = await fresh.json();
      if (j.cv_raw_response !== null) break;
      await new Promise((r) => setTimeout(r, 100));
    }
    const confirmRes = await apiCtx.patch(`/clothing-items/${itemId}/confirm`, {
      data: { color_primary: "白", seasons: ["spring"] },
    });
    expect(confirmRes.status()).toBe(200);

    await page.reload();
    // After reload, the store refetches pending (now empty) and confirmed.
    await expect(page.getByText(/待确认\s*\d+\s*件/)).toHaveCount(0);
    const itemsAfter = page.locator("ul > li");
    await expect(itemsAfter).toHaveCount(1);
  });
});