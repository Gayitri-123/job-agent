// Thin client for the FastAPI backend. All calls go through /api (proxied at runtime by app/api/[...path]/route.ts).
// Session authentication uses an httpOnly cookie set by /api/auth/login (never stored in localStorage).

const TOKEN_KEY = "ukjp_token";

export function getToken(): string | null {
  return null;
}
export function setToken(_t: string | null) {
  try { localStorage.removeItem(TOKEN_KEY); } catch { /* storage blocked */ }
}

export class ApiError extends Error {
  status: number;
  missing?: string[];
  detail?: any;
  constructor(status: number, message: string, missing?: string[], detail?: any) {
    super(message);
    this.status = status;
    this.missing = missing;
    this.detail = detail;
  }
}

function errorMessage(detail: unknown): { msg: string; missing?: string[] } {
  if (!detail) return { msg: "Request failed" };
  if (typeof detail === "string") return { msg: detail };
  if (Array.isArray(detail)) return { msg: detail.map((d: any) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`).join("; ") };
  const d = detail as any;
  if (d.message) return { msg: d.message, missing: d.missing };
  return { msg: JSON.stringify(d) };
}

async function request<T>(method: string, path: string, body?: unknown, raw = false): Promise<T> {
  const headers: Record<string, string> = {};
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const res = await fetch(`/api${path}`, { method, headers, body: payload, credentials: "same-origin" });
  if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/") && !window.location.pathname.startsWith("/login")) {
    setToken(null);
    window.location.href = "/login";
  }
  if (!res.ok) {
    let detail: unknown;
    try { detail = (await res.json()).detail; } catch { detail = res.statusText; }
    const { msg, missing } = errorMessage(detail);
    throw new ApiError(res.status, msg, missing, detail);
  }
  if (raw) return res as unknown as T;
  if (res.status === 204) return undefined as T;
  return res.json();
}

export const api = {
  get: <T = any>(p: string) => request<T>("GET", p),
  post: <T = any>(p: string, b?: unknown) => request<T>("POST", p, b ?? {}),
  patch: <T = any>(p: string, b: unknown) => request<T>("PATCH", p, b),
  put: <T = any>(p: string, b: unknown) => request<T>("PUT", p, b),
  del: <T = any>(p: string) => request<T>("DELETE", p),
  upload: <T = any>(p: string, fd: FormData) => request<T>("POST", p, fd),
};

/** Authenticated file download (PDF/DOCX/CSV). */
export async function download(path: string, fallbackName = "download") {
  const res = await request<Response>("GET", path, undefined, true);
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") || "";
  const name = /filename="?([^"]+)"?/.exec(cd)?.[1] || fallbackName;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** Open an authenticated PDF inline in a new tab. */
export async function openPdf(path: string) {
  const win = window.open("", "_blank");
  const res = await request<Response>("GET", path, undefined, true);
  const url = URL.createObjectURL(await res.blob());
  if (win) win.location.href = url;
  else window.location.href = url;
}
