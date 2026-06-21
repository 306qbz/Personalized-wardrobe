import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
import { fileURLToPath, URL } from "node:url";

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      // Mirrors `tsconfig.json`'s `paths` mapping. Without this,
      // Vite/Rollup can't resolve `@/...` imports at bundle time
      // (vue-tsc is happy because the tsconfig path mapping is
      // enough for type-checking, but the bundler needs its own
      // resolution).
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  server: {
    port: 5173,
    strictPort: true,
    // Proxy /api/* to the FastAPI backend so the dev server is
    // same-origin with the page. Avoids third-party cookie
    // restrictions in modern Chromium that silently drop Set-Cookie
    // on cross-site XHR responses (SameSite=Lax is not enough when
    // the page is on 127.0.0.1 and the API on localhost).
    proxy: {
      "/api": {
        target: "http://localhost:8001",
        changeOrigin: true,
        // Strip the /api prefix so /api/auth/me → /auth/me upstream.
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
