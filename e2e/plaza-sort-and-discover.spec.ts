import { test, expect, request, type Page } from "@playwright/test";

/**
 * E2E seam for issue 15 — plaza sort & discover.
 *
 * Scope:
 *   - GET /plaza (no sort param) → recent, byte-identical to 13.x
 *   - GET /plaza?sort=recent → same as default
 *   - GET /plaza?sort=popular → orders by 7-UTC-day window
 *     COUNT(*) DESC, tiebreaks by `published_at DESC`
 *   - GET /plaza?sort=popular: 0-copy outfits still appear, at the
 *     bottom of the list (sorted among themselves by `published_at DESC`)
 *   - GET /plaza?sort=popular + occasion/season filter compose
 *   - GET /plaza?sort=foo → 422 (FastAPI Query pattern validation)
 *   - PlazaView shows segmented control with 最新 active by default;
 *     clicking 最多复制 triggers GET /plaza?sort=popular; URL doesn't
 *     persist sort; refreshing PlazaView resets sort to recent.
 *
 * NOT covered here (covered by `test_plaza_sort.py` unit tests in 15.1):
 *   - OutfitCopy.copied_at backdated to before the 7-day window:
 *     the HTTP copy endpoint always stamps `now(utc)`, so we can't
 *     drive this path via E2E. The unit tests inject rows directly
 *     with arbitrary `copied_at`.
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
 *   - 50ms sleep between publishes so SQLite's second-precision
 *     `published_at` doesn't collide (same pattern as 13.2).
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
  color = "白",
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
      color_primary: color,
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
  name = "测试搭配",
  occasion = "休闲",
): Promise<string> {
  const res = await apiCtx.post("/outfits", {
    data: { name, item_ids: itemIds, occasion, seasons: ["spring"] },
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

/** Sleep helper — used between `publishOutfit` calls so SQLite's
 *  second-precision `published_at` gets distinct values. 50ms is
 *  enough wall time for the underlying datetime arithmetic to land
 *  on a different `datetime.now()` second on every dev box. */
function delay(ms: number) {
  return new Promise((r) => setTimeout(r, ms));
}

// ============================================================
// API: ?sort= param
// ============================================================

