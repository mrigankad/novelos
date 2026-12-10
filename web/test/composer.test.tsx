import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Composer } from "@/components/agents/composer";
import type { Agent } from "@/lib/api/agents";

const AGENTS = [
  { id: "a1", name: "Iris", role: "scribe", enabled: true },
  { id: "a2", name: "Rowan", role: "editor", enabled: true },
] as unknown as Agent[];

test("the message box has an accessible name", () => {
  render(<Composer agents={AGENTS} onSend={() => {}} />);
  expect(screen.getByRole("textbox", { name: "Message the room" })).toBeInTheDocument();
});

test("Enter sends, Shift+Enter does not", async () => {
  const onSend = vi.fn();
  render(<Composer agents={AGENTS} onSend={onSend} />);
  const box = screen.getByRole("textbox", { name: "Message the room" });
  await userEvent.type(box, "hello");
  await userEvent.keyboard("{Shift>}{Enter}{/Shift}");
  expect(onSend).not.toHaveBeenCalled();
  await userEvent.keyboard("{Enter}");
  expect(onSend).toHaveBeenCalledWith("hello");
});

test("Enter that confirms an IME candidate does not send", async () => {
  const onSend = vi.fn();
  render(<Composer agents={AGENTS} onSend={onSend} />);
  const box = screen.getByRole("textbox", { name: "Message the room" });
  await userEvent.type(box, "こんにちは");
  fireEvent.keyDown(box, { key: "Enter", isComposing: true });
  expect(onSend).not.toHaveBeenCalled();
  expect(box).toHaveValue("こんにちは");
  fireEvent.keyDown(box, { key: "Enter" });
  expect(onSend).toHaveBeenCalledWith("こんにちは");
});

test("typing @ opens the cast and Enter inserts the chosen agent", async () => {
  render(<Composer agents={AGENTS} onSend={() => {}} />);
  const box = screen.getByRole("textbox", { name: "Message the room" });
  await userEvent.type(box, "@Ir");
  expect(screen.getByRole("listbox")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Iris/ })).toBeInTheDocument();
  await userEvent.keyboard("{Enter}");
  expect(box).toHaveValue("@Iris ");
  expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
});
