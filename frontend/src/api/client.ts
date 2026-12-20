// Access token xotirada; refresh token sessionStorage'da (productionda httpOnly cookie ga o'tkaziladi, PHASE 13).
const RT_KEY = "navoi_rt";
let accessToken: string | null = null;
let refreshing: Promise<boolean> | null = null;

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export const tokens = {
  set(access: string, refresh: string) { accessToken = access; sessionStorage.setItem(RT_KEY, refresh); },
  clear() { accessToken = null; sessionStorage.removeItem(RT_KEY); },
  hasRefresh: () => !!sessionStorage.getItem(RT_KEY),
  access: () => accessToken,
};

async function doRefresh(): Promise<boolean> {
  const rt = sessionStorage.getItem(RT_KEY);
  if (!rt) return false;
  const r = await fetch("/api/v1/auth/refresh", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh_token: rt }),
  });
  if (!r.ok) { tokens.clear(); return false; }
  const d = await r.json();
  tokens.set(d.access_token, d.refresh_token);
  return true;
}

/** Parallel so'rovlar bitta refresh'ni kutadi (rotation tufayli ikki marta chaqirib bo'lmaydi). */
export function refreshOnce(): Promise<boolean> {
  refreshing ??= doRefresh().finally(() => { refreshing = null; });
  return refreshing;
}

export async function api<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body) headers.set("Content-Type", "application/json");
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  const r = await fetch(`/api/v1${path}`, { ...init, headers });
  if (r.status === 401 && retry && path !== "/auth/login" && (await refreshOnce())) return api<T>(path, init, false);
  if (!r.ok) {
    let msg = r.statusText;
    try { const b = await r.json(); msg = typeof b.detail === "string" ? b.detail : msg; } catch { /* bo'sh */ }
    throw new ApiError(r.status, msg);
  }
  return r.status === 204 ? (undefined as T) : r.json();
}

/** Fayl yuklab olish (Authorization sarlavhasi bilan; token URL'ga qo'yilmaydi). */
export async function downloadFile(path: string, fallbackName: string): Promise<void> {
  const go = () => fetch(`/api/v1${path}`, { headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {} });
  let r = await go();
  if (r.status === 401 && (await refreshOnce())) r = await go();
  if (!r.ok) throw new ApiError(r.status, r.statusText);
  const cd = r.headers.get("Content-Disposition") ?? "";
  const name = /filename="([^"]+)"/.exec(cd)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
