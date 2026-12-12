import { api } from "@/lib/api";

export interface FindOptions {
  query: string;
  replacement: string;
  match_case: boolean;
  whole_word: boolean;
  keep_capitals: boolean;
}

export interface FoundMatch { start: number; before: string; found: string; replacement: string; after: string }
export interface ChapterMatches { id: string; number: number; title: string; digest: string; matches: FoundMatch[] }
export interface FindResult { total: number; truncated: boolean; chapters: ChapterMatches[] }

export interface Pick { id: string; digest: string; starts: number[] }
export interface Change { chapter_id: string; number: number; version_id: string; digest: string }
export interface ReplaceResult { replaced: number; changes: Change[] }

export const findReplaceApi = {
  find: (id: string, o: FindOptions) => api.post<FindResult>(`/projects/${id}/find`, o),
  replace: (id: string, o: FindOptions, chapters: Pick[]) =>
    api.post<ReplaceResult>(`/projects/${id}/replace`, { ...o, chapters }),
  undo: (id: string, changes: Change[]) =>
    api.post<{ chapters: number[] }>(`/projects/${id}/replace/undo`,
      { changes: changes.map((c) => ({ version_id: c.version_id, digest: c.digest })) }),
};

/** Under the chapter domain, so a saved chapter refreshes an open preview. */
export const findKey = (id: string, o: FindOptions) => ["p", id, "chapter", "find", o] as const;

/** Identifies one match. The digest is part of it, so a tick never carries over to changed text. */
export const matchKey = (c: ChapterMatches, m: FoundMatch) => `${c.id}:${c.digest}:${m.start}`;

/** The ticked matches, in the shape the replace endpoint takes. */
export function picksOf(result: FindResult, skipped: ReadonlySet<string>): Pick[] {
  return result.chapters
    .map((c) => ({ id: c.id, digest: c.digest, starts: c.matches.filter((m) => !skipped.has(matchKey(c, m))).map((m) => m.start) }))
    .filter((p) => p.starts.length > 0);
}
