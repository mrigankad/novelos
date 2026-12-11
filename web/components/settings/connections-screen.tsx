"use client";

import { Code2, FolderGit2, Globe2, MoreHorizontal, Sparkles, Star, Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Badge, Page, Skeleton } from "@/components/ui/page";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { useToast } from "@/components/ui/toast";
import { settingsApi, settingsKeys, type Connection, type ProviderInfo } from "@/lib/api/settings";
import { AddConnectionSheet } from "./add-connection-sheet";
import { CopyButton } from "./copy-button";
import { OllamaCard } from "./ollama-card";
import { BrandIcon } from "@/components/brand-icon";

const CLAUDE_CMD = "claude mcp add novel-os -- python -m server.mcp_server";
const HTTP_CMD = "python -m server.mcp_server --http --port 8765";
const HTTP_URL = "http://127.0.0.1:8765/mcp";

export function ConnectionsScreen() {
  const providers = useQuery({ queryKey: settingsKeys.providers, queryFn: settingsApi.providers, staleTime: Infinity });
  const conns = useQuery({ queryKey: settingsKeys.connections, queryFn: settingsApi.connections });
  const [sheet, setSheet] = useState<ProviderInfo | null>(null);

  const list = conns.data?.connections ?? [];
  const byProvider = new Map(list.map((c) => [c.provider, c]));
  const others = (providers.data ?? []).filter((p) => p.id !== "ollama" && p.id !== "ollama_cloud");
  const [query, setQuery] = useState("");
  const groups = useMemo(() => groupProviders(others, query), [others, query]);

  return (
    <Page wide>
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <p className="eyebrow mb-2">Settings</p>
          <h1 className="font-display text-[48px] font-bold leading-[1.02] tracking-[-0.035em] text-ink">Connections</h1>
          <p className="mt-2 max-w-2xl text-[15px] text-body">
            Choose where the words come from and who can reach your story. Keys stay on this machine.
          </p>
        </div>
        <Badge tone={list.length ? "pass" : "neutral"} dot>{list.length} connected</Badge>
      </header>

      <div className="mt-10 grid gap-12 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
        <section>
          <h2 className="label mb-4">Models · where the words come from</h2>
          {conns.isLoading ? <Skeleton className="h-80" /> : <OllamaCard connections={list} />}

          {(conns.data?.detected ?? []).length > 0 && (
            <div className="mt-6 flex flex-col gap-2">
              {conns.data!.detected.map((d) => (
                <div key={d.provider} className="flex items-center justify-between gap-3 rounded-[10px] bg-wash px-4 py-3">
                  <p className="text-[13px] text-ink">
                    <Sparkles size={14} strokeWidth={1.75} className="mr-1.5 inline text-gall" />
                    {d.reason}
                  </p>
                  <Button size="sm" variant="ai"
                    onClick={() => setSheet(providers.data?.find((p) => p.id === d.provider) ?? null)}>
                    Add {d.label}
                  </Button>
                </div>
              ))}
            </div>
          )}

          <div className="mt-6">
            <label className="sr-only" htmlFor="provider-search">Search providers</label>
            <input id="provider-search" type="search" value={query} onChange={(e) => setQuery(e.target.value)}
              placeholder={`Search ${others.length} providers`}
              className="w-full rounded-[10px] border border-rule bg-paper px-4 py-2.5 text-[14px] text-ink placeholder:text-body focus:outline-none focus:ring-2 focus:ring-gall/40" />
          </div>
          {groups.length === 0 && <p className="mt-6 text-[14px] text-body">No provider matches “{query}”.</p>}
          {groups.map(([group, items]) => (
            <section key={group} className="mt-8" aria-label={group}>
              <h3 className="label mb-2">{group} <span className="text-body">· {items.length}</span></h3>
              <ul className="divide-y divide-rule border-y border-rule">
                {items.map((p) => (
                  <ProviderRow key={p.id} provider={p} conn={byProvider.get(p.id)} onAdd={() => setSheet(p)} />
                ))}
              </ul>
            </section>
          ))}
        </section>

        <section>
          <h2 className="label mb-4">Agents · who can reach your story</h2>
          <div className="rounded-[16px] bg-inverse p-6 text-on-inverse">
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-3 font-display text-[24px] font-bold tracking-[-0.02em]">
                <BrandIcon id="claude_code" size="sm" tile className="ring-0" /> Claude Code
              </h3>
              <span className="text-[12px] font-medium text-on-inverse/60">MCP · stdio</span>
            </div>
            <p className="mt-2 text-[14px] leading-relaxed text-on-inverse/75">
              Let Claude Code read your bible, chapters and Codex, write drafts that land in Versions, and run
              continuity, all on this machine.
            </p>
            <div className="mt-5 rounded-[12px] bg-on-inverse/10 px-4 py-3 font-sans text-[14px] leading-relaxed text-on-inverse">
              {CLAUDE_CMD}
            </div>
            <div className="mt-4">
              <CopyButton text={CLAUDE_CMD} label="Copy command" variant="secondary" />
            </div>
          </div>

          <ul className="mt-6 divide-y divide-rule border-y border-rule">
            <AgentRow icon={Globe2} title="Claude Desktop · Cursor · Codex · Copilot"
              brands={["anthropic", "cursor", "codex", "copilot", "windsurf", "cline"]}
              body={`Run “${HTTP_CMD}”, then add the server at ${HTTP_URL} (Streamable HTTP).`}
              action={<CopyButton text={HTTP_URL} label="Copy URL" variant="ghost" />} />
            <AgentRow icon={FolderGit2} title="Inside this repo"
              body="Hosts that read .mcp.json at the repo root pick up novel-os automatically." />
            <AgentRow icon={Code2} title="REST API"
              body="Everything the studio does is a plain HTTP call under /api. See /docs on the API server." />
          </ul>
        </section>
      </div>

      <AddConnectionSheet provider={sheet} existing={sheet ? byProvider.get(sheet.id) : undefined}
        onClose={() => setSheet(null)} />
    </Page>
  );
}

