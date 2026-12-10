/**
 * 统一 HTTP 请求封装（M4 移动端与 M5 PC 后台共享）
 * - 本地开发默认走 Vite 代理 `/api` -> `http://127.0.0.1:8000/api`
 * - Capacitor 真机 APK / 公网 Vercel 部署时自动读取 `VITE_API_BASE_URL`
 */

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");
export const USE_MOCK_DATA = import.meta.env.VITE_USE_MOCK === "true";

export function getUploadedFilePreviewUrl(fileId: number, download = false): string {
  const qs = download ? "?download=true" : "";
  return `${API_BASE_URL}/api/v1/files/${fileId}${qs}`;
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const url = `${API_BASE_URL}${path.startsWith("/") ? path : `/${path}`}`;
  const headers = new Headers(options.headers);
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(url, {
    ...options,
    headers,
  });

  if (!response.ok) {
    const errBody = await response.json().catch(() => ({ detail: response.statusText }));
    const msg =
      typeof errBody?.detail === "string"
        ? errBody.detail
        : errBody?.detail?.message || `HTTP ${response.status}`;
    throw new Error(msg);
  }

  return (await response.json()) as T;
}
