import { api, ApiError } from "@/lib/api";
import { isDesktop } from "@/lib/desktop";
import { forgetConnectionKey, stageConnectionKey } from "@/lib/desktop-keys";

export interface ProviderInfo {
  id: string;
  label: string;
  description: string;
  fields: ("base_url" | "api_key" | "default_model")[];
  needs_key: boolean;
  default_base_url: string;
  default_model: string;
  help_url: string;
  /** Per-provider field names, e.g. Azure "Endpoint", Bedrock "AWS region". */
  labels?: Partial<Record<"base_url" | "api_key" | "default_model", string>>;
  /** Group header in the Connections list, e.g. "Gateways". */
  group?: string;
}

export interface Connection {
  id: string;
  provider: string;
  label: string;
  base_url: string;
  default_model: string;
  is_default: boolean;
  has_key: boolean;
  key_last4: string;
  created_at: string | null;
}

export interface DetectedOffer {
  provider: string;
  label: string;
  base_url: string;
  reason: string;
}

export interface ConnectionList {
  connections: Connection[];
  detected: DetectedOffer[];
  /** The environment already names a writing model, so first run needs no picker. */
  env_model?: boolean;
}

export interface ConnectionInput {
  provider: string;
  label?: string;
  base_url?: string;
  api_key?: string;
  default_model?: string;
}

export interface TestResult {
  ok: boolean;
  latency_ms: number;
  model: string;
  sample?: string;
  tokens_per_s?: number;
  error: string | null;
}

export interface ModelList {
  ok: boolean;
  provider: string;
  endpoint: string;
  models: { id: string; parameters?: string | null }[];
  error: string | null;
  default_model: string;
}

export interface RoleDefault {
  role: string;
  provider: string;
  model: string;
  temperature: number;
}

export interface PlaygroundInput {
  role?: string;
  provider?: string;
  connection_id?: string;
  model?: string;
  prompt?: string;
}

export type PlaygroundEvent =
  | { text: string }
  | { error: string }
  | { done: true; provider: string; model: string; latency_ms: number; tokens_per_s: number };

export const settingsKeys = {
  providers: ["settings", "providers"] as const,
  connections: ["settings", "connections"] as const,
  models: (id: string) => ["settings", "models", id] as const,
  roles: ["settings", "roles"] as const,
};

/** Which provider a connection row belongs to (desktop keychain entries are named by provider). */
async function providerOf(id: string): Promise<string | undefined> {
  const list = await api.get<ConnectionList>("/settings/connections");
  return list.connections.find((c) => c.id === id)?.provider;
}

export interface Reachability {
  state: "ok" | "unreachable" | "failing" | "unknown";
  failing: string[];
}

export const settingsApi = {
  providers: () => api.get<ProviderInfo[]>("/settings/providers"),
  connections: () => api.get<ConnectionList>("/settings/connections"),
  /** In desktop mode the key goes to the OS keychain and engine memory; the engine body carries no key. */
  create: async (body: ConnectionInput) => {
    if (!isDesktop() || !body.api_key) return api.post<Connection>("/settings/connections", body);
    await stageConnectionKey(body.provider, body.api_key);
    return api.post<Connection>("/settings/connections", { ...body, api_key: "" });
  },
  update: async (id: string, body: Partial<ConnectionInput>) => {
    if (isDesktop() && body.api_key) {
      const provider = await providerOf(id);
      if (provider) await stageConnectionKey(provider, body.api_key);
      return api.patch<Connection>(`/settings/connections/${id}`, { ...body, api_key: "" });
    }
    return api.patch<Connection>(`/settings/connections/${id}`, body);
  },
  remove: async (id: string) => {
    const provider = isDesktop() ? await providerOf(id) : undefined;
    await api.del(`/settings/connections/${id}`);
    if (provider) await forgetConnectionKey(provider);
  },
  reachability: () => api.get<Reachability>("/settings/reachability"),
  setDefault: (id: string) => api.post<Connection>(`/settings/connections/${id}/default`),
  test: (id: string) => api.post<TestResult>(`/settings/connections/${id}/test`),
  models: (id: string) => api.get<ModelList>(`/settings/connections/${id}/models`),
  roles: () => api.get<RoleDefault[]>("/settings/roles"),
  saveRoles: (rows: RoleDefault[]) => api.put<RoleDefault[]>("/settings/roles", rows),
};

/** Stream the playground's SSE response, calling onEvent for each event. */
export async function streamPlayground(
  body: PlaygroundInput, onEvent: (e: PlaygroundEvent) => void, signal?: AbortSignal,
): Promise<void> {
  const res = await fetch("/api/settings/playground", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok || !res.body) throw new ApiError(res.status, res.statusText || "Playground failed");
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const chunk = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      for (const line of chunk.split("\n")) {
        if (line.startsWith("data: ")) onEvent(JSON.parse(line.slice(6)) as PlaygroundEvent);
      }
    }
  }
}