const GROUP_ORDER = ["Model makers", "CLI logins", "Clouds", "Inference hosts", "Gateways", "Enterprise clouds", "Local runtimes", "Image and audio"];

/** Filter providers by a free-text query, then bucket them under their group headers in a fixed order. */
export function groupProviders(list: ProviderInfo[], query: string): [string, ProviderInfo[]][] {
  const q = query.trim().toLowerCase();
  const hit = (p: ProviderInfo) => !q || [p.label, p.id, p.description, p.group ?? ""].some((v) => v.toLowerCase().includes(q));
  const buckets = new Map<string, ProviderInfo[]>();
  for (const p of list.filter(hit)) {
    const key = p.group ?? "Other";
    buckets.set(key, [...(buckets.get(key) ?? []), p]);
  }
  const rank = (g: string) => (GROUP_ORDER.indexOf(g) === -1 ? GROUP_ORDER.length : GROUP_ORDER.indexOf(g));
  return [...buckets.entries()].sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b));
}

function ProviderRow({ provider, conn, onAdd }: { provider: ProviderInfo; conn?: Connection; onAdd: () => void }) {
  const { confirm, dialog } = useConfirm();
  const qc = useQueryClient();
  const toast = useToast();
  const [menu, setMenu] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menuId = `provider-menu-${provider.id}`;
  const close = (refocus = false) => { setMenu(false); if (refocus) trigger.current?.focus(); };

  // Outside click closes the menu. Focus moves to the first item when it opens.
  useEffect(() => {
    if (!menu) return;
    const onDown = (e: PointerEvent) => { if (!wrap.current?.contains(e.target as Node)) setMenu(false); };
    document.addEventListener("pointerdown", onDown);
    wrap.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus();
    return () => document.removeEventListener("pointerdown", onDown);
  }, [menu]);

  const refresh = () => qc.invalidateQueries({ queryKey: ["settings"] });
  const makeDefault = useMutation({ mutationFn: () => settingsApi.setDefault(conn!.id), onSuccess: refresh });
  const remove = useMutation({
    mutationFn: () => settingsApi.remove(conn!.id),
    onSuccess: () => { refresh(); toast(`${provider.label} removed`); },
  });
  const test = useMutation({
    mutationFn: () => settingsApi.test(conn!.id),
    onSuccess: (r) => toast(r.ok ? `${provider.label} answered in ${r.latency_ms} ms` : r.error ?? "Failed",
      r.ok ? "success" : "error"),
  });
  return (
    <li className="flex items-center gap-4 py-3.5">
      <BrandIcon id={provider.id} size="sm" tile />
      <div className="min-w-0 flex-1">
        <p className="text-[14px] font-semibold text-ink">
          {provider.label}
          {conn?.is_default && <span className="ml-2 text-[11px] font-semibold text-gall">Default</span>}
        </p>
        <p className="truncate text-[13px] text-body">
          {conn ? `${conn.default_model || "No default model"}${conn.has_key ? ` · key ends ${conn.key_last4 || "····"}` : ""}` : provider.description}
        </p>
      </div>
      {conn ? (
        <div ref={wrap} className="relative flex items-center gap-1"
          onKeyDown={(e) => {
            if (!menu) return;
            if (e.key === "Escape") { e.preventDefault(); close(true); return; }
            if (e.key === "Tab") { close(); return; }
            if (e.key === "ArrowDown" || e.key === "ArrowUp") {
              e.preventDefault();
              const items = Array.from(wrap.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? []);
              const at = items.indexOf(document.activeElement as HTMLElement);
              const next = e.key === "ArrowDown" ? (at + 1) % items.length : (at - 1 + items.length) % items.length;
              items[next]?.focus();
            }
          }}>
          <Badge tone="pass" dot>Connected</Badge>
          <button ref={trigger} type="button" aria-label={`${provider.label} options`} aria-haspopup="menu"
            aria-expanded={menu} aria-controls={menu ? menuId : undefined} onClick={() => setMenu((m) => !m)}
            className="rounded-[8px] p-1.5 text-body hover:bg-sheet hover:text-ink">
            <MoreHorizontal size={16} strokeWidth={1.75} />
          </button>
          {menu && (
            <div id={menuId} role="menu" aria-label={`${provider.label} actions`}
              className="absolute right-0 top-9 z-10 flex w-44 flex-col rounded-[10px] bg-paper p-1 shadow-[0_4px_12px_rgba(20,19,26,0.12)] ring-1 ring-rule">
              <MenuItem onClick={() => { close(true); test.mutate(); }}>Test</MenuItem>
              <MenuItem onClick={() => { close(); onAdd(); }}>Edit</MenuItem>
              {!conn.is_default && (
                <MenuItem onClick={() => { close(true); makeDefault.mutate(); }}>
                  <Star size={14} strokeWidth={1.75} /> Make default
                </MenuItem>
              )}
              <MenuItem danger onClick={async () => {
                close(true);
                if (await confirm({ title: `Remove ${provider.label}?`, body: "The saved key and settings for this connection are deleted.", confirmLabel: "Remove", danger: true })) remove.mutate();
              }}>
                <Trash2 size={14} strokeWidth={1.75} /> Remove
              </MenuItem>
            </div>
          )}
        </div>
      ) : (
        <Button size="sm" variant="secondary" onClick={onAdd}>Add</Button>
      )}
      {dialog}
    </li>
  );
}

function MenuItem({ children, onClick, danger }: { children: React.ReactNode; onClick: () => void; danger?: boolean }) {
  return (
    <button type="button" role="menuitem" onClick={onClick}
      className={`flex items-center gap-2 rounded-[8px] px-3 py-2 text-left text-[13px] hover:bg-sheet focus-visible:bg-sheet focus-visible:outline-none ${danger ? "text-fail" : "text-ink"}`}>
      {children}
    </button>
  );
}

function AgentRow({ icon: Icon, title, body, action, brands }: {
  icon: typeof Globe2; title: string; body: string; action?: React.ReactNode; brands?: string[];
}) {
  return (
    <li className="flex items-start gap-3 py-4">
      <Icon size={18} strokeWidth={1.75} className="mt-0.5 shrink-0 text-body" />
      <div className="min-w-0 flex-1">
        <p className="text-[14px] font-semibold text-ink">{title}</p>
        <p className="mt-0.5 text-[13px] leading-relaxed text-body">{body}</p>
        {brands && (
          <div className="mt-2.5 flex flex-wrap gap-1.5" aria-label="Works with">
            {brands.map((b) => <BrandIcon key={b} id={b} size="xs" tile />)}
          </div>
        )}
      </div>
      {action}
    </li>
  );
}
