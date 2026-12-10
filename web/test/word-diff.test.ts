import { diffStats, wordDiff, type DiffPart } from "@/components/manuscript/word-diff";

/** The two sides a diff must reproduce: "before" is same+del, "after" is same+add. */
function sides(parts: DiffPart[]) {
  const before = parts.filter((p) => p.type !== "add").map((p) => p.text).join("");
  const after = parts.filter((p) => p.type !== "del").map((p) => p.text).join("");
  return { before, after };
}

test("identical text is one unchanged span", () => {
  expect(wordDiff("The door opened.", "The door opened.")).toEqual([{ type: "same", text: "The door opened." }]);
  expect(diffStats(wordDiff("a b", "a b"))).toEqual({ added: 0, removed: 0 });
});

test("an inserted word is marked as added, surrounded by unchanged text", () => {
  const parts = wordDiff("She ran home", "She ran quickly home");
  expect(parts.filter((p) => p.type === "add").map((p) => p.text).join("")).toContain("quickly");
  expect(parts.filter((p) => p.type === "del")).toHaveLength(0);
  expect(diffStats(parts)).toEqual({ added: 1, removed: 0 });
});

test("a replaced word is one removal and one addition", () => {
  const parts = wordDiff("the big dog", "the small dog");
  expect(parts.find((p) => p.type === "del")?.text).toContain("big");
  expect(parts.find((p) => p.type === "add")?.text).toContain("small");
  expect(diffStats(parts)).toEqual({ added: 1, removed: 1 });
});

test("empty sides", () => {
  expect(diffStats(wordDiff("", "one two"))).toEqual({ added: 2, removed: 0 });
  expect(diffStats(wordDiff("one two", ""))).toEqual({ added: 0, removed: 2 });
  expect(wordDiff("", "")).toEqual([]);
});

test("whitespace and punctuation changes are kept, so the sides rebuild exactly", () => {
  const cases: [string, string][] = [
    ["Hello,  world.\n\nNew para", "Hello, world!\n\nNew para here"],
    ["keep this and that", "keep that and this"],
    ["  leading space", "leading space  "],
  ];
  for (const [a, b] of cases) {
    const { before, after } = sides(wordDiff(a, b));
    expect(before).toBe(a);
    expect(after).toBe(b);
  }
});

test("oversized inputs fall back to one replacement and still rebuild both sides", () => {
  // 2,100 tokens a side: the alignment table would be ~4.4M cells, above the cap.
  const a = Array.from({ length: 2100 }, (_, i) => `alpha${i}`).join(" ");
  const b = Array.from({ length: 2100 }, (_, i) => `beta${i}`).join(" ");
  const parts = wordDiff(a, b);
  expect(parts.map((p) => p.type)).toEqual(["del", "add"]);
  const { before, after } = sides(parts);
  expect(before).toBe(a);
  expect(after).toBe(b);
});
