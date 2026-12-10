import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { tabPanelProps, Tabs, type TabItem } from "@/components/ui/tabs";

const ITEMS: TabItem<"plan" | "write" | "revise">[] = [
  { id: "plan", label: "plan" },
  { id: "write", label: "write" },
  { id: "revise", label: "revise" },
];

function Harness({ onChange }: { onChange?: (v: string) => void }) {
  const [v, setV] = useState<"plan" | "write" | "revise">("write");
  return (
    <>
      <Tabs base="t" label="Mode" items={ITEMS} value={v} onChange={(x) => { setV(x); onChange?.(x); }} />
      <div {...tabPanelProps("t", v)}>body for {v}</div>
    </>
  );
}

test("only the selected tab is in the Tab order, and it is linked to the panel", () => {
  render(<Harness />);
  const write = screen.getByRole("tab", { name: "write" });
  expect(write).toHaveAttribute("aria-selected", "true");
  expect(write).toHaveAttribute("tabindex", "0");
  expect(screen.getByRole("tab", { name: "plan" })).toHaveAttribute("tabindex", "-1");
  expect(write).toHaveAttribute("aria-controls", "t-panel");
  const panel = screen.getByRole("tabpanel");
  expect(panel).toHaveAttribute("id", "t-panel");
  expect(panel).toHaveAttribute("aria-labelledby", write.id);
});

test("arrow keys move focus and selection, wrapping at the ends", async () => {
  const picked: string[] = [];
  render(<Harness onChange={(v) => picked.push(v)} />);
  screen.getByRole("tab", { name: "write" }).focus();
  await userEvent.keyboard("{ArrowRight}");
  expect(screen.getByRole("tab", { name: "revise" })).toHaveFocus();
  expect(screen.getByRole("tab", { name: "revise" })).toHaveAttribute("aria-selected", "true");
  await userEvent.keyboard("{ArrowRight}");
  expect(screen.getByRole("tab", { name: "plan" })).toHaveFocus();
  await userEvent.keyboard("{ArrowLeft}");
  expect(screen.getByRole("tab", { name: "revise" })).toHaveFocus();
  expect(picked).toEqual(["revise", "plan", "revise"]);
});

test("Home and End jump to the first and last tab", async () => {
  render(<Harness />);
  screen.getByRole("tab", { name: "write" }).focus();
  await userEvent.keyboard("{End}");
  expect(screen.getByRole("tab", { name: "revise" })).toHaveFocus();
  await userEvent.keyboard("{Home}");
  expect(screen.getByRole("tab", { name: "plan" })).toHaveFocus();
  expect(screen.getByRole("tabpanel")).toHaveTextContent("body for plan");
});
