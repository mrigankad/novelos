/**
 * Fetch wrapper for the Novel OS API. Same-origin: Next proxies /api to FastAPI.
 *
 * Each feature keeps its types + calls in lib/api/<feature>.ts and its React
 * Query hooks next to the screen that uses them.
 */

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
  /** The server said the thing is missing, not that something broke. */
  get notFound() { return this.status === 404; }
}

type ValidationItem = { loc?: unknown[]; msg?: unknown; type?: unknown };

/**
 * FastAPI `detail` is either a string, a `{ msg }` object, or a list of
 * validation errors `{ loc, msg }`. Turn all of them into one readable sentence.
 */
export function formatDetail(detail: unknown, fallback = ""): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const parts = detail.map((item: unknown) => {
      if (typeof item === "string") return item;
      if (!item || typeof item !== "object") return "";
      const { loc, msg } = item as ValidationItem;
      const msgText = typeof msg === "string" ? msg : "";
      const field = Array.isArray(loc)
        ? loc.filter((p) => p !== "body" && p !== "query" && p !== "path" && typeof p !== "number").map(String).join(" › ")
        : "";
      if (!msgText) return "";
      return field ? `${field}: ${sentence(msgText)}` : sentence(msgText);
    }).filter(Boolean);
    if (parts.length) return parts.join(" ");
  }
  if (detail && typeof detail === "object" && typeof (detail as { msg?: unknown }).msg === "string") {
    return (detail as { msg: string }).msg;
  }
  return fallback;
}

/** Capitalise the first letter and end with a full stop, unless it already ends in punctuation. */
function sentence(s: string): string {
  const t = s.trim();
  if (!t) return t;
  const cap = t[0].toUpperCase() + t.slice(1);
  return /[.!?]$/.test(cap) ? cap : `${cap}.`;
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, headers: {} };
  if (body instanceof FormData) {
    init.body = body;
  } else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }
  const res = await fetch(`/api${path}`, init);
  if (!res.ok) {
    let detail = "";
    try {
      const j = await res.json();
      detail = formatDetail(j?.detail, "");
    } catch { /* not json */ }
    throw new ApiError(res.status, detail || res.statusText || `HTTP ${res.status}`);
  }
  if (res.status === 204) return undefined as T;
  const type = res.headers.get("content-type") ?? "";
  return (type.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

/**
 * Fire-and-forget JSON request that the browser keeps alive past page unload
 * (fetch keepalive). For saves on pagehide; the response is ignored.
 */
export function sendKeepalive(method: "PATCH" | "PUT" | "POST", path: string, body: unknown): void {
  void fetch(`/api${path}`, {
    method,
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json" },
    keepalive: true,
  }).catch(() => { /* the page is going away; nothing to show */ });
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body),
  del: <T = void>(path: string) => request<T>("DELETE", path),
};

// ---- Projects (shared by every feature) -----------------------------------

export interface Project {
  id: string;
  title: string;
  author: string;
  genre: string;
  premise: string;
  bible: Record<string, unknown>;
  status: string;
  target_words: number;
  /** Quiet mode: inline Editor suggestions wait for an idle pause or a request. */
  quiet_mode: boolean;
  word_count: number;
  chapter_count: number;
  cover: { media_id: string | null; background: string; text: string } | null;
  updated_at: string;
}

export const projectsApi = {
  list: () => api.get<Project[]>("/projects"),
  get: (id: string) => api.get<Project>(`/projects/${id}`),
  create: (body: Pick<Project, "title"> & Partial<Project>) => api.post<Project>("/projects", body),
  update: (id: string, body: Partial<Project>) => api.patch<Project>(`/projects/${id}`, body),
  remove: (id: string) => api.del(`/projects/${id}`),
  /** Best-of-N drafting: candidates per beat, 1 (no rerank) to 4. */
  setDraftCandidates: (id: string, n: number) => api.put<Project>(`/projects/${id}/draft-candidates`, { n }),
};

/** Query keys. Feature modules add their own under ["p", id, ...]. */
export const qk = {
  projects: ["projects"] as const,
  project: (id: string) => ["p", id] as const,
};