test.describe("issue 15.1 — GET /plaza?sort= parameter", () => {
  test("default (no sort param) returns outfits by published_at DESC", async ({ page }) => {
    // Seed owner + 3 outfits with distinct published_at.
    const emailA = uniqueEmail("sort-default-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣Sd", "top", 30001);

    const outfitOld = await seedOutfit(ctxA, [itemA], "旧搭配");
    await publishOutfit(ctxA, outfitOld);
    await delay(50);
    const outfitMid = await seedOutfit(ctxA, [itemA], "中搭配");
    await publishOutfit(ctxA, outfitMid);
    await delay(50);
    const outfitNew = await seedOutfit(ctxA, [itemA], "新搭配");
    await publishOutfit(ctxA, outfitNew);

    // B views the plaza — filter by name to skip leftovers from
    // other tests in the shared dev DB.
    const emailB = uniqueEmail("sort-default-viewer");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);

    const res = await ctxB.get("/plaza");
    expect(res.status()).toBe(200);
    const body = await res.json();
    const names: string[] = body.items
      .filter((i: { name: string }) => ["旧搭配", "中搭配", "新搭配"].includes(i.name))
      .map((i: { name: string }) => i.name);
    expect(names).toEqual(["新搭配", "中搭配", "旧搭配"]);
  });

  test("explicit sort=recent matches default", async ({ page }) => {
    const emailA = uniqueEmail("sort-recent-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣Sr", "top", 31001);
    const outfitA = await seedOutfit(ctxA, [itemA], "显式recent");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("sort-recent-viewer");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);

    const defaultRes = await ctxB.get("/plaza");
    const explicitRes = await ctxB.get("/plaza?sort=recent");
    const defaultBody = await defaultRes.json();
    const explicitBody = await explicitRes.json();
    // Both responses include the just-published outfit (the rest of
    // the ordering depends on dev-DB leftovers — we only assert our
    // row is present in both, and the responses are byte-identical
    // when restricted to it).
    const defaultRow = defaultBody.items.find(
      (i: { id: string }) => i.id === outfitA,
    );
    const explicitRow = explicitBody.items.find(
      (i: { id: string }) => i.id === outfitA,
    );
    expect(defaultRow).toBeTruthy();
    expect(explicitRow).toBeTruthy();
    expect(defaultRow).toEqual(explicitRow);
  });

  test("sort=popular orders by 7-day window copy count DESC", async ({ page }) => {
    // A publishes 3 outfits. B copies Top twice (two different users),
    // C copies Mid once. Bot stays at 0.
    const emailA = uniqueEmail("sort-popular-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣Sp", "top", 32001);

    const outfitTop = await seedOutfit(ctxA, [itemA], "热门Top");
    await publishOutfit(ctxA, outfitTop);
    await delay(50);
    const outfitMid = await seedOutfit(ctxA, [itemA], "一般Mid");
    await publishOutfit(ctxA, outfitMid);
    await delay(50);
    const outfitBot = await seedOutfit(ctxA, [itemA], "冷门Bot");
    await publishOutfit(ctxA, outfitBot);

    // B copies Top.
    const emailB = uniqueEmail("sort-popular-b");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);
    await copyOutfit(ctxB, outfitTop);
    // C copies Top.
    const emailC = uniqueEmail("sort-popular-c");
    await switchToUser(page, emailC, "longenoughpw1");
    const ctxC = await newAuthedApiCtx(page);
    await copyOutfit(ctxC, outfitTop);
    // D copies Mid.
    const emailD = uniqueEmail("sort-popular-d");
    await switchToUser(page, emailD, "longenoughpw1");
    const ctxD = await newAuthedApiCtx(page);
    await copyOutfit(ctxD, outfitMid);

    // E browses with sort=popular.
    const emailE = uniqueEmail("sort-popular-viewer");
    await switchToUser(page, emailE, "longenoughpw1");
    const ctxE = await newAuthedApiCtx(page);
    const res = await ctxE.get("/plaza?sort=popular");
    expect(res.status()).toBe(200);
    const body = await res.json();
    const byName: Record<string, number> = {};
    for (const i of body.items as { name: string; copy_count: number }[]) {
      if (["热门Top", "一般Mid", "冷门Bot"].includes(i.name)) {
        byName[i.name] = i.copy_count;
      }
    }
    // copy_count is the all-time count (13.1 semantics, decoupled
    // from the sort window). It's still 2/1/0 here because all 3
    // copies just happened in-window, but we assert the SORT order,
    // not the count (which 13.2 already pins).
    expect(byName["热门Top"]).toBe(2);
    expect(byName["一般Mid"]).toBe(1);
    expect(byName["冷门Bot"]).toBe(0);

    // Filter the response to our 3 rows and check order:
    // Top (cnt=2) > Mid (cnt=1) > Bot (cnt=0).
    const ours = (body.items as { name: string }[])
      .filter((i) => ["热门Top", "一般Mid", "冷门Bot"].includes(i.name))
      .map((i) => i.name);
    expect(ours).toEqual(["热门Top", "一般Mid", "冷门Bot"]);
  });

  test("sort=popular tiebreaks by published_at DESC when counts are equal", async ({ page }) => {
    // A publishes TwoOutfits, both get count=2 (copied by 2 users each).
    const emailA = uniqueEmail("sort-tie-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣St", "top", 33001);

    const outfitOld = await seedOutfit(ctxA, [itemA], "并列旧");
    await publishOutfit(ctxA, outfitOld);
    await delay(50);
    const outfitNew = await seedOutfit(ctxA, [itemA], "并列新");
    await publishOutfit(ctxA, outfitNew);

    // B copies old; C copies old → old has count=2.
    const emailB = uniqueEmail("sort-tie-b");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);
    await copyOutfit(ctxB, outfitOld);
    const emailC = uniqueEmail("sort-tie-c");
    await switchToUser(page, emailC, "longenoughpw1");
    const ctxC = await newAuthedApiCtx(page);
    await copyOutfit(ctxC, outfitOld);

    // D copies new; E copies new → new has count=2.
    const emailD = uniqueEmail("sort-tie-d");
    await switchToUser(page, emailD, "longenoughpw1");
    const ctxD = await newAuthedApiCtx(page);
    await copyOutfit(ctxD, outfitNew);
    const emailE = uniqueEmail("sort-tie-e");
    await switchToUser(page, emailE, "longenoughpw1");
    const ctxE = await newAuthedApiCtx(page);
    await copyOutfit(ctxE, outfitNew);

    // F browses. Tiebreak puts the newer (并列新) before the older
    // (并列旧) despite equal counts.
    const emailF = uniqueEmail("sort-tie-viewer");
    await switchToUser(page, emailF, "longenoughpw1");
    const ctxF = await newAuthedApiCtx(page);
    const res = await ctxF.get("/plaza?sort=popular");
    expect(res.status()).toBe(200);
    const body = await res.json();
    const ours = (body.items as { name: string }[])
      .filter((i) => ["并列旧", "并列新"].includes(i.name))
      .map((i) => i.name);
    expect(ours).toEqual(["并列新", "并列旧"]);
  });

  test("sort=popular composes with occasion filter", async ({ page }) => {
    // A publishes office (occasion=上班) and casual (occasion=休闲),
    // both copied twice. With sort=popular + occasion=上班, only
    // office survives.
    const emailA = uniqueEmail("sort-occ-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣So", "top", 34001);

    const office = await seedOutfit(ctxA, [itemA], "上班POP", "上班");
    await publishOutfit(ctxA, office);
    await delay(50);
    const casual = await seedOutfit(ctxA, [itemA], "休闲POP", "休闲");
    await publishOutfit(ctxA, casual);

    const emailB = uniqueEmail("sort-occ-b");
    await switchToUser(page, emailB, "longenoughpw1");
    const ctxB = await newAuthedApiCtx(page);
    await copyOutfit(ctxB, office);
    const emailC = uniqueEmail("sort-occ-c");
    await switchToUser(page, emailC, "longenoughpw1");
    const ctxC = await newAuthedApiCtx(page);
    await copyOutfit(ctxC, office);
    const emailD = uniqueEmail("sort-occ-d");
    await switchToUser(page, emailD, "longenoughpw1");
    const ctxD = await newAuthedApiCtx(page);
    await copyOutfit(ctxD, casual);
    const emailE = uniqueEmail("sort-occ-e");
    await switchToUser(page, emailE, "longenoughpw1");
    const ctxE = await newAuthedApiCtx(page);
    await copyOutfit(ctxE, casual);

    const emailF = uniqueEmail("sort-occ-viewer");
    await switchToUser(page, emailF, "longenoughpw1");
    const ctxF = await newAuthedApiCtx(page);
    const res = await ctxF.get("/plaza?sort=popular&occasion=上班");
    expect(res.status()).toBe(200);
    const body = await res.json();
    const names = (body.items as { name: string }[])
      .filter((i) => ["上班POP", "休闲POP"].includes(i.name))
      .map((i) => i.name);
    // Only 上班POP survives the occasion filter.
    expect(names).toEqual(["上班POP"]);
  });

  test("sort=foo returns 422 (FastAPI pattern validation)", async ({ page }) => {
    const email = uniqueEmail("sort-invalid");
    await registerAndLogin(page, email, "longenoughpw1");
    const ctx = await newAuthedApiCtx(page);
    const res = await ctx.get("/plaza?sort=foo");
    expect(res.status()).toBe(422);
  });
});

