/**
 * Native menu ids (desktop/src-tauri/src/menu.rs) and what the UI does for each. Ids the shell
 * handles itself never reach the page; they are listed in SHELL_MENU_IDS so a test can check that
 * every id in menu.rs is accounted for.
 */

export type MenuAction =
  | { kind: "new-book" }
  | { kind: "import-manuscript" }
  | { kind: "open-backup" }
  | { kind: "export"; format: "epub" | "docx" | "pdf" }
  | { kind: "settings" }
  | { kind: "toggle-sidebar" };

export const MENU_ACTIONS: Record<string, MenuAction> = {
  "file.new-book": { kind: "new-book" },
  "file.open-backup": { kind: "open-backup" },
  "file.import-manuscript": { kind: "import-manuscript" },
  "file.export-epub": { kind: "export", format: "epub" },
  "file.export-docx": { kind: "export", format: "docx" },
  "file.export-pdf": { kind: "export", format: "pdf" },
  "file.settings": { kind: "settings" },
  "view.toggle-sidebar": { kind: "toggle-sidebar" },
};

/** Handled by the shell in Rust: quit, zoom, full screen, docs, logs folder and the about dialog. */
export const SHELL_MENU_IDS = [
  "file.quit",
  "view.zoom-in",
  "view.zoom-out",
  "view.zoom-reset",
  "view.fullscreen",
  "help.docs",
  "help.logs",
  "help.about",
] as const;

export function menuAction(id: string): MenuAction | null {
  return MENU_ACTIONS[id] ?? null;
}
