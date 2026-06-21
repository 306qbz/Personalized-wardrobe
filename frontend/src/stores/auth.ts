/**
 * Auth Pinia store: current user, loading/error state, and the auth actions.
 * Persists nothing to localStorage — the session lives in an HttpOnly cookie.
 */
import { defineStore } from "pinia";
import { ref } from "vue";
import { api, isAuthError, refreshCsrf } from "@/api/client";

export interface AuthUser {
  id: string;
  email: string;
  created_at: string;
  /** Issue 10: weather-alert opt-out toggle. Default `true` server-side. */
  weather_alert_enabled: boolean;
}

export const useAuthStore = defineStore("auth", () => {
  const user = ref<AuthUser | null>(null);
  const loading = ref(false);
  const error = ref<string | null>(null);

  async function fetchMe(): Promise<void> {
    try {
      // `/auth/me` returns `null` (200 OK) for signed-out callers — see
      // backend `app/routers/auth.py::me`. The previous implementation
      // 401'd in that case, which surfaced as a browser-level
      // "Failed to load resource" console error on every page mount
      // (issue B2 in the 2026-06-20 UX audit). Treat null as the
      // signed-out branch and only log real errors.
      const res = await api.get<AuthUser | null>("/auth/me");
      user.value = res.data;
    } catch (err) {
      if (!isAuthError(err)) {
        console.error("[auth] fetchMe unexpected error", err);
      }
      user.value = null;
    }
  }

  async function register(email: string, password: string): Promise<boolean> {
    loading.value = true;
    error.value = null;
    try {
      await refreshCsrf();
      const res = await api.post<AuthUser>("/auth/register", { email, password });
      user.value = res.data;
      return true;
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "注册失败,请稍后重试";
      return false;
    } finally {
      loading.value = false;
    }
  }

  async function login(email: string, password: string): Promise<boolean> {
    loading.value = true;
    error.value = null;
    try {
      await refreshCsrf();
      const res = await api.post<AuthUser>("/auth/login", { email, password });
      user.value = res.data;
      return true;
    } catch (err: any) {
      // Per acceptance criteria: don't distinguish "no such email" from
      // "wrong password". Backend already returns a single message.
      const detail = err?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "登录失败,请稍后重试";
      return false;
    } finally {
      loading.value = false;
    }
  }

  async function logout(): Promise<void> {
    try {
      await api.post("/auth/logout");
    } finally {
      user.value = null;
    }
  }

  async function requestPasswordReset(email: string): Promise<string> {
    try {
      await refreshCsrf();
      const res = await api.post<{ message: string }>("/auth/password-reset", { email });
      return res.data.message;
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      throw new Error(typeof detail === "string" ? detail : "请求失败");
    }
  }

  async function confirmPasswordReset(token: string, newPassword: string): Promise<string> {
    try {
      await refreshCsrf();
      const res = await api.post<{ message: string }>("/auth/password-reset/confirm", {
        token,
        new_password: newPassword,
      });
      return res.data.message;
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      throw new Error(typeof detail === "string" ? detail : "重置失败");
    }
  }

  return {
    user,
    loading,
    error,
    fetchMe,
    register,
    login,
    logout,
    requestPasswordReset,
    confirmPasswordReset,
  };
});
