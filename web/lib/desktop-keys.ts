/**
 * Provider keys in desktop mode. The key is saved in the OS keychain under
 * `novelos.connection.<provider>`, and the engine receives it only into memory (PUT
 * /api/settings/desktop/session-keys). The engine never writes it to its database. The UI sends
 * the whole set again at start-up and after an engine restart, because memory does not survive
 * a restart.
 */
import { api } from "@/lib/api";
import { isDesktop, secrets } from "@/lib/desktop";

export const keychainName = (provider: string) => `novelos.connection.${provider}`;

interface ConnectionRows {
  connections: { provider: string }[];
}

/**
 * Send every connection's key to the engine's memory. `extra` adds or replaces one provider
 * before its connection row exists. Resolves to the number of keys sent.
 */
export async function pushSessionKeys(extra?: Record<string, string>): Promise<number> {
  if (!isDesktop()) return 0;
  const list = await api.get<ConnectionRows>("/settings/connections");
  const keys: Record<string, string> = {};
  for (const c of list.connections) {
    const value = await secrets.get(keychainName(c.provider));
    if (value) keys[c.provider] = value;
  }
  Object.assign(keys, extra ?? {});
  await api.put("/settings/desktop/session-keys", { keys });
  return Object.keys(keys).length;
}

/** Store a key in the keychain and in engine memory. */
export async function stageConnectionKey(provider: string, key: string): Promise<void> {
  await secrets.set(keychainName(provider), key);
  await pushSessionKeys({ [provider]: key });
}

/** Remove a provider's key from the keychain (the engine drops its memory copy with the connection). */
export async function forgetConnectionKey(provider: string): Promise<void> {
  await secrets.delete(keychainName(provider));
}
