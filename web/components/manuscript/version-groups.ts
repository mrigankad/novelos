import type { Version } from "@/lib/api/book";

export interface VersionGroup {
  version: Version;
  /** Best-of-N alternates that lost to this draft, newest first. */
  alternates: Version[];
}

const isAlternateOf = (v: Version, drafts: Set<string>) =>
  v.kind === "candidate" && !!v.draft_id && drafts.has(v.draft_id);

/**
 * Group candidate versions under the draft they lost to. Alternates whose draft is not in the
 * list stay top level, so nothing disappears from the history. Input order (newest first) is kept.
 */
export function groupVersions(versions: Version[]): VersionGroup[] {
  const ids = new Set(versions.map((v) => v.id));
  const byDraft = new Map<string, Version[]>();
  for (const v of versions) {
    if (isAlternateOf(v, ids)) byDraft.set(v.draft_id!, [...(byDraft.get(v.draft_id!) ?? []), v]);
  }
  return versions
    .filter((v) => !isAlternateOf(v, ids))
    .map((version) => ({ version, alternates: byDraft.get(version.id) ?? [] }));
}

/** A readable label: "Beat 2, alternate 1" for candidates, otherwise the note or the kind. */
export function versionLabel(v: Version): string {
  if (v.kind === "candidate") {
    const m = /beat (\d+) alternate (\d+)/.exec(v.note);
    if (m) return `Beat ${m[1]}, alternate ${m[2]}`;
    return "Alternate";
  }
  return v.note || v.kind;
}

export const alternatesLabel = (n: number) => `${n} alternate${n === 1 ? "" : "s"}`;
