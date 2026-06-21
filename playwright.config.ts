import { defineConfig, devices } from "@playwright/test";

/**
 * E2E config for issue 01's "register → login → protected → logout" seam.
 *
 * Assumes:
 *   - Backend running on http://localhost:8000 (start with `uvicorn` in backend/)
 *   - Frontend dev server on http://localhost:5173 (`npm run dev` in frontend/)
 *   - Backend was started with FRONTEND_ORIGIN=http://localhost:5173
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,  // auth tests share a single test DB — keep sequential
  workers: 1,
  reporter: [["list"]],
  timeout: 30_000,
  use: {
    baseURL: "http://localhost:5173",
    trace: "on-first-retry",
  },
  projects: [
    {
      name: "mobile-chrome",
      use: { ...devices["Pixel 7"] },
    },
  ],
});
