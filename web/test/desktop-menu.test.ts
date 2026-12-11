import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "vitest";
import { MENU_ACTIONS, SHELL_MENU_IDS, menuAction } from "@/lib/desktop-menu";

// The ids come straight from the Rust menu, so a renamed or new item fails this test.
// vitest runs from web/, so the desktop shell sits one level up.
const MENU_RS = readFileSync(join(process.cwd(), "..", "desktop", "src-tauri", "src", "menu.rs"), "utf8");
const rustIds = [...MENU_RS.matchAll(/MenuItem::with_id\(app,\s*"([a-z.-]+)"/g)].map((m) => m[1]);

test("the Rust menu defines ids the test can see", () => {
  expect(rustIds.length).toBeGreaterThan(15);
  expect(rustIds).toContain("file.new-book");
  expect(rustIds).toContain("view.toggle-sidebar");
});

test("every menu id is either wired to a UI action or handled by the shell", () => {
  const shell = new Set<string>(SHELL_MENU_IDS);
  for (const id of rustIds) {
    expect(id in MENU_ACTIONS || shell.has(id), `unwired menu id: ${id}`).toBe(true);
  }
});

test("every wired id exists in the Rust menu, so nothing points at a dead id", () => {
  for (const id of Object.keys(MENU_ACTIONS)) expect(rustIds).toContain(id);
  for (const id of SHELL_MENU_IDS) expect(rustIds).toContain(id);
});

test("file menu items map to the intended actions", () => {
  expect(menuAction("file.new-book")).toEqual({ kind: "new-book" });
  expect(menuAction("file.import-manuscript")).toEqual({ kind: "import-manuscript" });
  expect(menuAction("file.open-backup")).toEqual({ kind: "open-backup" });
  expect(menuAction("file.settings")).toEqual({ kind: "settings" });
  expect(menuAction("file.export-epub")).toEqual({ kind: "export", format: "epub" });
  expect(menuAction("file.export-docx")).toEqual({ kind: "export", format: "docx" });
  expect(menuAction("file.export-pdf")).toEqual({ kind: "export", format: "pdf" });
  expect(menuAction("view.toggle-sidebar")).toEqual({ kind: "toggle-sidebar" });
});

test("unknown ids do nothing", () => {
  expect(menuAction("edit.undo")).toBeNull();
  expect(menuAction("nope")).toBeNull();
});