// ============================================================
// UI: PlazaView segmented control
// ============================================================

test.describe("issue 15.2 — PlazaView sort tabs", () => {
  test("segmented control shows 最新 active by default", async ({ page }) => {
    // Seed one public outfit so /plaza has at least one card to
    // render — the segmented control itself is visible regardless,
    // but having a card makes the page mount and the store fetch
    // happen, which is when we assert default state.
    const emailA = uniqueEmail("ui-default-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣Ud", "top", 35001);
    const outfitA = await seedOutfit(ctxA, [itemA], "默认最新");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("ui-default-viewer");
    await switchToUser(page, emailB, "longenoughpw1");
    await page.goto("/plaza");

    // Both tabs visible.
    const recentTab = page.getByRole("button", { name: "最新" });
    const popularTab = page.getByRole("button", { name: "最多复制" });
    await expect(recentTab).toBeVisible();
    await expect(popularTab).toBeVisible();

    // Default active styling: the active tab gets `shadow-sm`
    // (the segmented-control "lit" treatment, see PlazaView.vue).
    await expect(recentTab).toHaveClass(/shadow-sm/);
    await expect(popularTab).not.toHaveClass(/shadow-sm/);
  });

  test("clicking 最多复制 triggers /plaza?sort=popular; URL unchanged", async ({ page }) => {
    const emailA = uniqueEmail("ui-popular-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣Up", "top", 36001);
    const outfitA = await seedOutfit(ctxA, [itemA], "Tab切换测试");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("ui-popular-viewer");
    await switchToUser(page, emailB, "longenoughpw1");
    await page.goto("/plaza");

    // Wait for the initial /plaza request to settle so we can isolate
    // the request triggered by the tab click from the mount fetch.
    await page.waitForResponse((r) =>
      r.url().includes("/plaza?") &&
      !r.url().match(/\/plaza\/[^?]+/),
    );

    // Click popular tab and wait for the resulting /plaza?sort=popular
    // request. The store sends the sort param when it's not the
    // default; recent (default) is omitted from the URL.
    const popularResp = page.waitForResponse((r) => {
      const url = r.url();
      return (
        url.includes("/plaza") &&
        !url.match(/\/plaza\/[^/?]+/) &&
        url.includes("sort=popular")
      );
    });
    await page.getByRole("button", { name: "最多复制" }).click();
    const resp = await popularResp;
    expect(resp.status()).toBe(200);

    // URL didn't change — sort is session-scoped, not URL-persisted.
    await expect(page).toHaveURL(/\/plaza$/);

    // Active styling swapped to popular tab.
    await expect(page.getByRole("button", { name: "最多复制" })).toHaveClass(
      /shadow-sm/,
    );
    await expect(page.getByRole("button", { name: "最新" })).not.toHaveClass(
      /shadow-sm/,
    );
  });

  test("clicking 最新 a second time after switching is a no-op (no extra request)", async ({ page }) => {
    const emailA = uniqueEmail("ui-noop-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣Un", "top", 37001);
    const outfitA = await seedOutfit(ctxA, [itemA], "短路测试");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("ui-noop-viewer");
    await switchToUser(page, emailB, "longenoughpw1");
    await page.goto("/plaza");

    // Settle initial fetch.
    await page.waitForResponse((r) =>
      r.url().includes("/plaza?") && !r.url().match(/\/plaza\/[^?]+/),
    );

    // Switch to popular, wait for it to settle.
    await page.getByRole("button", { name: "最多复制" }).click();
    await page.waitForResponse((r) =>
      r.url().includes("sort=popular") && !r.url().match(/\/plaza\/[^/?]+/),
    );

    // Click 最新 — should NOT trigger a network round-trip because
    // setSort guards re-fetches in the same mode (waitForRequest
    // would hang; we use a 1s timeout to confirm "no request").
    let extraRequest = false;
    const handler = (req: import("@playwright/test").Request) => {
      const url = req.url();
      if (
        url.includes("/plaza?") &&
        !url.match(/\/plaza\/[^/?]+/) &&
        // The original recent fetch omits sort=. We just need to
        // confirm no NEW request fires here. Even if it did (e.g.
        // a bug), the request count after click is what matters.
        !url.includes("sort=")
      ) {
        extraRequest = true;
      }
    };
    page.on("request", handler);
    await page.getByRole("button", { name: "最新" }).click();
    await delay(500);
    page.off("request", handler);
    expect(extraRequest).toBe(false);
  });

  test("refreshing PlazaView resets sort to recent", async ({ page }) => {
    const emailA = uniqueEmail("ui-refresh-owner");
    await registerAndLogin(page, emailA, "longenoughpw1");
    const ctxA = await newAuthedApiCtx(page);
    const itemA = await seedItem(ctxA, "上衣Ur", "top", 38001);
    const outfitA = await seedOutfit(ctxA, [itemA], "刷新测试");
    await publishOutfit(ctxA, outfitA);

    const emailB = uniqueEmail("ui-refresh-viewer");
    await switchToUser(page, emailB, "longenoughpw1");
    await page.goto("/plaza");
    await page.waitForResponse((r) =>
      r.url().includes("/plaza?") && !r.url().match(/\/plaza\/[^?]+/),
    );

    // Switch to popular.
    await page.getByRole("button", { name: "最多复制" }).click();
    await page.waitForResponse((r) =>
      r.url().includes("sort=popular") && !r.url().match(/\/plaza\/[^/?]+/),
    );
    await expect(page.getByRole("button", { name: "最多复制" })).toHaveClass(
      /shadow-sm/,
    );

    // Full reload — sort is store-state only, no URL persistence, so
    // a refresh should land back on the default `recent` mode.
    await page.reload();
    await expect(page.getByRole("button", { name: "最新" })).toHaveClass(
      /shadow-sm/,
    );
    await expect(page.getByRole("button", { name: "最多复制" })).not.toHaveClass(
      /shadow-sm/,
    );
  });
});