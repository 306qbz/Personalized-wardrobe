import { test, expect, request, type Page, type APIRequestContext } from "@playwright/test";

/**
 * E2E seam for issue 08 — score explanation (分项得分展示).
 *
 *   register → seed wardrobe → /recommend → 推荐
 *           → tap a candidate card → /recommend/candidate
 *           → see 综合得分 + 4 axis rows (色彩协调 / 场合匹配 / 新颖度 / 外套加分)
 *
 * No backend changes in this issue — the breakdown dict is already on
 * the recommendation response (issue 07). The test exists to pin the
 * user-facing seam and catch regressions in the navigation / parsing
 * pipeline.
 */
const TINY_PNG_BASE64 =
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=";
const TINY_PNG = Buffer.from(TINY_PNG_BASE64, "base64");

function uniqueEmail(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`;
}

function makePng(seed: number): Buffer {
  return Buffer.concat([TINY_PNG, Buffer.from([0x00, seed & 0xff, (seed >> 8) & 0xff])]);
}

async function registerAndLogin(page: Page, email: string, password: string) {
  await page.goto("/register");
  await page.getByPlaceholder("you@example.com").fill(email);
  await page.getByPlaceholder("至少 8 位").fill(password);
  await page.getByPlaceholder("再输入一次").fill(password);
  await page.getByRole("button", { name: /创建账号/ }).click();
  await expect(page).toHaveURL("/");
}

async function authedApiContext(page: Page): Promise<APIRequestContext> {
  const storage = await page.context().storageState();
  return request.newContext({
    baseURL: "http://localhost:8000",
    storageState: storage,
  });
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

test.describe("score explanation (issue 08)", () => {
  test("推荐 → tap card → see 总分 + 4 axes", async ({ page }) => {
    const email = uniqueEmail("score");
    await registerAndLogin(page, email, "longenoughpw1");

    const apiCtx = await authedApiContext(page);
    // Seed a wardrobe that exercises all 4 axes:
    //   - all-neutral colors → color axis gets a "安全" reading
    //   - no occasion tags  → occasion axis falls through to neutral
    //   - freshness         → novelty axis gets "unseen" tokens
    //   - no outer in warm  → cold_outer axis reads 0
    const spring = "spring,summer";
    await seedItem(apiCtx, "白T score01", "top", "白", spring, "1");
    await seedItem(apiCtx, "黑裤 score01", "bottom", "黑", spring, "2");
    await seedItem(apiCtx, "白鞋 score01", "shoe", "白", spring, "2");

    await apiCtx.get("/auth/csrf");

    await page.goto("/recommend");
    await expect(page.getByText("今天穿什么")).toBeVisible();
    await page.getByRole("button", { name: /^推荐$/ }).click();
    await expect(page.getByText(/#1 · 得分/).first()).toBeVisible({ timeout: 10_000 });

    // Tap the first card body (not the "采用此搭配" button) — the
    // "查看得分 →" hint is the cheapest stable target. We click on
    // the score badge area instead to make the intent explicit.
    await page.getByText("查看得分 →").first().click();

    // Now on the detail view.
    await expect(page).toHaveURL(/\/recommend\/candidate$/);
    await expect(page.getByText("为什么是它")).toBeVisible();
    await expect(page.getByText("综合得分")).toBeVisible();

    // The 4 axis labels must all be present.
    await expect(page.getByText("色彩协调")).toBeVisible();
    await expect(page.getByText("场合匹配")).toBeVisible();
    await expect(page.getByText("新颖度")).toBeVisible();
    await expect(page.getByText("外套加分")).toBeVisible();

    // At least one axis explanation is human-language (the all-neutral
    // case resolves to "全部中性色,搭配安全。"). The view's parser
    // converts the `_notes` token — if the parser regresses, this
    // string vanishes.
    await expect(page.getByText(/搭配安全|经典搭配|同色系|主色冲突/)).toBeVisible();

    // "分项之和" sanity line at the top.
    await expect(page.getByText(/分项之和 /)).toBeVisible();

    // Adopt flow still works from the detail view.
    await page.getByRole("button", { name: "采用此搭配" }).click();
    await expect(page.getByText("确认今天穿这套?")).toBeVisible();
    await page.getByRole("button", { name: "确认采用" }).click();
    await expect(page).toHaveURL(/\/wear\/history$/);
  });

  test("deep-link to /recommend/candidate with no selection shows empty state", async ({
    page,
  }) => {
    const email = uniqueEmail("score-empty");
    await registerAndLogin(page, email, "longenoughpw1");

    await page.goto("/recommend/candidate");
    await expect(page.getByText("还没有选中的候选。")).toBeVisible();
    await expect(page.getByRole("button", { name: "返回推荐" })).toBeVisible();
  });
});
