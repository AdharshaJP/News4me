import axios, { AxiosError, InternalAxiosRequestConfig } from "axios";
import type { AuthResponse } from "../types";

// The access token lives only in memory; the refresh token is an httpOnly cookie the JS never sees.
let accessToken: string | null = null;
let onSessionExpired: (() => void) | null = null;
let refreshing: Promise<string | null> | null = null;

export const setAccessToken = (t: string | null) => {
  accessToken = t;
};
export const getAccessToken = () => accessToken;
export const setSessionExpiredHandler = (fn: (() => void) | null) => {
  onSessionExpired = fn;
};

export const api = axios.create({ baseURL: import.meta.env.VITE_API_URL ?? "", withCredentials: true, timeout: 90_000 });

api.interceptors.request.use((config) => {
  if (accessToken) config.headers.Authorization = `Bearer ${accessToken}`;
  return config;
});

/** Single-flight refresh: concurrent 401s share one rotation (refresh tokens are single-use). */
export function refreshSession(): Promise<string | null> {
  if (!refreshing) {
    refreshing = axios
      .post<AuthResponse>(`${api.defaults.baseURL}/api/auth/refresh`, null, { withCredentials: true })
      .then((r) => {
        accessToken = r.data.access_token;
        return accessToken;
      })
      .catch(() => {
        accessToken = null;
        return null;
      })
      .finally(() => {
        refreshing = null;
      });
  }
  return refreshing;
}

api.interceptors.response.use(
  (r) => r,
  async (error: AxiosError) => {
    const original = error.config as (InternalAxiosRequestConfig & { _retried?: boolean }) | undefined;
    const isAuthCall = original?.url?.startsWith("/api/auth/");
    if (error.response?.status === 401 && original && !original._retried && !isAuthCall) {
      original._retried = true;
      const token = await refreshSession();
      if (token) return api(original);
      onSessionExpired?.();
    }
    return Promise.reject(error);
  },
);

/** Human-readable message from any API failure. */
export function errorMessage(err: unknown, fallback = "Something went wrong. Please try again."): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string") return detail;
    if (err.response?.status === 429) return "Too many attempts. Please wait a minute and try again.";
    if (!err.response) return "We couldn't reach the server. Check your connection and try again.";
  }
  return fallback;
}
