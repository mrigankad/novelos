import { describe, expect, it } from "vitest";
import { tapAction, tapZone, type TapState } from "@/lib/reader-tap";

const mid: TapState = { scrollY: 1000, viewport: 700, docHeight: 5000, hasPrev: true, hasNext: true };

describe("tapZone", () => {
  it("splits the width into thirds", () => {
    expect(tapZone(10, 390)).toBe("back");
    expect(tapZone(195, 390)).toBe("middle");
    expect(tapZone(380, 390)).toBe("forward");
  });
  it("treats an unknown width as middle", () => {
    expect(tapZone(10, 0)).toBe("middle");
  });
});

describe("tapAction", () => {
  it("scrolls a page forward and back inside a chapter", () => {
    expect(tapAction("forward", mid)).toEqual({ kind: "scroll", delta: 595 });
    expect(tapAction("back", mid)).toEqual({ kind: "scroll", delta: -595 });
  });
  it("moves to the next chapter at the foot of the page", () => {
    const end = { ...mid, scrollY: 4300 };
    expect(tapAction("forward", end)).toEqual({ kind: "chapter", dir: 1 });
  });
  it("moves to the previous chapter at the top", () => {
    expect(tapAction("back", { ...mid, scrollY: 0 })).toEqual({ kind: "chapter", dir: -1 });
  });
  it("does nothing past the first or last chapter", () => {
    expect(tapAction("back", { ...mid, scrollY: 0, hasPrev: false })).toEqual({ kind: "none" });
    expect(tapAction("forward", { ...mid, scrollY: 4300, hasNext: false })).toEqual({ kind: "none" });
  });
  it("never pages from the middle third", () => {
    expect(tapAction("middle", mid)).toEqual({ kind: "none" });
  });
});
