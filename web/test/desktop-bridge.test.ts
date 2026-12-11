import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  DesktopOnlyError, baseName, engineStatus, invoke, isDesktop, nativeEffect, onMenu, openFile, saveFile, secrets,
} from "@/lib/desktop";
import { exportFileName } from "@/lib/desktop-export";

type Call = [string, Record<string, unknown> | undefined];

/** A fake Tauri global: records every invoke and answers from `answers`. */
function fakeShell(answers: Record<string, unknown> = {}) {
  const calls: Call[] = [];
  const invokeFn = vi.fn(async (cmd: string, args?: Record<string, unknown>) => {
    calls.push([cmd, args]);
    if (cmd in answers) return answers[cmd];
    return null;
  });
  window.__TAURI_INTERNALS__ = {
    invoke: invokeFn,
    transformCallback: vi.fn(() => 1),
  };
  return { calls, invokeFn };
}

beforeEach(() => {
  delete window.__TAURI_INTERNALS__;
  delete window.__TAURI__;
  delete window.__NOVELOS_EFFECT__;
});

afterEach(() => {
  vi.restoreAllMocks();
});

test("outside the desktop app every shell call is unavailable and secrets read as empty", async () => {
  expect(isDesktop()).toBe(false);
  expect(nativeEffect()).toBe("none");
  await expect(invoke("engine_status")).rejects.toBeInstanceOf(DesktopOnlyError);
  expect(await secrets.get("novelos.connection.openai")).toBeNull();
  expect(await secrets.delete("novelos.connection.openai")).toBe(false);
  expect(await engineStatus()).toBeNull();
  await expect(secrets.set("novelos.connection.openai", "sk")).rejects.toBeInstanceOf(DesktopOnlyError);
});

test("detects the shell through __TAURI_INTERNALS__ and calls the keychain commands with the expected names", async () => {
  const { calls } = fakeShell({ secret_get: "sk-live-123", secret_delete: true });
  expect(isDesktop()).toBe(true);
  await secrets.set("novelos.connection.openai", "sk-live-123");
  expect(await secrets.get("novelos.connection.openai")).toBe("sk-live-123");
  expect(await secrets.delete("novelos.connection.openai")).toBe(true);
  expect(calls).toEqual([
    ["secret_set", { key: "novelos.connection.openai", value: "sk-live-123" }],
    ["secret_get", { key: "novelos.connection.openai" }],
    ["secret_delete", { key: "novelos.connection.openai" }],
  ]);
});

test("falls back to the global __TAURI__ core API when internals are absent", async () => {
  const invokeGlobal = vi.fn(async () => "ready");
  window.__TAURI__ = { core: { invoke: invokeGlobal } };
  expect(await engineStatus()).toBe("ready");
  expect(invokeGlobal).toHaveBeenCalledWith("engine_status", undefined);
});

test("nativeEffect reports the effect the shell applied", () => {
  fakeShell();
  window.__NOVELOS_EFFECT__ = "mica";
  expect(nativeEffect()).toBe("mica");
  window.__NOVELOS_EFFECT__ = "bogus";
  expect(nativeEffect()).toBe("none");
});

test("openFile asks the native dialog with the filters, then reads each granted path into a File", async () => {
  const { calls } = fakeShell({
    dialog_open_file: ["C:\\Books\\orchard.novelos"],
    read_file_base64: btoa("PK-backup-bytes"),
  });
  const files = await openFile([{ name: "Novel OS backup", extensions: ["novelos", "zip"] }], { title: "Open backup" });
  expect(files).not.toBeNull();
  expect(files![0].name).toBe("orchard.novelos");
  expect(await files![0].text()).toBe("PK-backup-bytes");
  expect(calls[0]).toEqual(["dialog_open_file", {
    opts: { title: "Open backup", filters: [{ name: "Novel OS backup", extensions: ["novelos", "zip"] }], multiple: false },
  }]);
  expect(calls[1]).toEqual(["read_file_base64", { path: "C:\\Books\\orchard.novelos" }]);
});

test("openFile resolves to null when the dialog is cancelled", async () => {
  const { calls } = fakeShell({ dialog_open_file: null });
  expect(await openFile([{ name: "EPUB", extensions: ["epub"] }])).toBeNull();
  expect(calls.map(([c]) => c)).toEqual(["dialog_open_file"]);
});

test("saveFile takes the path from the dialog and writes the bytes through save_bytes as base64", async () => {
  const { calls } = fakeShell({ dialog_save_file: "C:\\Out\\orchard.epub" });
  const saved = await saveFile("orchard.epub", [{ name: "EPUB", extensions: ["epub"] }], new Blob(["epub-bytes"]));
  expect(saved).toEqual({ path: "C:\\Out\\orchard.epub" });
  expect(calls[0][0]).toBe("dialog_save_file");
  expect(calls[0][1]).toEqual({ opts: { title: "Save as", defaultName: "orchard.epub", filters: [{ name: "EPUB", extensions: ["epub"] }] } });
  expect(calls[1]).toEqual(["save_bytes", { path: "C:\\Out\\orchard.epub", dataBase64: btoa("epub-bytes") }]);
});

test("saveFile does not write when the save dialog is cancelled", async () => {
  const { calls } = fakeShell({ dialog_save_file: null });
  expect(await saveFile("x.pdf", [{ name: "PDF", extensions: ["pdf"] }], new Blob(["%PDF"]))).toBeNull();
  expect(calls.map(([c]) => c)).toEqual(["dialog_save_file"]);
});

test("onMenu receives the menu id from the novelos:menu event through the global event API", async () => {
  const unlisten = vi.fn();
  let handler: ((e: { payload: unknown }) => void) | undefined;
  window.__TAURI__ = {
    event: {
      listen: vi.fn(async (name: string, h: (e: { payload: unknown }) => void) => {
        expect(name).toBe("novelos:menu");
        handler = h;
        return unlisten;
      }),
    },
  };
  // isDesktop() needs one of the globals; __TAURI__ alone is enough.
  const received: string[] = [];
  const stop = await onMenu((id) => received.push(id));
  handler?.({ payload: "view.toggle-sidebar" });
  expect(received).toEqual(["view.toggle-sidebar"]);
  stop();
  expect(unlisten).toHaveBeenCalled();
});

test("onMenu is a no-op in a browser", async () => {
  const stop = await onMenu(() => {});
  expect(typeof stop).toBe("function");
  stop();
});

test("baseName handles Windows and POSIX separators", () => {
  expect(baseName("C:\\Users\\me\\Books\\a.novelos")).toBe("a.novelos");
  expect(baseName("/home/me/a.zip")).toBe("a.zip");
});

test("exportFileName prefers the engine's Content-Disposition, else a safe title", () => {
  expect(exportFileName('attachment; filename="The Glass Orchard.epub"', "x", "epub")).toBe("The Glass Orchard.epub");
  expect(exportFileName("attachment; filename*=UTF-8''Caf%C3%A9.docx", "x", "docx")).toBe("Café.docx");
  expect(exportFileName(null, 'A/B: "C"?', "pdf")).toBe("A B C.pdf");
  expect(exportFileName(null, "   ", "epub")).toBe("Novel OS book.epub");
});
