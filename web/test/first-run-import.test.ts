import { describe, expect, it } from "vitest";
import { stepLabel } from "@/components/onboarding/first-run-import";

describe("first-run import progress copy", () => {
  it("names the step the job is on", () => {
    expect(stepLabel(undefined)).toBe("Starting the import");
    expect(stepLabel({ id: "r", status: "running", output: { step: "chapters" } })).toBe("Writing the chapters");
    expect(stepLabel({ id: "r", status: "running", output: { step: "codex" } })).toContain("Codex");
  });
  it("counts facts chapter by chapter without overrunning the total", () => {
    const run = { id: "r", status: "running" as const, output: { step: "facts" as const, done: 1, total: 4 } };
    expect(stepLabel(run)).toBe("Recording facts from chapter 2 of 4");
    const last = { id: "r", status: "running" as const, output: { step: "facts" as const, done: 4, total: 4 } };
    expect(stepLabel(last)).toBe("Recording facts from chapter 4 of 4");
  });
});
