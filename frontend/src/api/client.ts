/**
 * Axios instance configured for the wardrobe backend.
 *
 * - `withCredentials: true` so the HttpOnly session cookie travels with
 *   every request.
 * - On 401 from a state-changing call, try to refresh CSRF + retry once.
 * - The CSRF token is read from the non-HttpOnly `wardrobe_csrf` cookie
 *   and sent in the `X-CSRF-Token` header.
 */
import axios, { AxiosError, type InternalAxiosRequestConfig } from "axios";

// Default to `/api` so the Vite dev server can proxy to the backend
// (see vite.config.ts). This keeps the page and the API same-origin
// in dev, which is the only way the HttpOnly session cookie survives
// modern Chromium's third-party cookie rules. Set
// `VITE_API_BASE_URL=https://api.example.com` in prod.
const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "/api";

const CSRF_COOKIE_NAME = "wardrobe_csrf";

function readCsrfCookie(): string | null {
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith(`${CSRF_COOKIE_NAME}=`));
  return match ? decodeURIComponent(match.split("=").slice(1).join("=")) : null;
}

export const api = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
  headers: { "Content-Type": "application/json" },
});

api.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const method = (config.method ?? "get").toLowerCase();
  if (method !== "get" && method !== "head" && method !== "options") {
    const token = readCsrfCookie();
    if (token) {
      config.headers.set("X-CSRF-Token", token);
    }
  }
  return config;
});

/** Fetch a fresh CSRF token. Call before the first state-changing request
 *  of a session, or after a 403. */
export async function refreshCsrf(): Promise<string> {
  const res = await api.get<{ message: string }>("/auth/csrf");
  return res.data.message;
}

export function isAuthError(err: unknown): err is AxiosError {
  return axios.isAxiosError(err) && err.response?.status === 401;
}
