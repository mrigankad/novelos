import { describe, expect, it } from "vitest";
import { idleDelayMs, LIVE_IDLE_MS, QUIET_IDLE_MS } from "@/lib/suggest-timing";

describe("suggestion idle timing", () => {
  it("waits 8 seconds in quiet mode", () => {
    expect(idleDelayMs(true)).toBe(8000);
    expect(QUIET_IDLE_MS).toBe(8000);
  });
  it("uses the shorter live pause when quiet mode is off", () => {
    expect(idleDelayMs(false)).toBe(LIVE_IDLE_MS);
    expect(LIVE_IDLE_MS).toBeLessThan(QUIET_IDLE_MS);
  });
});
