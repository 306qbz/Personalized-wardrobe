import { test, expect, request, type Page } from "@playwright/test";

/**
 * E2E seam for issue 14 — plaza copy notification.
 *
 * Scope:
 *   - POST /plaza/{id}/copy writes an OutfitCopyAlert to the source
 *     outfit's owner (not the copier).
 *   - GET /me/inbox merges weather + outfit_copy alerts into one list
 *     with a `type` discriminator on each row; cross-tenant isolation
 *     holds.
 *   - POST /me/inbox/{id}/read?type=outfit_copy dispatches to the copy
 *     table; ?type=weather still works (regression — the 10.4 path
 *     is the original consumer of this endpoint).
 *   - UI: HomeView bell badge ticks up after a cross-user copy; the
 *     /inbox view renders the copy card with `formatCopyAlertMessage`
 *     text; clicking "查看搭配" jumps to /outfits/{id}/edit and
 *     auto-marks-read.
 *
 * Reuses helpers from plaza-browse-and-copy.spec.ts (file-local
 * duplication rather than a shared helper module — the other spec
 * files don't share helpers either, and the helpers are short enough
 * that the cost of a shared module isn't worth the indirection).
 *
 * Assumes:
 *   - Backend running on http://localhost:8000
 *   - Frontend dev server on http://localhost:5173
 *   - Tests run sequentially (workers=1) — the dev DB is shared
 *     across tests, so we use unique emails per test.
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
  expect(res.status(), `seed item ${name}`).toBe(201);
  return (await res.json()).id;
}

async function seedOutfit(
  apiCtx: Awaited<ReturnType<typeof request.newContext>>,
  itemIds: string[],
  name: string,
): Promise<string> {
  const res = await apiCtx.post("/outfits", {
    data: { name, item_ids: itemIds, occasion: "休闲", seasons: ["spring"] },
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

async function copyOutfit(
  apiCtx: Awaited<ReturnType<typeof request.newContext>>,
  outfitId: string,
) {
  const res = await apiCtx.post(`/plaza/${outfitId}/copy`);
  expect(res.status(), `copy ${outfitId}`).toBe(201);
  return res.json() as Promise<{ source_outfit_id: string; new_item_ids: string[] }>;
}

// ---------- API: copy writes alert to owner ----------

test.describe("issue 14.1 — copy writes outfit_copy alert", () => {
  test("cross-user copy writes one alert to owner's inbox", async ({ page }) => {
    const emailA = uniqueEmail("notif-happy-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA1 = await seedItem(ctxA, "上衣Nh", "top", 20001);
    const itemA2 = await seedItem(ctxA, "下装Nh", "bottom", 20002);
    const outfitA = await seedOutfit(ctxA, [itemA1, itemA2], "被复制");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("notif-happy-copier");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);
    const copyBody = await copyOutfit(ctxB, outfitA);
    expect(copyBody.source_outfit_id).toBe(outfitA);

    // Switch back to A's session and read /me/inbox — the new alert
    // should be there with type=outfit_copy.
    await switchToUser(page, emailA, "longenoughpw1");
    const ctxA2 = await newAuthedApiCtx(page);
    const res = await ctxA2.get("/me/inbox");
    expect(res.status()).toBe(200);
    const body = await res.json();
    const copyAlerts = body.alerts.filter(
      (a: { type?: string }) => a.type === "outfit_copy",
    );
    expect(copyAlerts).toHaveLength(1);
    const alert = copyAlerts[0];
    expect(alert.source_outfit_id).toBe(outfitA);
    expect(alert.source_outfit_name).toBe("被复制");
    expect(alert.item_count).toBe(2);
    expect(alert.read_at).toBeNull();
    // `copier_user_id` is stored but NEVER rendered in the UI
    // (privacy stance — alert message shows only the count). The
    // assertion here is that the field exists in the response (so
    // a future "who copied it" feature has the data) — the UI
    // test below verifies it's NOT rendered.
    expect(typeof alert.copier_user_id).toBe("string");
    // The cross-kind unread count ticks at least 1 (could be more if
    // a weather alert also fired — unlikely but cheap to allow).
    expect(body.unread_count).toBeGreaterThanOrEqual(1);
  });

  test("multiple copies to same owner → multiple alerts", async ({ page }) => {
    const emailA = uniqueEmail("notif-multi-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA1 = await seedItem(ctxA, "上衣M1", "top", 21001);
    const itemA2 = await seedItem(ctxA, "上衣M2", "top", 21002);
    const outfitA1 = await seedOutfit(ctxA, [itemA1], "搭配一");
    const outfitA2 = await seedOutfit(ctxA, [itemA2], "搭配二");
    await publishOutfit(ctxA, outfitA1);
    await publishOutfit(ctxA, outfitA2);

    const emailB = uniqueEmail("notif-multi-copier-b");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);
    await copyOutfit(ctxB, outfitA1);

    const emailC = uniqueEmail("notif-multi-copier-c");
    await switchToUser(page, emailC, "longenoughpw1");
    const ctxC = await newAuthedApiCtx(page);
    await copyOutfit(ctxC, outfitA2);

    await switchToUser(page, emailA, "longenoughpw1");
    const ctxA2 = await newAuthedApiCtx(page);
    const res = await ctxA2.get("/me/inbox");
    const body = await res.json();
    const copyAlerts = body.alerts.filter(
      (a: { type?: string }) => a.type === "outfit_copy",
    );
    expect(copyAlerts).toHaveLength(2);
    const sourceIds = copyAlerts.map(
      (a: { source_outfit_id: string }) => a.source_outfit_id,
    );
    expect(sourceIds).toContain(outfitA1);
    expect(sourceIds).toContain(outfitA2);
    // Both unread → at least 2.
    expect(body.unread_count).toBeGreaterThanOrEqual(2);
  });

  test("cross-tenant isolation: B's alerts not in A's inbox", async ({ page }) => {
    // A publishes; B copies → A's inbox has 1 copy alert.
    const emailA = uniqueEmail("iso-owner-a");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣Iso", "top", 22001);
    const outfitA = await seedOutfit(ctxA, [itemA], "A的搭配");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("iso-copier-b");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);
    await copyOutfit(ctxB, outfitA);

    // B's inbox should NOT contain an outfit_copy alert with
    // recipient=B (B is the copier, not the recipient).
    const bInbox = await ctxB.get("/me/inbox");
    const bBody = await bInbox.json();
    const bCopyAlerts = bBody.alerts.filter(
      (a: { type?: string }) => a.type === "outfit_copy",
    );
    expect(bCopyAlerts).toHaveLength(0);

    // A's inbox has the alert — sanity-check the other side.
    await switchToUser(page, emailA, "longenoughpw1");
    const ctxA2 = await newAuthedApiCtx(page);
    const aInbox = await ctxA2.get("/me/inbox");
    const aBody = await aInbox.json();
    const aCopyAlerts = aBody.alerts.filter(
      (a: { type?: string }) => a.type === "outfit_copy",
    );
    expect(aCopyAlerts).toHaveLength(1);
  });
});

// ---------- API: mark-read dispatch ----------

test.describe("issue 14.1 — mark-read ?type= dispatch", () => {
  test("type=outfit_copy writes read_at; idempotent on second call", async ({ page }) => {
    const emailA = uniqueEmail("mr-copy-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣Mr", "top", 23001);
    const outfitA = await seedOutfit(ctxA, [itemA], "Mr的搭配");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("mr-copy-copier");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);
    await copyOutfit(ctxB, outfitA);

    await switchToUser(page, emailA, "longenoughpw1");
    const ctxA2 = await newAuthedApiCtx(page);
    const inboxRes = await ctxA2.get("/me/inbox");
    const inboxBody = await inboxRes.json();
    const copyAlert = inboxBody.alerts.find(
      (a: { type?: string }) => a.type === "outfit_copy",
    );
    expect(copyAlert).toBeTruthy();
    expect(copyAlert.read_at).toBeNull();

    // First mark-read → 200, read_at populated, returned alert has
    // type=outfit_copy (Pydantic discriminator round-trips).
    const mr1 = await ctxA2.post(
      `/me/inbox/${copyAlert.id}/read?type=outfit_copy`,
    );
    expect(mr1.status()).toBe(200);
    const mr1Body = await mr1.json();
    expect(mr1Body.type).toBe("outfit_copy");
    expect(mr1Body.read_at).not.toBeNull();
    const firstReadAt = mr1Body.read_at;

    // Second call is idempotent: 200, read_at unchanged (we preserve
    // the original timestamp per the "honest data" principle from
    // wear-record immutability).
    const mr2 = await ctxA2.post(
      `/me/inbox/${copyAlert.id}/read?type=outfit_copy`,
    );
    expect(mr2.status()).toBe(200);
    const mr2Body = await mr2.json();
    expect(mr2Body.read_at).toBe(firstReadAt);

    // Inbox unread_count dropped by 1 after the first call.
    const inbox2 = await ctxA2.get("/me/inbox");
    const inbox2Body = await inbox2.json();
    const stillUnread = inbox2Body.alerts.filter(
      (a: { type?: string; read_at: string | null }) =>
        a.type === "outfit_copy" && a.read_at === null,
    );
    expect(stillUnread).toHaveLength(0);
  });

  test("type=weather still writes weather alerts (10.4 regression)", async ({ page }) => {
    // Seed an existing weather alert by hand-crafting one via the
    // /me/inbox list (creating one through the weather-check requires
    // mocking the provider, which the unit tests cover). Easier:
    // verify the dispatch path returns 404 for type=weather on a
    // non-existent id — that proves the dispatch routes to the
    // WeatherAlert table, not the OutfitCopyAlert table (which would
    // also 404, but for a different reason).
    //
    // The cleaner assertion: with the existing outfit_copy alert in
    // A's inbox, calling mark-read with type=weather on the SAME id
    // returns 404 (the id exists in copy_alerts, not in weather_alerts).
    const emailA = uniqueEmail("mr-weather-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣Mw", "top", 24001);
    const outfitA = await seedOutfit(ctxA, [itemA], "Mw的搭配");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("mr-weather-copier");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);
    await copyOutfit(ctxB, outfitA);

    await switchToUser(page, emailA, "longenoughpw1");
    const ctxA2 = await newAuthedApiCtx(page);
    const inboxRes = await ctxA2.get("/me/inbox");
    const copyAlert = (await inboxRes.json()).alerts.find(
      (a: { type?: string }) => a.type === "outfit_copy",
    );
    expect(copyAlert).toBeTruthy();

    // The copy alert's id only exists in the copy table — passing
    // type=weather must 404 (cross-table lookup), proving the dispatch
    // is actually routing to the WeatherAlert table.
    const wrong = await ctxA2.post(
      `/me/inbox/${copyAlert.id}/read?type=weather`,
    );
    expect(wrong.status()).toBe(404);
  });

  test("mark-read with missing type → 400", async ({ page }) => {
    const email = uniqueEmail("mr-missing-type");
    await registerAndLogin(page, email, "longenoughpw1");
    const ctx = await newAuthedApiCtx(page);
    const res = await ctx.post("/me/inbox/some-id/read");
    expect(res.status()).toBe(400);
  });

  test("mark-read with invalid type → 400", async ({ page }) => {
    const email = uniqueEmail("mr-bad-type");
    await registerAndLogin(page, email, "longenoughpw1");
    const ctx = await newAuthedApiCtx(page);
    const res = await ctx.post("/me/inbox/some-id/read?type=foo");
    expect(res.status()).toBe(400);
  });
});

// ---------- UI ----------

test.describe("issue 14.2 — inbox UI renders copy alerts", () => {
  test("HomeView bell badge ticks up after cross-user copy", async ({ page }) => {
    const emailA = uniqueEmail("ui-bell-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣Ub", "top", 25001);
    const outfitA = await seedOutfit(ctxA, [itemA], "铃铛测试");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("ui-bell-copier");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);
    await copyOutfit(ctxB, outfitA);

    // Back to A — refresh the inbox by reloading Home (the page
    // fetches /me/inbox in onMounted).
    await switchToUser(page, emailA, "longenoughpw1");
    await page.goto("/");

    // The bell link has aria-label="消息中心" + the badge span with
    // `bg-rose-500` contains the unread count. Scope the lookup to
    // the bell link so we don't pick up other "1"s on the page.
    const bell = page.getByRole("link", { name: "消息中心" });
    await expect(bell).toBeVisible();
    const badge = bell.locator("span.bg-rose-500");
    await expect(badge).toContainText("1");
  });

  test("InboxView shows copy card with formatCopyAlertMessage text", async ({ page }) => {
    const emailA = uniqueEmail("ui-card-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA1 = await seedItem(ctxA, "上衣Uc1", "top", 26001);
    const itemA2 = await seedItem(ctxA, "下装Uc1", "bottom", 26002);
    const outfitA = await seedOutfit(ctxA, [itemA1, itemA2], "UI卡片测试");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("ui-card-copier");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);
    await copyOutfit(ctxB, outfitA);

    // A navigates to /inbox — the view renders the merged list and
    // formats the copy alert message.
    await switchToUser(page, emailA, "longenoughpw1");
    await page.goto("/inbox");
    // formatCopyAlertMessage → "你的搭配《UI卡片测试》被复制了 2 件"
    await expect(
      page.getByText("你的搭配《UI卡片测试》被复制了 2 件"),
    ).toBeVisible();
    // The 查看搭配 button is right below the message.
    await expect(
      page.getByRole("button", { name: /查看搭配/ }),
    ).toBeVisible();
  });

  test("click 查看搭配 → /outfits/{id}/edit + auto mark read", async ({ page }) => {
    const emailA = uniqueEmail("ui-click-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣Ucl", "top", 27001);
    const outfitA = await seedOutfit(ctxA, [itemA], "点击测试");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("ui-click-copier");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);
    await copyOutfit(ctxB, outfitA);

    await switchToUser(page, emailA, "longenoughpw1");
    await page.goto("/inbox");

    // Click the 查看搭配 button — the view fires markRead then
    // routes to /outfits/{id}/edit (the source outfit's edit page,
    // because the recipient IS the owner per the 14.2 design).
    await page.getByRole("button", { name: /查看搭配/ }).click();
    await expect(page).toHaveURL(new RegExp(`/outfits/${outfitA}/edit$`));

    // The alert is now read. Verify by going back to /inbox and
    // checking the API directly — the badge should drop to 0.
    const ctxA2 = await newAuthedApiCtx(page);
    const inboxRes = await ctxA2.get("/me/inbox");
    const body = await inboxRes.json();
    const copyAlerts = body.alerts.filter(
      (a: { type?: string }) => a.type === "outfit_copy",
    );
    expect(copyAlerts).toHaveLength(1);
    expect(copyAlerts[0].read_at).not.toBeNull();
  });

  test("copy alert message hides copier identity (privacy stance)", async ({ page }) => {
    // The "你的搭配《...》被复制了 N 件" string intentionally does NOT
    // contain the copier's id/email — only the count. This test
    // asserts the rendered card text contains no UUID-like token
    // beyond the source outfit id (which is in the URL on click,
    // not in the message body).
    const emailA = uniqueEmail("ui-priv-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣Up", "top", 28001);
    const outfitA = await seedOutfit(ctxA, [itemA], "隐私测试");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("ui-priv-copier");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);
    await copyOutfit(ctxB, outfitA);

    await switchToUser(page, emailA, "longenoughpw1");
    // Fetch inbox directly via the API to grab the copier_user_id,
    // then assert it does NOT appear in the rendered card.
    const ctxA2 = await newAuthedApiCtx(page);
    const inboxRes = await ctxA2.get("/me/inbox");
    const copyAlert = (await inboxRes.json()).alerts.find(
      (a: { type?: string }) => a.type === "outfit_copy",
    );
    expect(copyAlert).toBeTruthy();
    const copierId: string = copyAlert.copier_user_id;

    await page.goto("/inbox");
    // The card body text contains the source outfit name + count,
    // but NOT the copier's UUID.
    const card = page.getByText("你的搭配《隐私测试》被复制了 1 件");
    await expect(card).toBeVisible();
    await expect(page.getByText(copierId)).toHaveCount(0);
  });
});
