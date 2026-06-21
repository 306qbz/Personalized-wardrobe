import { test, expect, request, type Page, type APIRequestContext } from "@playwright/test";

/**
 * E2E seam for issue 07 — recommendation basic loop.
 *
 *   register → seed wardrobe (5+ items) → /recommend
 *           → pick occasion + band + season + date
 *           → 推荐 → see Top-K candidate cards
 *           → 采用此搭配 → confirm → /wear/history shows the new record
 *
 * Plus:
 *   - Insufficient wardrobe: a brand-new user with 0 items sees
 *     `insufficient_wardrobe=true` and a link to /wardrobe/add.
 *   - 422 on bad weather_band (orchestrator surfaces 400, not 422).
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
  apiCtx: APIRequestContext,
  name: string,
  category: string,
  color: string,
  seasons: string,
  thickness: string,
): Promise<{ id: string; name: string }> {
  const res = await apiCtx.post("/clothing-items", {
    multipart: {
      file: {
        name: `${name}.png`,
        mimeType: "image/png",
        buffer: makePng(Date.now() & 0xffff),
      },
      name,
      category,
      color_primary: color,
      seasons,
      thickness,
    },
  });
  expect(res.status(), `create ${name}`).toBe(201);
  const body = await res.json();
  return { id: body.id, name };
}

async function authedApiContext(page: Page): Promise<APIRequestContext> {
  const storage = await page.context().storageState();
  return request.newContext({
    baseURL: "http://localhost:8000",
    storageState: storage,
  });
}

test.describe("recommendation (issue 07)", () => {
  test("main loop: seed wardrobe → 推荐 → 采用 → history", async ({ page }) => {
    const email = uniqueEmail("rec-main");
    await registerAndLogin(page, email, "longenoughpw1");

    const apiCtx = await authedApiContext(page);
    // Seed a small but complete wardrobe: 2 tops, 1 bottom, 1 shoe, 1 outer.
    // All spring-eligible, thickness=1 (mild band passes).
    const spring = "spring,summer";
    await seedItem(apiCtx, "白T rec01", "top", "白", spring, "1");
    await seedItem(apiCtx, "蓝T rec02", "top", "蓝", spring, "1");
    await seedItem(apiCtx, "牛仔裤 rec01", "bottom", "蓝", spring, "2");
    await seedItem(apiCtx, "帆布鞋 rec01", "shoe", "白", spring, "2");
    await seedItem(apiCtx, "薄外套 rec01", "outer", "白", spring, "2");

    await apiCtx.get("/auth/csrf");

    // Visit /recommend.
    await page.goto("/recommend");
    await expect(page.getByText("今天穿什么")).toBeVisible();

    // Defaults are pre-filled (occasion=休闲, band=适中). Tap 推荐.
    await page.getByRole("button", { name: /^推荐$/ }).click();

    // Wait for at least one candidate card to render. The #1 badge is
    // distinctive (yellow pill with "#1 · 得分").
    await expect(page.getByText(/#1 · 得分/).first()).toBeVisible({ timeout: 10_000 });

    // The "采用此搭配" button on the first card.
    await page.getByRole("button", { name: "采用此搭配" }).first().click();

    // Confirm dialog.
    await expect(page.getByText("确认今天穿这套?")).toBeVisible();
    await page.getByRole("button", { name: "确认采用" }).click();

    // Routed to /wear/history. The new record (推荐于 YYYY-MM-DD)
    // should be at the top.
    await expect(page).toHaveURL(/\/wear\/history$/);
    const today = new Date();
    const monthDay = `${String(today.getMonth() + 1).padStart(2, "0")}月${String(today.getDate()).padStart(2, "0")}日`;
    await expect(page.getByText(monthDay).first()).toBeVisible();
    await expect(page.getByText(/^推荐于 /).first()).toBeVisible();
  });

  test("insufficient wardrobe shows the missing categories", async ({ page }) => {
    const email = uniqueEmail("rec-empty");
    await registerAndLogin(page, email, "longenoughpw1");

    // No items seeded. /recommend should show the empty-state copy.
    await page.goto("/recommend");
    await page.getByRole("button", { name: /^推荐$/ }).click();

    await expect(page.getByText(/衣橱里还差/)).toBeVisible({ timeout: 10_000 });
    // The link to add clothing should be present.
    await expect(page.getByText("去录入衣物 →")).toBeVisible();
  });

  test("rejects unknown weather_band with 400", async ({ page }) => {
    const email = uniqueEmail("rec-bad");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await authedApiContext(page);
    await apiCtx.get("/auth/csrf");
    const res = await apiCtx.post("/recommendations", {
      data: {
        occasion: "休闲",
        weather_band: "TOO_HOT",
        target_date: todayISO(),
      },
    });
    expect(res.status()).toBe(400);
  });

  test("invalid item_ids on adopt returns 400", async ({ page }) => {
    const email = uniqueEmail("rec-adopt-bad");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await authedApiContext(page);
    await apiCtx.get("/auth/csrf");
    const res = await apiCtx.post("/recommendations/adopt", {
      data: {
        item_ids: ["not-a-real-item-id"],
        target_date: todayISO(),
      },
    });
    expect(res.status()).toBe(400);
  });
});
