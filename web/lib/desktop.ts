/**
 * Desktop bridge: the few things a web page cannot do well inside the Novel OS shell (native
 * dialogs, native menu events, the OS keychain, launch files, the engine status).
 *
 * No npm package is needed. The shell sets `withGlobalTauri`, so the Tauri globals exist on the
 * window: `__TAURI_INTERNALS__` (always) and `__TAURI__` (the JS API). Commands and events are
 * named in desktop/README.md. In a plain browser every helper falls back to a web equivalent
 * (file input, download, no-op) or reports the feature as unavailable.
 */

export interface FileFilter {
  name: string;
  /** Extensions without the dot, e.g. ["epub"]. */
  extensions: string[];
}

export type EngineStatus = {
  phase: "starting" | "ready" | "error" | "stopped";
  url: string | null;
  error: string | null;
  lines: string[];
};

export interface OpenRequest {
  paths: string[];
  urls: string[];
}

export type Unlisten = () => void;

type Handler = (payload: unknown) => void;

interface TauriInternals {
  invoke: (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;
  transformCallback: (cb: (event: { payload: unknown }) => void, once?: boolean) => number;
}

interface TauriGlobal {
  core?: { invoke: (cmd: string, args?: Record<string, unknown>) => Promise<unknown> };
  event?: { listen: (event: string, handler: (e: { payload: unknown }) => void) => Promise<Unlisten> };
}

declare global {
  interface Window {
    __TAURI_INTERNALS__?: TauriInternals;
    __TAURI__?: TauriGlobal;
    /** Set by the shell before the page loads: "mica", "sidebar" or "none". */
    __NOVELOS_EFFECT__?: string;
  }
}

export const EVENT_MENU = "novelos:menu";
export const EVENT_OPEN_FILES = "novelos:open-files";
export const EVENT_ENGINE_STATUS = "novelos:engine-status";

export class DesktopOnlyError extends Error {
  constructor(feature: string) {
    super(`${feature} is only available in the Novel OS desktop app`);
    this.name = "DesktopOnlyError";
  }
}

const hasWindow = () => typeof window !== "undefined";

/** True inside the desktop shell. */
export function isDesktop(): boolean {
  if (!hasWindow()) return false;
  return window.__TAURI_INTERNALS__ !== undefined || window.__TAURI__ !== undefined;
}

/** The native window effect the shell applied, or "none" in a browser. */
export function nativeEffect(): "mica" | "sidebar" | "none" {
  if (!hasWindow() || !isDesktop()) return "none";
  const v = window.__NOVELOS_EFFECT__;
  return v === "mica" || v === "sidebar" ? v : "none";
}

/** Call a shell command. Rejects with DesktopOnlyError outside the desktop app. */
export function invoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  if (!hasWindow()) return Promise.reject(new DesktopOnlyError(cmd));
  const internals = window.__TAURI_INTERNALS__;
  if (internals) return internals.invoke(cmd, args) as Promise<T>;
  const core = window.__TAURI__?.core;
  if (core) return core.invoke(cmd, args) as Promise<T>;
  return Promise.reject(new DesktopOnlyError(cmd));
}

/** Subscribe to a shell event. Resolves to an unlisten function (a no-op in a browser). */
export async function listen(event: string, handler: Handler): Promise<Unlisten> {
  if (!hasWindow() || !isDesktop()) return () => {};
  const api = window.__TAURI__?.event;
  if (api) return api.listen(event, (e) => handler(e.payload));
  const internals = window.__TAURI_INTERNALS__;
  if (!internals) return () => {};
  const handlerId = internals.transformCallback((e) => handler(e.payload));
  const eventId = (await internals.invoke("plugin:event|listen", {
    event, target: { kind: "Any" }, handler: handlerId,
  })) as number;
  return () => {
    void internals.invoke("plugin:event|unlisten", { event, eventId });
  };
}

// ---------------------------------------------------------------- base64 helpers

function bytesToBase64(bytes: Uint8Array): string {
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

function base64ToBytes(b64: string): Uint8Array {
  const binary = atob(b64);
  const out = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) out[i] = binary.charCodeAt(i);
  return out;
}

/** Name of the last path segment, for both Windows and POSIX paths. */
export function baseName(path: string): string {
  return path.split(/[\\/]/).pop() ?? path;
}

