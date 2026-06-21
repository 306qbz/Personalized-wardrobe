import { test, expect, type Page, type APIRequestContext } from "@playwright/test";
import { request } from "@playwright/test";

/**
 * E2E seam for issue 10 — weather alert feature.
 *
 * The spec covers three issue slices on the same feature:
 *   - 10.1: settings (toggle) + empty inbox.
 *   - 10.2: weather check + alert creation (no candidate yet).
 *   - 10.3: outfit attachment + click-through.
 *
 * BACKEND REQUIREMENT
 * -------------------
 * Most of the alert-creation tests below need the mock provider so
 * we don't hit real Open-Meteo. Start the backend like:
 *
 *   WEATHER_PROVIDER=mock WEATHER_MOCK_TEMP=20.0 \
 *     ALLOW_TEST_SEED=1 \
 *     uvicorn app.main:app --host 0.0.0.0 --port 8000
 *
 * 20.0 °C is chosen because the first call writes the baseline
 * (no alert) and subsequent identical calls stay below threshold.
 * Tests that exercise the alert-creation path directly are
 * unit tests in `backend/tests/test_inbox_weather_check.py` —
 * the E2E covers the HTTP wiring + the negative paths.
 *
 * 10.3 uses the test seed endpoint (`POST /test/seed-alert`,
 * mounted only when `ALLOW_TEST_SEED=1`) to inject a real
 * alert with a candidate_json payload, then exercises the
 * inbox → "查看推荐" → 详情 page click-through. The natural
 * temperature-swing path can't be triggered in E2E because
 * the mock provider is read once at process start and cached
 * for 15 min — no way to swing the temperature mid-suite.
 *
 * 10.1: settings + inbox skeleton
 * --------------------------------
 *   - The toggle starts on (newly-registered users default to `true`).
 *   - Flipping the toggle to off + refreshing → state persists.
 *   - Flipping back to on + refreshing → still on.
 *   - Direct API round-trip: PATCH /me/settings → GET /auth/me
 *     reflects the new value.
 *   - Click the bell → land on /inbox → see empty state.
 *   - GET /me/inbox returns `{alerts: [], unread_count: 0}`.
 *
 * 10.2: weather check + alert creation
 * ------------------------------------
 *   - User with no location: GET /me/inbox does NOT create alerts.
 *   - User with location, first call: baseline written, no alert.
 *   - User with location, second call (no swing): still no alert.
 *   - User with `weather_alert_enabled=false`: no alert even with
 *     location + temperature swing.
 *   - Alert message is human-readable and contains the direction
 *     ("冷" or "热") and the magnitude.
 *   - Inbox view renders real alerts with the temp pair.
 *
 * 10.3: outfit attachment + click-through
 * ---------------------------------------
 *   - When the orchestrator attached a candidate, the inbox view
 *     shows a "推荐 1 套搭配 →" link on that alert.
 *   - Clicking the link routes to `/recommend/candidate?from=alert
 *     &id=<alert_id>` and the detail view hydrates from the
 *     stored `candidate_json`.
 *   - From the detail view, the user can adopt → /wear/history.
 *
 * 10.4: read state + E2E + handoff
 * --------------------------------
 *   - Bell icon shows a red badge with the unread count when
 *     `unread_count > 0`; the badge disappears after all alerts
 *     are read.
 *   - Visiting the candidate detail page via the inbox deep-link
 *     auto-calls `POST /me/inbox/{id}/read` on mount; the badge
 *     drops to 0.
 *   - `POST /me/inbox/{id}/read` is idempotent (calling twice
 *     does not 5xx; the second call returns the same `read_at`
 *     as the first).
 *   - Cross-tenant access to the mark-read endpoint returns 404
 *     (not 403) — same shape as the GET endpoint.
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
): Promise<void> {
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
}

async function seedItemReturningId(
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

/**
 * Insert a real weather alert with a candidate_json attached
 * (10.3). Calls the test seed endpoint — `ALLOW_TEST_SEED=1`
 * must be set on the backend (the spec's BACKEND REQUIREMENT
 * block documents this). Returns the alert id + a synthetic
 * candidate payload that the inbox view will render.
 */
