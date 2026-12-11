import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { vi } from "vitest";
import { Slider } from "@/components/ui/slider";

function Controlled({ onCommit }: { onCommit?: (v: number) => void }) {
  const [v, setV] = useState(0.5);
  return <Slider label="Temperature" min={0} max={1.5} step={0.05} value={v} onChange={setV} onCommit={onCommit} />;
}

test("exposes a labelled slider with its current value", () => {
  render(<Slider label="Importance" min={0} max={1} step={0.1} value={0.7} onChange={() => {}} />);
  const s = screen.getByRole("slider", { name: "Importance" });
  expect(s).toHaveAttribute("aria-valuenow", "0.7");
  expect(s).toHaveAttribute("aria-valuemin", "0");
  expect(s).toHaveAttribute("aria-valuemax", "1");
  expect(s).toHaveAttribute("tabindex", "0");
});

test("arrow keys step the value and commit it", async () => {
  const onCommit = vi.fn();
  render(<Controlled onCommit={onCommit} />);
  const s = screen.getByRole("slider", { name: "Temperature" });
  s.focus();
  await userEvent.keyboard("{ArrowRight}");
  expect(s).toHaveAttribute("aria-valuenow", "0.55");
  expect(onCommit).toHaveBeenLastCalledWith(0.55);
  await userEvent.keyboard("{ArrowLeft}{ArrowLeft}");
  expect(s).toHaveAttribute("aria-valuenow", "0.45");
  expect(onCommit).toHaveBeenLastCalledWith(0.45);
});

test("PageUp, Home and End jump, and the value stays inside the range", async () => {
  render(<Controlled />);
  const s = screen.getByRole("slider", { name: "Temperature" });
  s.focus();
  await userEvent.keyboard("{PageUp}");
  expect(s).toHaveAttribute("aria-valuenow", "1");
  await userEvent.keyboard("{End}");
  expect(s).toHaveAttribute("aria-valuenow", "1.5");
  await userEvent.keyboard("{ArrowRight}");
  expect(s).toHaveAttribute("aria-valuenow", "1.5");
  await userEvent.keyboard("{Home}");
  expect(s).toHaveAttribute("aria-valuenow", "0");
});

test("disabled slider ignores the keyboard", async () => {
  const onChange = vi.fn();
  render(<Slider label="Temperature" min={0} max={1} value={0.5} disabled onChange={onChange} />);
  const s = screen.getByRole("slider", { name: "Temperature" });
  expect(s).toHaveAttribute("tabindex", "-1");
  s.focus();
  await userEvent.keyboard("{ArrowRight}");
  expect(onChange).not.toHaveBeenCalled();
});
