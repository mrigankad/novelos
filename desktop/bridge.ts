/**
 * Novel OS desktop bridge: the small API the engine UI uses for things a web
 * page cannot do well (native dialogs, menu events, OS keychain, file launches).
 *
 * Copy or import this from the web app (it is not built by desktop/). It works
 * in two modes:
 *   - inside the desktop app: window.__TAURI__ exists, calls go to the Rust shell;
 *   - in a plain browser: falls back to <input type=file>, downloads, and reports
 *     the desktop-only features as unavailable.
 *
 * Install once at start-up:   installBridge();   then use window.novelos.*
 *
 * Event names (listen via onMenu / onOpenFiles, or tauri.event.listen directly):
 *   novelos:menu          payload: menu id string, e.g. "file.new-book", "view.toggle-sidebar"
 *   novelos:open-files    payload: { paths: string[], urls: string[] }
 *   novelos:engine-status payload: { phase, url, error, lines }
 *
 * Commands (window.__TAURI__.core.invoke): see desktop/README.md for the full table.
 */

export interface FileFilter {
  name: string;
  /** Extensions without the dot, e.g. ["novelos"]. */
  extensions: string[];
}

export interface OpenOptions {
  title?: string;
  filters?: FileFilter[];
  multiple?: boolean;
}

export interface SaveOptions {
  title?: string;
  defaultName?: string;
  filters?: FileFilter[];
}

export interface OpenRequest {
  paths: string[];
  urls: string[];
}

/** A chosen file. `path` is set on desktop (the engine reads it from disk); `file` in the browser. */
export interface PickedFile {
  name: string;
  path?: string;
  file?: File;
}

type Invoke = (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;
type Listen = (event: string, handler: (e: { payload: unknown }) => void) => Promise<() => void>;

interface TauriGlobal {
  core: { invoke: Invoke };
  event: { listen: Listen };
}

declare global {
  interface Window {
    __TAURI__?: TauriGlobal;
    novelos?: NovelOsBridge;
  }
}

export class DesktopOnlyError extends Error {
  constructor(feature: string) {
    super(`${feature} is only available in the Novel OS desktop app`);
    this.name = "DesktopOnlyError";
  }
}

const tauri = (): TauriGlobal | undefined => (typeof window !== "undefined" ? window.__TAURI__ : undefined);

export const isDesktop = (): boolean => tauri() !== undefined;

function invokeDesktop<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  const t = tauri();
  if (!t) return Promise.reject(new DesktopOnlyError(cmd));
  return t.core.invoke(cmd, args) as Promise<T>;
}

/**
 * Open-file dialog. Desktop: native dialog, returns paths. Browser: file input.
 * Resolves to null when the user cancels.
 */
export async function openFile(opts: OpenOptions = {}): Promise<PickedFile[] | null> {
  if (isDesktop()) {
    const paths = await invokeDesktop<string[] | null>("dialog_open_file", { opts });
    return paths ? paths.map((p) => ({ name: basename(p), path: p })) : null;
  }
  return pickInBrowser(opts);
}

/**
 * Save-file dialog. Desktop: returns the chosen path; the caller then asks the
 * engine to write the bytes there. Browser: starts a download and returns null.
 */
export async function saveFile(data: Blob, opts: SaveOptions = {}): Promise<{ path: string } | null> {
  if (isDesktop()) {
    const path = await invokeDesktop<string | null>("dialog_save_file", { opts });
    return path ? { path } : null;
  }
  const url = URL.createObjectURL(data);
  const a = document.createElement("a");
  a.href = url;
  a.download = opts.defaultName ?? "download";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return null;
}

export interface NovelOsBridge {
  isDesktop(): boolean;
  openFile(opts?: OpenOptions): Promise<PickedFile[] | null>;
  saveFile(data: Blob, opts?: SaveOptions): Promise<{ path: string } | null>;
  /** Launches received before the UI listened (files / novelos:// URLs). */
  takePendingOpen(): Promise<OpenRequest>;
  onOpenFiles(handler: (req: OpenRequest) => void): Promise<() => void>;
  onMenu(handler: (id: string) => void): Promise<() => void>;
  secrets: {
    set(key: string, value: string): Promise<void>;
    get(key: string): Promise<string | null>;
    delete(key: string): Promise<boolean>;
  };
  openLogsFolder(): Promise<void>;
}

const secrets = {
  set: (key: string, value: string) => invokeDesktop<void>("secret_set", { key, value }),
  get: (key: string) => invokeDesktop<string | null>("secret_get", { key }),
  delete: (key: string) => invokeDesktop<boolean>("secret_delete", { key }),
};

export const bridge: NovelOsBridge = {
  isDesktop,
  openFile,
  saveFile,
  takePendingOpen: async () => {
    if (!isDesktop()) return { paths: [], urls: [] };
    return invokeDesktop<OpenRequest>("take_pending_open");
  },
  onOpenFiles: async (handler) => {
    const t = tauri();
    if (!t) return () => {};
    return t.event.listen("novelos:open-files", (e) => handler(e.payload as OpenRequest));
  },
  onMenu: async (handler) => {
    const t = tauri();
    if (!t) return () => {};
    return t.event.listen("novelos:menu", (e) => handler(e.payload as string));
  },
  secrets,
  openLogsFolder: () => invokeDesktop<void>("open_logs_folder"),
};

/** Installs window.novelos. Safe to call in any environment. */
export function installBridge(): void {
  if (typeof window !== "undefined") window.novelos = bridge;
}

function basename(path: string): string {
  return path.split(/[\\/]/).pop() ?? path;
}

function pickInBrowser(opts: OpenOptions): Promise<PickedFile[] | null> {
  return new Promise((resolve) => {
    const input = document.createElement("input");
    input.type = "file";
    input.multiple = !!opts.multiple;
    const exts = (opts.filters ?? []).flatMap((f) => f.extensions.map((e) => `.${e}`));
    if (exts.length) input.accept = exts.join(",");
    input.onchange = () => {
      const files = Array.from(input.files ?? []);
      resolve(files.length ? files.map((file) => ({ name: file.name, file })) : null);
    };
    input.oncancel = () => resolve(null);
    input.click();
  });
}