// ---------------------------------------------------------------- files

/** Read a file the shell granted (a dialog result or a launch argument) into a File. */
export async function readPathAsFile(path: string): Promise<File> {
  const data = await invoke<string>("read_file_base64", { path });
  return new File([base64ToBytes(data) as BlobPart], baseName(path));
}

/**
 * Open-file dialog. Desktop: the native dialog, then the bytes are read through the shell.
 * Browser: a file input. Resolves to null when the user cancels.
 */
export async function openFile(
  filters: FileFilter[] = [], opts: { multiple?: boolean; title?: string } = {},
): Promise<File[] | null> {
  if (isDesktop()) {
    const paths = await invoke<string[] | null>("dialog_open_file", {
      opts: { title: opts.title, filters, multiple: !!opts.multiple },
    });
    if (!paths || paths.length === 0) return null;
    return Promise.all(paths.map(readPathAsFile));
  }
  return pickInBrowser(filters, !!opts.multiple);
}

/**
 * Save dialog, then write the bytes. Desktop: the chosen path is granted by the shell and the
 * bytes are written through it. Browser: a download. Resolves to null when cancelled.
 */
export async function saveFile(
  name: string, filters: FileFilter[], data: Blob,
): Promise<{ path?: string } | null> {
  if (isDesktop()) {
    const path = await invoke<string | null>("dialog_save_file", {
      opts: { title: "Save as", defaultName: name, filters },
    });
    if (!path) return null;
    const bytes = new Uint8Array(await data.arrayBuffer());
    await invoke<void>("save_bytes", { path, dataBase64: bytesToBase64(bytes) });
    return { path };
  }
  const url = URL.createObjectURL(data);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return {};
}

function pickInBrowser(filters: FileFilter[], multiple: boolean): Promise<File[] | null> {
  return new Promise((resolve) => {
    const input = document.createElement("input");
    input.type = "file";
    input.multiple = multiple;
    const exts = filters.flatMap((f) => f.extensions.map((e) => `.${e}`));
    if (exts.length) input.accept = exts.join(",");
    input.onchange = () => {
      const files = Array.from(input.files ?? []);
      resolve(files.length ? files : null);
    };
    input.oncancel = () => resolve(null);
    input.click();
  });
}

// ---------------------------------------------------------------- keychain

/** OS keychain (Windows Credential Manager, macOS Keychain, Secret Service). Desktop only. */
export const secrets = {
  set: (key: string, value: string) => invoke<void>("secret_set", { key, value }),
  get: async (key: string): Promise<string | null> => {
    if (!isDesktop()) return null;
    return invoke<string | null>("secret_get", { key });
  },
  delete: async (key: string): Promise<boolean> => {
    if (!isDesktop()) return false;
    return invoke<boolean>("secret_delete", { key });
  },
};

// ---------------------------------------------------------------- shell state and events

export async function engineStatus(): Promise<EngineStatus | null> {
  if (!isDesktop()) return null;
  return invoke<EngineStatus>("engine_status");
}

export function onEngineStatus(handler: (s: EngineStatus) => void): Promise<Unlisten> {
  return listen(EVENT_ENGINE_STATUS, (p) => handler(p as EngineStatus));
}

/** Menu ids the shell did not handle itself (see desktop/src-tauri/src/menu.rs). */
export function onMenu(handler: (id: string) => void): Promise<Unlisten> {
  return listen(EVENT_MENU, (p) => handler(String(p)));
}

/** `.novelos` files and novelos:// links that arrived while the app is running. */
export function onOpenFiles(handler: (req: OpenRequest) => void): Promise<Unlisten> {
  return listen(EVENT_OPEN_FILES, (p) => handler(p as OpenRequest));
}

/** Launches that happened before the UI was listening. */
export async function takePendingOpen(): Promise<OpenRequest> {
  if (!isDesktop()) return { paths: [], urls: [] };
  return invoke<OpenRequest>("take_pending_open");
}

/** Open the folder that holds engine.log. Desktop only. */
export async function openLogsFolder(): Promise<boolean> {
  if (!isDesktop()) return false;
  await invoke<void>("open_logs_folder");
  return true;
}
