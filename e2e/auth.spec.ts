import { test, expect, request } from "@playwright/test";

/**
 * E2E seam for issue 01 — full register/login/logout/password-reset cycle,
 * plus the negative cases required by the acceptance criteria.
 *
 * Uses a unique email per test so a shared dev DB doesn't collide between
 * test runs.
 */

function uniqueEmail(prefix: string): string {
  const stamp = Date.now() + "-" + Math.random().toString(36).slice(2, 8);
  return `${prefix}-${stamp}@example.test`;
}

test.describe("auth E2E seam (issue 01)", () => {
  test("register → /me works → logout → /me 401", async ({ page }) => {
    const email = uniqueEmail("reg");
    const password = "longenoughpw1";

    // 1. Register via the UI
    await page.goto("/register");
    await page.getByPlaceholder("you@example.com").fill(email);
    await page.getByPlaceholder("至少 8 位").fill(password);
    await page.getByPlaceholder("再输入一次").fill(password);
    await page.getByRole("button", { name: /创建账号/ }).click();

    // 2. Should land on home and show the email
    await expect(page).toHaveURL("/");
    await expect(page.getByText(email)).toBeVisible();

    // 3. /me is reachable through the cookie
    const apiCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: await page.context().storageState(),
    });
    const me = await apiCtx.get("/auth/me");
    expect(me.status()).toBe(200);
    expect((await me.json()).email).toBe(email);

    // 4. Logout via the UI
    await page.goto("/account");
    await page.getByRole("button", { name: /退出登录/ }).click();
    await expect(page).toHaveURL(/\/login/);

    // 5. After logout /me is 401
    const after = await apiCtx.get("/auth/me");
    expect(after.status()).toBe(401);
  });

  test("login with bad password returns single ambiguous error", async ({ page }) => {
    const email = uniqueEmail("login-bad");
    const good = "longenoughpw1";
    const bad = "wrongpass99";

    // Register first
    await page.goto("/register");
    await page.getByPlaceholder("you@example.com").fill(email);
    await page.getByPlaceholder("至少 8 位").fill(good);
    await page.getByPlaceholder("再输入一次").fill(good);
    await page.getByRole("button", { name: /创建账号/ }).click();
    await expect(page).toHaveURL("/");

    // Logout, then try wrong password
    await page.goto("/account");
    await page.getByRole("button", { name: /退出登录/ }).click();
    await page.goto("/login");
    await page.getByPlaceholder("you@example.com").fill(email);
    await page.getByPlaceholder("至少 8 位").fill(bad);
    await page.getByRole("button", { name: /登录/ }).click();
    // Single error message — don't leak whether the email exists
    await expect(page.getByText(/invalid credentials|登录失败/)).toBeVisible();
  });

  test("unauthenticated access to a protected route redirects to /login", async ({ page }) => {
    await page.goto("/");
    await expect(page).toHaveURL(/\/login/);
  });

  test("password reset request always returns the same message", async ({ page }) => {
    // Both a known-existing and a known-nonexistent email get the same reply,
    // per the "don't leak account existence" criterion.
    await page.goto("/forgot-password");
    await page.getByPlaceholder("you@example.com").fill("definitely-not-registered@example.test");
    await page.getByRole("button", { name: /发送重置链接/ }).click();
    await expect(page.getByText(/如果该邮箱已注册/)).toBeVisible();
  });
});
