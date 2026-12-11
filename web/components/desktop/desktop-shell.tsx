"use client";

import { useQueryClient } from "@tanstack/react-query";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useToast } from "@/components/ui/toast";
import { toggleRail } from "@/components/sidebar";
import { friendlyError } from "@/lib/errors";
import { projectsApi, qk } from "@/lib/api";
import { transferApi } from "@/lib/api/transfer";
import {
  engineStatus, isDesktop, nativeEffect, onEngineStatus, onMenu, onOpenFiles, openFile,
  readPathAsFile, takePendingOpen, type OpenRequest, type Unlisten,
} from "@/lib/desktop";
import { pushSessionKeys } from "@/lib/desktop-keys";
import { exportBook } from "@/lib/desktop-export";
import { menuAction, type MenuAction } from "@/lib/desktop-menu";
import { BACKUP_FILTERS, isBackupName } from "@/lib/desktop-restore";
import { EngineNotice, OfflineBanner, type EngineNoticeState } from "./status-notices";

interface Env {
  router: ReturnType<typeof useRouter>;
  pathname: string;
  qc: ReturnType<typeof useQueryClient>;
  toast: ReturnType<typeof useToast>;
}

/**
 * A restart makes the shell point the window at the new engine, which reloads the page. The
 * notice is kept in sessionStorage so the reloaded page still shows it until it is dismissed.
 */
const RESTART_FLAG = "novelos.engineRestarted";

function readRestartNotice(): EngineNoticeState | null {
  try {
    if (typeof window === "undefined" || !isDesktop()) return null;
    return window.sessionStorage.getItem(RESTART_FLAG) === "1" ? { kind: "restarted" } : null;
  } catch {
    return null;
  }
}

function setRestartFlag(on: boolean) {
  try {
    if (on) window.sessionStorage.setItem(RESTART_FLAG, "1");
    else window.sessionStorage.removeItem(RESTART_FLAG);
  } catch { /* storage blocked: the notice is for this page only */ }
}

/** Restore a .novelos backup as a new book, then open it. */
async function restoreBackup(file: File, env: Env) {
  env.toast(`Restoring ${file.name}…`, "info");
  const project = await transferApi.restore(file);
  await env.qc.invalidateQueries({ queryKey: qk.projects });
  env.toast("Backup restored as a new book", "success");
  env.router.push(`/p/${project.id}`);
}

/** What each native menu item does in the UI. */
async function runMenuAction(action: MenuAction, env: Env) {
  switch (action.kind) {
    case "new-book":
      env.router.push("/?new=1");
      return;
    case "import-manuscript":
      env.router.push("/?import=1");
      return;
    case "settings":
      env.router.push("/settings");
      return;
    case "toggle-sidebar":
      toggleRail();
      return;
    case "open-backup": {
      const files = await openFile(BACKUP_FILTERS, { title: "Open backup" });
      if (files?.[0]) await restoreBackup(files[0], env);
      return;
    }
    case "export": {
      const id = env.pathname.match(/^\/p\/([^/]+)/)?.[1];
      if (!id) {
        env.toast("Open a book first, then export it.", "info");
        return;
      }
      const project = await projectsApi.get(id);
      const saved = await exportBook(id, project.title, action.format);
      if (saved) env.toast(`Exported ${project.title} as ${action.format.toUpperCase()}`, "success");
      return;
    }
  }
}

/**
 * Desktop glue, mounted once in the app shell. It renders nothing in a browser. In the desktop
 * app it wires the native menu, launch files, the keychain keys, the window look, the engine
 * status and the offline notice.
 */
export function DesktopShell() {
  const router = useRouter();
  const pathname = usePathname() ?? "/";
  const qc = useQueryClient();
  const toast = useToast();
  const [notice, setNotice] = useState<EngineNoticeState | null>(readRestartNotice);

  // Latest values for listeners that are registered once.
  const env = useRef<Env>({ router, pathname, qc, toast });
  useEffect(() => {
    env.current = { router, pathname, qc, toast };
  });

  useEffect(() => {
    if (!isDesktop()) return;
    let cancelled = false;
    const unlisten: Unlisten[] = [];
    const keep = (u: Unlisten) => {
      if (cancelled) u();
      else unlisten.push(u);
    };
    const fail = (e: unknown) => env.current.toast(friendlyError(e), "error");

    const handleOpenRequest = async (req: OpenRequest) => {
      if (req.urls.length) env.current.toast("Novel OS does not open links yet.", "info");
      for (const path of req.paths.filter(isBackupName)) {
        try {
          await restoreBackup(await readPathAsFile(path), env.current);
        } catch (e) {
          fail(e);
        }
      }
    };

    document.documentElement.dataset.native = nativeEffect();
    void pushSessionKeys().catch(() => {
      env.current.toast("Saved keys could not be read from the keychain. Add the key again in Connections.", "error");
    });

    void onMenu((id) => {
      const action = menuAction(id);
      if (action) runMenuAction(action, env.current).catch(fail);
    }).then(keep);

    // The shell both queues a launch and emits the event for it. Draining the queue here, rather
    // than using the payload, keeps a launch from being restored twice (and again after a reload).
    void onOpenFiles(() => {
      void takePendingOpen().then(handleOpenRequest).catch(() => {});
    }).then(keep);

    void takePendingOpen().then((req) => void handleOpenRequest(req)).catch(() => {});

    let everReady = false;
    let restarting = false;
    const applyStatus = (phase: string, error: string | null) => {
      if (phase === "ready") {
        if (restarting) {
          restarting = false;
          setRestartFlag(true);
          setNotice({ kind: "restarted" });
          void pushSessionKeys().catch(() => {});
          void env.current.qc.invalidateQueries();
        }
        everReady = true;
      } else if (phase === "starting" && everReady) {
        restarting = true;
      } else if (phase === "error") {
        setNotice({ kind: "error", message: error ?? "Check the logs for the reason." });
      }
    };
    void engineStatus().then((s) => {
      if (!cancelled && s) {
        everReady = s.phase === "ready";
        if (s.phase === "error") applyStatus(s.phase, s.error);
      }
    }).catch(() => {});
    void onEngineStatus((s) => applyStatus(s.phase, s.error)).then(keep);

    return () => {
      cancelled = true;
      unlisten.forEach((u) => u());
    };
  }, []);

  return (
    <>
      {notice && <EngineNotice notice={notice} onDismiss={() => { setRestartFlag(false); setNotice(null); }} />}
      <OfflineBanner />
    </>
  );
}