async function seedAlertWithCandidate(
  apiCtx: APIRequestContext,
  items: Array<{ id: string; name: string; category: string; color_primary: string }>,
): Promise<{ alertId: string }> {
  const candidate = {
    id: "cand-0",
    items: items.map((it, idx) => ({
      id: it.id,
      name: it.name,
      category: it.category,
      color_primary: it.color_primary,
      color_secondary: null,
      seasons: ["spring", "summer"],
      tags: [],
      thickness: 1,
      image_url: "",
    })),
    score: 75.0,
    breakdown: {
      color: 12.0,
      occasion: 18.0,
      novelty: 25.0,
      cold_outer: 20.0,
      _notes: "color=12.0 | occasion=18.0 | novelty=25.0 | cold_outer=20.0",
    },
  };
  const res = await apiCtx.post("/test/seed-alert", {
    data: {
      direction: "cold_drop",
      temp_at_push: 20.0,
      temp_now: 10.0,
      delta: -10.0,
      message: "今天比上次冷 10°C,加件外套。",
      candidate_json: candidate,
    },
  });
  expect(res.status(), `seed alert`).toBe(200);
  const body = await res.json();
  return { alertId: body.id };
}

test.describe("weather alert (issue 10)", () => {
  test.describe.configure({ mode: "serial" });

  // ---------- 10.1 ----------

  test("10.1: AccountView toggle is on by default; flipping persists", async ({ page }) => {
    const email = uniqueEmail("wa-01");
    await registerAndLogin(page, email, "longenoughpw1");

    await page.goto("/account");
    await expect(page.getByText("天气突变提醒")).toBeVisible();
    const checkbox = page.locator("input[type=checkbox]").first();
    await expect(checkbox).toBeChecked();

    await checkbox.uncheck();
    const apiCtx = await authedApiContext(page);
    expect((await (await apiCtx.get("/auth/me")).json()).weather_alert_enabled).toBe(false);

    await page.reload();
    await expect(page.locator("input[type=checkbox]").first()).not.toBeChecked();

    await page.locator("input[type=checkbox]").first().check();
    expect((await (await apiCtx.get("/auth/me")).json()).weather_alert_enabled).toBe(true);
    await page.reload();
    await expect(page.locator("input[type=checkbox]").first()).toBeChecked();
  });

  test("10.1: HomeView bell → /inbox → empty state", async ({ page }) => {
    const email = uniqueEmail("wa-02");
    await registerAndLogin(page, email, "longenoughpw1");
    await page.locator("a[aria-label='消息中心']").click();
    await expect(page).toHaveURL("/inbox");
    await expect(page.getByText("暂时没有提醒")).toBeVisible();
    await expect(page.getByText(/降温或升温.*8°C/)).toBeVisible();
  });

  test("10.1: API PATCH /me/settings round-trips and persists", async ({ page }) => {
    const email = uniqueEmail("wa-03");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await authedApiContext(page);

    const off = await apiCtx.patch("/me/settings", { data: { weather_alert_enabled: false } });
    expect(off.status()).toBe(200);
    expect((await off.json()).weather_alert_enabled).toBe(false);

    const me = await apiCtx.get("/auth/me");
    expect((await me.json()).weather_alert_enabled).toBe(false);

    const on = await apiCtx.patch("/me/settings", { data: { weather_alert_enabled: true } });
    expect((await on.json()).weather_alert_enabled).toBe(true);
  });

  test("10.1: API GET /me/inbox returns empty list + unread_count=0", async ({ page }) => {
    const email = uniqueEmail("wa-04");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await authedApiContext(page);
    await apiCtx.get("/auth/csrf");
    const res = await apiCtx.get("/me/inbox");
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(body.alerts).toEqual([]);
    expect(body.unread_count).toBe(0);
  });

  // ---------- 10.2 ----------

  test("10.2: no location → no alert created", async ({ page }) => {
    const email = uniqueEmail("wa-05");
    await registerAndLogin(page, email, "longenoughpw1");
    // Don't seed any items, don't run recommend with location —
    // last_known_lat/lon stays null.
    const apiCtx = await authedApiContext(page);
    await apiCtx.get("/auth/csrf");

    // Call /me/inbox a few times. Should always return empty.
    for (let i = 0; i < 3; i++) {
      const r = await apiCtx.get("/me/inbox");
      const body = await r.json();
      expect(body.alerts).toEqual([]);
      expect(body.unread_count).toBe(0);
    }
  });

  test("10.2: first call with location writes baseline, no alert", async ({ page, request }) => {
    const email = uniqueEmail("wa-06");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await authedApiContext(page);

    // Seed enough to allow recommend to succeed.
    const spring = "spring,summer";
    await seedItem(apiCtx, "白T wa06a", "top", "白", spring, "1");
    await seedItem(apiCtx, "白T wa06b", "top", "白", spring, "1");
    await seedItem(apiCtx, "牛仔裤 wa06", "bottom", "蓝", spring, "2");
    await seedItem(apiCtx, "帆布鞋 wa06", "shoe", "白", spring, "2");
    await apiCtx.get("/auth/csrf");

    // Run a recommend with location. The orchestrator writes
    // last_known_lat/lon as a side effect.
    const rec = await apiCtx.post("/recommendations", {
      data: {
        occasion: "休闲",
        location: { lat: 31.2, lon: 121.5 },
        target_date: new Date().toISOString().slice(0, 10),
      },
    });
    expect(rec.status()).toBe(200);

    // First /me/inbox call: baseline is written (mock=20°C), no alert.
    const inbox1 = await apiCtx.get("/me/inbox");
    const body1 = await inbox1.json();
    expect(body1.alerts).toEqual([]);

    // Second /me/inbox call: same temperature (cache hit), still
    // below threshold, still no alert.
    const inbox2 = await apiCtx.get("/me/inbox");
    const body2 = await inbox2.json();
    expect(body2.alerts).toEqual([]);
    expect(body2.unread_count).toBe(0);
  });

  test("10.2: weather_alert_enabled=false skips the check", async ({ page }) => {
    const email = uniqueEmail("wa-07");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await authedApiContext(page);

    // Seed + run recommend with location (sets last_known_*).
    const spring = "spring,summer";
    await seedItem(apiCtx, "白T wa07a", "top", "白", spring, "1");
    await seedItem(apiCtx, "白T wa07b", "top", "白", spring, "1");
    await seedItem(apiCtx, "牛仔裤 wa07", "bottom", "蓝", spring, "2");
    await seedItem(apiCtx, "帆布鞋 wa07", "shoe", "白", spring, "2");
    await apiCtx.get("/auth/csrf");
    await apiCtx.post("/recommendations", {
      data: {
        occasion: "休闲",
        location: { lat: 31.2, lon: 121.5 },
        target_date: new Date().toISOString().slice(0, 10),
      },
    });

    // Turn off the toggle.
    await apiCtx.patch("/me/settings", { data: { weather_alert_enabled: false } });

    // Multiple /me/inbox calls: no alert should ever be created.
    for (let i = 0; i < 3; i++) {
      const r = await apiCtx.get("/me/inbox");
      const body = await r.json();
      expect(body.alerts).toEqual([]);
    }
  });

  // ---------- 10.3 ----------

  test("10.3: inbox shows the candidate link and the detail page hydrates from it", async ({ page }) => {
    const email = uniqueEmail("wa-08");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await authedApiContext(page);

    // Seed real clothing items so the candidate payload references
    // real item ids (the detail view will render their names).
    const spring = "spring,summer";
    const top = await seedItemReturningId(apiCtx, "白T wa08", "top", "白", spring, "1");
    const bottom = await seedItemReturningId(apiCtx, "牛仔裤 wa08", "bottom", "蓝", spring, "2");
    const shoe = await seedItemReturningId(apiCtx, "帆布鞋 wa08", "shoe", "白", spring, "2");

    // Inject an alert with an attached candidate. The 10.3 test
    // seed endpoint requires ALLOW_TEST_SEED=1 on the backend.
    const { alertId } = await seedAlertWithCandidate(apiCtx, [
      { ...top, color_primary: "白" },
      { ...bottom, color_primary: "蓝" },
      { ...shoe, color_primary: "白" },
    ]);

    // Visit the inbox and verify the link is rendered for the
    // alert (and only for the alert that has a candidate_json).
    await page.goto("/inbox");
    await expect(page.getByText("今天比上次冷 10°C,加件外套。")).toBeVisible();
    const link = page.getByRole("button", { name: /推荐 1 套搭配/ });
    await expect(link).toBeVisible();

    // Click the link → land on the candidate detail view with
    // `?from=alert&id=…` in the URL.
    await link.click();
    await expect(page).toHaveURL(new RegExp(`/recommend/candidate\\?.*from=alert.*id=${alertId}`));

    // The detail view should render the 4 axis rows + the total
    // score + the "采用此搭配" button. We assert on the total
    // (75.0 in the seed payload) and the "采用" button to confirm
    // the candidate hydrated from the alert.
    await expect(page.getByText("综合得分")).toBeVisible();
    await expect(page.getByText("75.0")).toBeVisible();
    await expect(page.getByRole("button", { name: /采用此搭配/ })).toBeVisible();
  });

  test("10.3: alert detail page lets the user adopt → /wear/history", async ({ page }) => {
    const email = uniqueEmail("wa-09");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await authedApiContext(page);

    // Seed real items so the adopt endpoint accepts the item ids
    // in the candidate payload.
    const spring = "spring,summer";
    const top = await seedItemReturningId(apiCtx, "白T wa09", "top", "白", spring, "1");
    const bottom = await seedItemReturningId(apiCtx, "牛仔裤 wa09", "bottom", "蓝", spring, "2");
    const shoe = await seedItemReturningId(apiCtx, "帆布鞋 wa09", "shoe", "白", spring, "2");
    await seedItem(apiCtx, "薄外套 wa09", "outer", "白", spring, "2");

    const { alertId } = await seedAlertWithCandidate(apiCtx, [
      { ...top, color_primary: "白" },
      { ...bottom, color_primary: "蓝" },
      { ...shoe, color_primary: "白" },
    ]);

    // Deep-link straight to the detail page.
    await page.goto(`/recommend/candidate?from=alert&id=${alertId}`);
    await expect(page.getByText("综合得分")).toBeVisible();

    // Tap "采用此搭配" → confirm dialog → "确认采用" → /wear/history.
    await page.getByRole("button", { name: /采用此搭配/ }).click();
    await page.getByRole("button", { name: /确认采用/ }).click();
    await expect(page).toHaveURL("/wear/history");
  });

  test("10.3: GET /me/inbox/{id} round-trips the candidate_json", async ({ page }) => {
    const email = uniqueEmail("wa-10");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await authedApiContext(page);

    // Empty wardrobe + a seeded alert with a candidate. The
    // HTTP round-trip just confirms the schema shape — the
    // hydration logic is the same path the Vue view takes.
    const { alertId } = await seedAlertWithCandidate(apiCtx, [
      { id: "synthetic-top", name: "白T", category: "top", color_primary: "白" },
    ]);

    const res = await apiCtx.get(`/me/inbox/${alertId}`);
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(body.candidate_json).not.toBeNull();
    expect(body.candidate_json.items.length).toBe(1);
    expect(body.candidate_json.score).toBeCloseTo(75.0);
  });

  test("10.3: GET /me/inbox/{id} 404s for other users' alerts", async ({ page }) => {
    // Register user A and seed an alert for them.
    const emailA = uniqueEmail("wa-11a");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const apiCtxA = await authedApiContext(page);
    const { alertId } = await seedAlertWithCandidate(apiCtxA, [
      { id: "synthetic-top", name: "白T", category: "top", color_primary: "白" },
    ]);

    // Register user B in a separate context and try to fetch A's
    // alert. Should be 404, not 200/403 — same shape as "doesn't
    // exist" so we don't leak alert ids across tenants.
    const emailB = uniqueEmail("wa-11b");
    await registerAndLogin(page, emailB, "longenoughpw1");
    const apiCtxB = await authedApiContext(page);
    const res = await apiCtxB.get(`/me/inbox/${alertId}`);
    expect(res.status()).toBe(404);
  });

  // ---------- 10.4 ----------

  test("10.4: bell badge shows unread count and disappears after auto-mark-read", async ({ page }) => {
    const email = uniqueEmail("wa-12");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await authedApiContext(page);

    // Seed real items + a fresh unread alert with a candidate.
    const spring = "spring,summer";
    const top = await seedItemReturningId(apiCtx, "白T wa12", "top", "白", spring, "1");
    const bottom = await seedItemReturningId(apiCtx, "牛仔裤 wa12", "bottom", "蓝", spring, "2");
    const shoe = await seedItemReturningId(apiCtx, "帆布鞋 wa12", "shoe", "白", spring, "2");
    const { alertId } = await seedAlertWithCandidate(apiCtx, [
      { ...top, color_primary: "白" },
      { ...bottom, color_primary: "蓝" },
      { ...shoe, color_primary: "白" },
    ]);

    // Land on / (HomeView). The bell's onMounted fetch should
    // populate unread_count → 1, which the bell renders as a
    // red badge with "1".
    await page.goto("/");
    const bell = page.locator("a[aria-label='消息中心']");
    await expect(bell).toBeVisible();
    await expect(bell).toHaveText(/1/);

    // Click the candidate link from the inbox. The detail view
    // mounts, fetches the alert, parses candidate_json, then
    // auto-calls POST /me/inbox/{id}/read because read_at is null.
    await bell.click();
    await expect(page).toHaveURL("/inbox");
    await page.getByRole("button", { name: /推荐 1 套搭配/ }).click();
    await expect(page).toHaveURL(new RegExp(`/recommend/candidate\\?.*from=alert.*id=${alertId}`));
    await expect(page.getByText("综合得分")).toBeVisible();

    // Give the auto-mark-read fetch a moment to land (then go
    // back to the home page and re-check the bell).
    await page.waitForTimeout(300);
    await page.goto("/");
    const bellAfter = page.locator("a[aria-label='消息中心']");
    await expect(bellAfter).toBeVisible();
    // The badge text is only rendered when hasUnread is true
    // (the conditional wraps the inner span), so the absence
    // of "1" inside the bell confirms unread_count dropped to 0.
    await expect(bellAfter).not.toHaveText(/1/);
  });

  test("10.4: POST /me/inbox/{id}/read is idempotent", async ({ page }) => {
    const email = uniqueEmail("wa-13");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await authedApiContext(page);
    await apiCtx.get("/auth/csrf");

    const { alertId } = await seedAlertWithCandidate(apiCtx, [
      { id: "synthetic-top", name: "白T", category: "top", color_primary: "白" },
    ]);

    // First mark-read: 200, read_at is a timestamp.
    const first = await apiCtx.post(`/me/inbox/${alertId}/read`);
    expect(first.status()).toBe(200);
    const firstBody = await first.json();
    expect(firstBody.read_at).not.toBeNull();

    // Second mark-read: still 200 (no 4xx/5xx), read_at unchanged.
    const second = await apiCtx.post(`/me/inbox/${alertId}/read`);
    expect(second.status()).toBe(200);
    const secondBody = await second.json();
    expect(secondBody.read_at).toBe(firstBody.read_at);

    // GET /me/inbox should report unread_count=0 (the seed above
    // only inserted one alert, now read).
    const inbox = await apiCtx.get("/me/inbox");
    const inboxBody = await inbox.json();
    expect(inboxBody.unread_count).toBe(0);
  });

  test("10.4: POST /me/inbox/{id}/read 404s for other users' alerts", async ({ page }) => {
    const emailA = uniqueEmail("wa-14a");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const apiCtxA = await authedApiContext(page);
    await apiCtxA.get("/auth/csrf");
    const { alertId } = await seedAlertWithCandidate(apiCtxA, [
      { id: "synthetic-top", name: "白T", category: "top", color_primary: "白" },
    ]);

    // User B tries to mark A's alert read. Should be 404 (same
    // shape as "doesn't exist" — no info leak).
    const emailB = uniqueEmail("wa-14b");
    await registerAndLogin(page, emailB, "longenoughpw1");
    const apiCtxB = await authedApiContext(page);
    await apiCtxB.get("/auth/csrf");
    const res = await apiCtxB.post(`/me/inbox/${alertId}/read`);
    expect(res.status()).toBe(404);

    // User A's alert remains unread (B's failed POST didn't
    // touch it).
    const inboxA = await apiCtxA.get("/me/inbox");
    const bodyA = await inboxA.json();
    expect(bodyA.unread_count).toBe(1);
  });

  test("10.4: weather_alert_enabled=false → existing alert still listed, but weather check skipped", async ({ page }) => {
    const email = uniqueEmail("wa-15");
    await registerAndLogin(page, email, "longenoughpw1");
    const apiCtx = await authedApiContext(page);
    await apiCtx.get("/auth/csrf");

    // Seed a real alert (using the test seed endpoint so we have
    // a deterministic row to assert against), then flip the
    // setting off. The existing alert is unaffected — only the
    // weather-check path skips new alerts.
    const { alertId } = await seedAlertWithCandidate(apiCtx, [
      { id: "synthetic-top", name: "白T", category: "top", color_primary: "白" },
    ]);

    // Confirm the alert is visible before the toggle.
    let inbox = await apiCtx.get("/me/inbox");
    let body = await inbox.json();
    expect(body.alerts.map((a: { id: string }) => a.id)).toContain(alertId);
    expect(body.unread_count).toBe(1);

    // Toggle off.
    const off = await apiCtx.patch("/me/settings", { data: { weather_alert_enabled: false } });
    expect(off.status()).toBe(200);

    // The existing alert should still appear in the list (we
    // don't retroactively hide rows when the user disables the
    // feature — that would feel like the alert was deleted).
    inbox = await apiCtx.get("/me/inbox");
    body = await inbox.json();
    expect(body.alerts.map((a: { id: string }) => a.id)).toContain(alertId);
  });
});
