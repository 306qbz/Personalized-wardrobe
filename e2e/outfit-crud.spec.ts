import { test, expect, request, type Page } from "@playwright/test";

/**
 * E2E seam for issue 05 — outfit create / list / edit / delete, plus
 * the "我的场合" learning flow.
 *
 *   register → seed 2 items via API (distinct bytes for dedupe)
 *           → /outfits (empty state) → "创建第一套搭配"
 *           → fill name + pick 2 items + occasion + seasons → save
 *           → list shows the new outfit card
 *           → open card → edit page pre-fills → change name → save
 *           → list updates with the new name
 *           → delete with confirm → empty state returns
 *
 *   register → seed 1 item → /outfits/new → use custom occasion "野餐"
 *           → save → re-open /outfits/new → "野餐" appears under "我的场合"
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
 * Make N PNG byte-distinct buffers for the user's image-hash dedupe check
 * by appending a couple of marker bytes to the base 1x1 PNG. The frontend
 * never renders these, so the trailing bytes are safe.
 */
function makePng(seed: number): Buffer {
  return Buffer.concat([TINY_PNG, Buffer.from([0x00, seed & 0xff, (seed >> 8) & 0xff])]);
}

/** Seed N confirmed clothing items via the API; returns their {id, name}. */
async function seedItems(
  apiCtx: Awaited<ReturnType<typeof request.newContext>>,
  fixtures: Array<{ name: string; category: string; color: string; seasons: string }>,
): Promise<Array<{ id: string; name: string }>> {
  const out: Array<{ id: string; name: string }> = [];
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
    out.push({ id: body.id, name: f.name });
  }
  return out;
}

test.describe("outfit CRUD (issue 05)", () => {
  test("create → list → edit → delete via the UI", async ({ page, request: apiReq }) => {
    const email = uniqueEmail("outfit");
    await registerAndLogin(page, email, "longenoughpw1");

    // 1. Seed 2 confirmed items via the API. The outfit picker will show
    //    them in the create form.
    const storage = await page.context().storageState();
    const apiCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: storage,
    });
    const items = await seedItems(apiCtx, [
      { name: "白T out01", category: "top", color: "白", seasons: "spring,summer" },
      { name: "黑裤 out01", category: "bottom", color: "黑", seasons: "spring,autumn" },
    ]);
    expect(items).toHaveLength(2);

    // 2. Empty outfits list — should show the empty-state CTA.
    await page.goto("/outfits");
    await expect(page.getByText("还没有搭配")).toBeVisible();
    await page.getByRole("link", { name: /创建第一套搭配/ }).click();
    await expect(page).toHaveURL(/\/outfits\/new/);

    // 3. Fill name.
    await page.getByPlaceholder("例: 周末出游").fill("周末出游 001");

    // 4. Pick both items. Each item is a <button> with an <img> inside; the
    //    outer <li> is the iteration target. We click by name (the alt text
    //    of the img uses the item name).
    for (const it of items) {
      await page.getByRole("button", { name: it.name }).first().click();
    }
    // The selected counter should read "2".
    await expect(page.getByText(/已选\s*2\s*件/)).toBeVisible();

    // 5. Pick a fixed occasion chip (休闲).
    await page.getByRole("button", { name: "休闲", exact: true }).click();

    // 6. Pick at least one season (春).
    await page.getByRole("button", { name: "春", exact: true }).click();

    // 7. Save. canSubmit flips to true only after name + items + occasion
    //    + season are all set, so the button should be enabled now.
    await page.getByRole("button", { name: "保存搭配" }).click();
    await expect(page).toHaveURL(/\/outfits$/);

    // 8. The new outfit card shows on the list.
    await expect(page.getByText("周末出游 001")).toBeVisible();
    await expect(page.getByText("休闲").first()).toBeVisible();
    // The 2x2 thumbnail grid is rendered; both item imgs appear.
    const cards = page.locator("ul > li");
    await expect(cards).toHaveCount(1);

    // 9. Open the card → edit page.
    await page.getByText("周末出游 001").click();
    await expect(page).toHaveURL(/\/outfits\/[^/]+\/edit/);

    // 10. Edit page pre-fills name. Change it.
    const nameInput = page.locator('input[type="text"]').first();
    await expect(nameInput).toHaveValue("周末出游 001");
    await nameInput.fill("周末出游 002");
    await page.getByRole("button", { name: "保存" }).click();

    // 11. Back on /outfits with the updated name.
    await expect(page).toHaveURL(/\/outfits$/);
    await expect(page.getByText("周末出游 002")).toBeVisible();

    // 12. Delete from the edit page. We could also delete from the list
    //     card; using the list card exercises the same path but a
    //     different DOM node, so the test reads a bit more naturally.
    page.once("dialog", (d) => d.accept());
    await page.getByRole("button", { name: "删除" }).first().click();
    // Could be the card-level delete (routes back to /outfits) or the
    // edit page's own delete — we used the list card, so we stay on
    // /outfits and the empty state returns.
    await expect(page.getByText("还没有搭配")).toBeVisible();
  });

  test("custom occasion appears in 我的场合 after first save", async ({
    page,
    request: apiReq,
  }) => {
    const email = uniqueEmail("occasion");
    await registerAndLogin(page, email, "longenoughpw1");

    // Seed 1 item.
    const storage = await page.context().storageState();
    const apiCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: storage,
    });
    const [item] = await seedItems(apiCtx, [
      { name: "草帽 occ01", category: "top", color: "白", seasons: "summer" },
    ]);
    expect(item).toBeTruthy();

    // 1. First outfit uses a custom occasion "野餐" — typed into the
    //    custom input then "applied" via the + button. The watcher keeps
    //    the input in sync, and submit picks up `occasion` as the final
    //    value.
    await page.goto("/outfits/new");
    await page.getByPlaceholder("例: 周末出游").fill("野餐日 001");
    await page.getByRole("button", { name: item.name }).first().click();
    await page.getByPlaceholder("自定义场合").fill("野餐");
    await page.getByRole("button", { name: "+", exact: true }).click();
    // After applying, the custom input clears and `occasion` holds "野餐".
    // The fixed + custom sections are mutually exclusive; the custom
    // section only renders when the user has at least one custom occasion,
    // which they don't yet — so we save and reopen to see it appear.
    await page.getByRole("button", { name: "夏", exact: true }).click();
    await page.getByRole("button", { name: "保存搭配" }).click();
    await expect(page).toHaveURL(/\/outfits$/);
    await expect(page.getByText("野餐日 001")).toBeVisible();

    // 2. Re-open the create form. The store refetched 我的场合 on save,
    //    so the custom chip should render under the "我的场合" section.
    await page.goto("/outfits/new");
    await expect(page.getByText("我的场合")).toBeVisible();
    await expect(page.getByRole("button", { name: "野餐", exact: true })).toBeVisible();
  });

  test("empty outfit (no items) is rejected with 400 from the API", async ({
    page,
    request: apiReq,
  }) => {
    const email = uniqueEmail("empty");
    await registerAndLogin(page, email, "longenoughpw1");

    const storage = await page.context().storageState();
    const apiCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: storage,
    });
    // The Save button is disabled when items=0, so we hit the API directly
    // to assert the schema-level guard.
    const csrf = await apiCtx.get("/auth/csrf");
    expect(csrf.ok()).toBeTruthy();
    const res = await apiCtx.post("/outfits", {
      data: {
        name: "空搭配",
        item_ids: [],
        occasion: "休闲",
        seasons: ["spring"],
      },
    });
    expect(res.status()).toBe(422);  // Pydantic min_length=1
  });
});
