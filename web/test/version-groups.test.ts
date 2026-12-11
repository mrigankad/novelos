import { alternatesLabel, groupVersions, versionLabel } from "@/components/manuscript/version-groups";
import type { Version } from "@/lib/api/book";

const v = (id: string, over: Partial<Version> = {}): Version => ({
  id, chapter_id: "c1", kind: "draft", text: "", word_count: 0, produced_by: "agent:a", model: "", note: "",
  created_at: "2026-12-11T10:00:00", draft_id: null, ...over,
});

test("alternates sit under the draft they lost to, and the draft stays top level", () => {
  const rows = [
    v("alt2", { kind: "candidate", draft_id: "d1", note: "beat 1 alternate 2 of draft d1" }),
    v("alt1", { kind: "candidate", draft_id: "d1", note: "beat 1 alternate 1 of draft d1" }),
    v("d1", { kind: "draft" }),
    v("snap", { kind: "snapshot", note: "Manual snapshot" }),
  ];
  const groups = groupVersions(rows);
  expect(groups.map((g) => g.version.id)).toEqual(["d1", "snap"]);
  expect(groups[0].alternates.map((a) => a.id)).toEqual(["alt2", "alt1"]);
  expect(groups[1].alternates).toEqual([]);
});

test("an alternate whose draft is missing is shown on its own", () => {
  const groups = groupVersions([v("alt", { kind: "candidate", draft_id: "gone" })]);
  expect(groups).toHaveLength(1);
  expect(groups[0].version.id).toBe("alt");
});

test("labels read as beat and alternate, and count correctly", () => {
  expect(versionLabel(v("a", { kind: "candidate", note: "beat 2 alternate 1 of draft d" }))).toBe("Beat 2, alternate 1");
  expect(versionLabel(v("b", { note: "chosen from alternates" }))).toBe("chosen from alternates");
  expect(alternatesLabel(1)).toBe("1 alternate");
  expect(alternatesLabel(2)).toBe("2 alternates");
});
