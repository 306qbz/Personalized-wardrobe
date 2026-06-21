import { test, expect, request, type Page } from "@playwright/test";

/**
 * E2E seam for issue 02 — register, add a clothing item, see it in the
 * wardrobe, soft-delete it, see it gone.
 *
 * Uses a 1x1 PNG (base64-decoded) as the upload fixture so we don't depend
 * on any external assets.
 */

// Minimal valid 1x1 transparent PNG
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

test.describe("clothing items E2E (issue 02)", () => {
  test("register → add a clothing item → see it in wardrobe → delete → gone", async ({ page }) => {
    const email = uniqueEmail("closet");
    await registerAndLogin(page, email, "longenoughpw1");

    // 1. Land on home, then go to wardrobe.
    await page.getByText("我的衣橱").click();
    await expect(page).toHaveURL(/\/wardrobe/);

    // 2. Empty state shown.
    await expect(page.getByText("衣橱还是空的")).toBeVisible();

    // 3. Open the add form via the empty-state CTA.
    await page.getByRole("link", { name: "录入第一件衣物" }).click();
    await expect(page).toHaveURL(/\/wardrobe\/add/);

    // 4. Upload the image, fill the fields, submit.
    await page.locator('input[type="file"]').setInputFiles({
      name: "t-shirt.png",
      mimeType: "image/png",
      buffer: TINY_PNG,
    });
    await page.getByPlaceholder("给这件衣服起个名字").fill("白T 001");
    // Category defaults to "上装" (top), keep it.
    // Color defaults to "白" (white), keep it.
    // Seasons default to "春 + 夏" (multi), keep it.
    // Thickness defaults to "薄", keep it.
    await page.getByRole("button", { name: /确认录入/ }).click();

    // 5. Land on wardrobe, see the new item.
    await expect(page).toHaveURL(/\/wardrobe$/);
    await expect(page.getByText("白T 001")).toBeVisible();

    // 6. Delete it (auto-accept the confirm dialog).
    page.once("dialog", (d) => d.accept());
    await page.getByRole("button", { name: "删除" }).first().click();

    // 7. Empty state comes back.
    await expect(page.getByText("衣橱还是空的")).toBeVisible();
  });

  test("dedupe: re-uploading the same image returns 409 and wardrobe is unchanged", async ({ page, request: apiReq }) => {
    const email = uniqueEmail("dup");
    await registerAndLogin(page, email, "longenoughpw1");

    // Upload once via the UI.
    await page.goto("/wardrobe/add");
    await page.locator('input[type="file"]').setInputFiles({
      name: "hat.png",
      mimeType: "image/png",
      buffer: TINY_PNG,
    });
    await page.getByPlaceholder("给这件衣服起个名字").fill("帽子 001");
    await page.getByRole("button", { name: /确认录入/ }).click();
    await expect(page.getByText("帽子 001")).toBeVisible();

    // Now hit the API with the same image bytes — should get 409.
    const storage = await page.context().storageState();
    const apiCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: storage,
    });
    const res = await apiCtx.post("/clothing-items", {
      multipart: {
        file: { name: "hat.png", mimeType: "image/png", buffer: TINY_PNG },
        category: "top",
        color_primary: "白",
        seasons: "spring",
        thickness: "1",
      },
    });
    expect(res.status()).toBe(409);

    // Wardrobe still shows exactly one item.
    await page.goto("/wardrobe");
    await expect(page.getByText("帽子 001")).toBeVisible();
    const items = page.locator("ul > li");
    await expect(items).toHaveCount(1);
  });
});
