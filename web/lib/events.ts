"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { streaming } from "./streaming";

export type ServerEvent = { type: string; data: Record<string, unknown> };

/** Every event name the server publishes (server/events.py callers). */
const EVENT_TYPES = [
  "run.updated", "run.progress", "agent.updated",
  "chapter.updated", "message.created", "message.delta", "message.updated",
  "memory.created", "memory.updated",
  "codex.updated", "research.updated", "voice.updated", "publish.updated",
  "audio.updated", "beta.updated", "project.updated",
] as const;

const MAX_BACKOFF_MS = 30_000;

/**
 * Subscribe to the project's live event stream (agents finishing runs, new
 * messages, chapter saves...). Every event invalidates the project's queries so
 * screens refresh without polling; pass onEvent for finer-grained handling.
 *
 * The connection survives re-renders: onEvent is read through a ref, so a new
 * inline callback does not reopen the EventSource. A dropped stream reconnects
 * with exponential backoff, and the project is refetched once it is back, since
 * events may have been missed while it was down.
 */
export function useProjectEvents(projectId: string | undefined, onEvent?: (e: ServerEvent) => void) {
  const qc = useQueryClient();
  const onEventRef = useRef(onEvent);
  useEffect(() => { onEventRef.current = onEvent; });

  useEffect(() => {
    if (!projectId || typeof EventSource === "undefined") return;

    const handle = (type: string) => (msg: MessageEvent) => {
      let data: Record<string, unknown> = {};
      try { data = JSON.parse(msg.data); } catch { /* keep-alive */ }
      onEventRef.current?.({ type, data });
      // Streaming text: patch the cached message in place; refetching per chunk would be wasteful.
      if (type === "message.delta") {
        const { id, thread_id, body } = data as { id: string; thread_id: string; body: string };
        streaming.start(id);
        qc.setQueryData<{ id: string; body: string }[]>(["p", projectId, "message", thread_id],
          (msgs) => msgs?.map((m) => (m.id === id ? { ...m, body } : m)));
        return;
      }
      if (type === "message.updated") streaming.end(String(data.id));
      const domain = type.split(".")[0];
      void qc.invalidateQueries({ queryKey: ["p", projectId, domain] });
      // Agent cards show live status (writing/idle) derived from runs.
      if (domain === "run") void qc.invalidateQueries({ queryKey: ["p", projectId, "agent"] });
      if (domain === "project" || domain === "chapter") {
        void qc.invalidateQueries({ queryKey: ["p", projectId], exact: true });
      }
    };
    const listeners = EVENT_TYPES.map((t) => [t, handle(t)] as const);

    let es: EventSource | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let attempt = 0;
    let interrupted = false;
    let stopped = false;

    const connect = () => {
      es = new EventSource(`/api/projects/${projectId}/events`);
      es.onopen = () => {
        attempt = 0;
        if (interrupted) {
          interrupted = false;
          void qc.invalidateQueries({ queryKey: ["p", projectId] });
        }
      };
      for (const [t, fn] of listeners) es.addEventListener(t, fn);
      es.onerror = () => {
        if (stopped) return;
        interrupted = true;
        // Take over from the browser's fixed-interval retry so the delay can grow.
        es?.close();
        es = null;
        const delay = Math.min(MAX_BACKOFF_MS, 1000 * 2 ** attempt) + Math.random() * 250;
        attempt += 1;
        timer = setTimeout(connect, delay);
      };
    };
    connect();

    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
      es?.close();
      es = null;
    };
  }, [projectId, qc]);
}
