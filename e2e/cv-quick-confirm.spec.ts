import { test, expect, request, type Page } from "@playwright/test";

/**
 * E2E seam for issue 03 — photo-first entry via /quick, then confirm.
 *
 * The CV call is in-process on the backend (`asyncio.create_task`), so the
 * UI flow is: POST /clothing-items/quick → poll GET /clothing-items/{id}
 * until `cv_raw_response` is populated → PATCH /clothing-items/{id}/confirm.
 *
 * Uses a 1x1 PNG (base64-decoded) as the upload fixture so we don't depend
 * on any external assets. Same fixture as clothing-items.spec.ts.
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
 * Polls the item via API until `cv_raw_response` is populated (either with
 * a provider payload, or with `{"error": ...}` on failure). Returns the
 * final payload. Times out after ~3s.
 */
async function waitForCvComplete(
  apiCtx: Awaited<ReturnType<typeof request.newContext>>,
  itemId: string,
): Promise<{ status: number; cv: Record<string, unknown> | null }> {
  const deadline = Date.now() + 3000;
  let lastStatus = 0;
  let lastCv: Record<string, unknown> | null = null;
  while (Date.now() < deadline) {
    const res = await apiCtx.get(`/clothing-items/${itemId}`);
    lastStatus = res.status();
    if (res.ok()) {
      const body = await res.json();
      lastCv = body.cv_raw_response;
      if (lastCv !== null && lastCv !== undefined) {
        return { status: lastStatus, cv: lastCv };
      }
    }
    await new Promise((r) => setTimeout(r, 50));
  }
  return { status: lastStatus, cv: lastCv };
}

test.describe("clothing CV quick + confirm (issue 03)", () => {
  test("quick → CV fills fields → confirm with overrides → status=confirmed", async ({
    page,
    request: apiReq,
  }) => {
    const email = uniqueEmail("cv");
    await registerAndLogin(page, email, "longenoughpw1");

    // 1. Hit /quick with just the image — body is still pending at this point.
    const storage = await page.context().storageState();
    const apiCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: storage,
    });
    const quickRes = await apiCtx.post("/clothing-items/quick", {
      multipart: {
        file: { name: "t-shirt.png", mimeType: "image/png", buffer: TINY_PNG },
      },
    });
    expect(quickRes.status()).toBe(201);
    const created = await quickRes.json();
    expect(created.status).toBe("pending");
    expect(created.source).toBe("cv");
    expect(created.image_url).toMatch(/\/uploads\//);
    expect(created.cv_raw_response).toBeNull();
    const itemId: string = created.id;

    // 2. Poll until the background CV task writes cv_raw_response.
    const { cv } = await waitForCvComplete(apiCtx, itemId);
    expect(cv).not.toBeNull();
    // Mock provider is deterministic; it should never produce {"error": ...}
    // unless CV_FORCE_FAIL / CV_FAIL_RATE was set. The test backend runs
    // with no CV env vars, so we expect a normal payload.
    expect((cv as Record<string, unknown>).error).toBeUndefined();

    // 3. Pull the suggestion fields via GET, then PATCH /confirm with a
    //    season override (the user wants to add autumn in addition).
    const filled = await (await apiCtx.get(`/clothing-items/${itemId}`)).json();
    expect(filled.status).toBe("pending");
    expect(filled.color_primary).not.toBe(""); // mock should have set it
    expect(Array.isArray(filled.seasons)).toBe(true);

    const confirmRes = await apiCtx.patch(`/clothing-items/${itemId}/confirm`, {
      data: {
        name: "白T 002",
        seasons: Array.from(new Set([...filled.seasons, "autumn"])),
      },
    });
    expect(confirmRes.ok()).toBeTruthy();
    const confirmed = await confirmRes.json();
    expect(confirmed.status).toBe("confirmed");
    expect(confirmed.name).toBe("白T 002");
    expect(confirmed.seasons).toContain("autumn");
    // CV-suggested color was kept (not overridden)
    expect(confirmed.color_primary).toBe(filled.color_primary);
    // raw payload is preserved
    expect(confirmed.cv_raw_response).not.toBeNull();

    // 4. The wardrobe shows the confirmed item with the new name.
    await page.goto("/wardrobe");
    await expect(page.getByText("白T 002")).toBeVisible();
  });

  test("dedupe: quick with the same image twice returns 409 the second time", async ({
    page,
    request: apiReq,
  }) => {
    const email = uniqueEmail("cv-dup");
    await registerAndLogin(page, email, "longenoughpw1");

    const storage = await page.context().storageState();
    const apiCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: storage,
    });

    const first = await apiCtx.post("/clothing-items/quick", {
      multipart: {
        file: { name: "hat.png", mimeType: "image/png", buffer: TINY_PNG },
      },
    });
    expect(first.status()).toBe(201);

    const second = await apiCtx.post("/clothing-items/quick", {
      multipart: {
        file: { name: "hat.png", mimeType: "image/png", buffer: TINY_PNG },
      },
    });
    expect(second.status()).toBe(409);

    // The first item is still there and the wardrobe didn't grow.
    await page.goto("/wardrobe");
    const items = page.locator("ul > li");
    await expect(items).toHaveCount(1);
  });

  test("confirm rejects an empty seasons list with 400", async ({
    page,
    request: apiReq,
  }) => {
    const email = uniqueEmail("cv-bad");
    await registerAndLogin(page, email, "longenoughpw1");

    const storage = await page.context().storageState();
    const apiCtx = await request.newContext({
      baseURL: "http://localhost:8000",
      storageState: storage,
    });

    const quickRes = await apiCtx.post("/clothing-items/quick", {
      multipart: {
        file: { name: "scarf.png", mimeType: "image/png", buffer: TINY_PNG },
      },
    });
    expect(quickRes.status()).toBe(201);
    const itemId: string = (await quickRes.json()).id;

    // Pydantic rejects empty arrays via min_length=1 → 422, not 400.
    // Sending no seasons keeps CV's suggestion, so we send the wrong shape
    // to confirm the API rejects it.
    const badRes = await apiCtx.patch(`/clothing-items/${itemId}/confirm`, {
      data: { seasons: [] },
    });
    expect(badRes.status()).toBe(422);
  });
});