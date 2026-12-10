import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { Sheet } from "@/components/settings/sheet";

function Harness({ onClose }: { onClose?: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>Open sheet</button>
      <Sheet open={open} title="Add connection" onClose={() => { setOpen(false); onClose?.(); }}
        footer={<button type="button">Save</button>}>
        <input aria-label="Key" />
      </Sheet>
    </>
  );
}

test("focus moves into the dialog, Tab stays inside it, Escape closes and returns focus", async () => {
  const closed = vi.fn();
  render(<Harness onClose={closed} />);
  const opener = screen.getByRole("button", { name: "Open sheet" });
  opener.focus();
  await userEvent.click(opener);

  const dialog = screen.getByRole("dialog", { name: "Add connection" });
  expect(dialog).toContainElement(document.activeElement as HTMLElement);

  // Walk forward past the last control: focus must wrap back inside the dialog.
  for (let i = 0; i < 6; i++) {
    await userEvent.tab();
    expect(dialog).toContainElement(document.activeElement as HTMLElement);
  }

  await userEvent.keyboard("{Escape}");
  expect(closed).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(opener).toHaveFocus();
});

test("Shift+Tab from the first control wraps to the last", async () => {
  render(<Harness />);
  const opener = screen.getByRole("button", { name: "Open sheet" });
  await userEvent.click(opener);
  const dialog = screen.getByRole("dialog", { name: "Add connection" });
  const save = screen.getByRole("button", { name: "Save" });
  expect(dialog).toContainElement(screen.getByRole("button", { name: "Close panel" }));
  await userEvent.keyboard("{Shift>}{Tab}{/Shift}");
  expect(save).toHaveFocus();
});
