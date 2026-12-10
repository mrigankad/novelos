import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useConfirm } from "@/components/ui/confirm-dialog";

function Harness({ onResult }: { onResult: (ok: boolean) => void }) {
  const { confirm, dialog } = useConfirm();
  return (
    <>
      <button type="button" onClick={async () => onResult(await confirm({ title: "Delete entry?", confirmLabel: "Delete", danger: true }))}>
        Open
      </button>
      {dialog}
    </>
  );
}

test("resolves true on confirm and returns focus to the opener", async () => {
  const results: boolean[] = [];
  render(<Harness onResult={(ok) => results.push(ok)} />);
  const opener = screen.getByRole("button", { name: "Open" });
  opener.focus();
  await userEvent.click(opener);
  expect(screen.getByRole("alertdialog", { name: "Delete entry?" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
  await userEvent.click(screen.getByRole("button", { name: "Delete" }));
  await act(async () => {});
  expect(results).toEqual([true]);
  expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  expect(opener).toHaveFocus();
});

test("Escape cancels and resolves false", async () => {
  const results: boolean[] = [];
  render(<Harness onResult={(ok) => results.push(ok)} />);
  await userEvent.click(screen.getByRole("button", { name: "Open" }));
  await userEvent.keyboard("{Escape}");
  await act(async () => {});
  expect(results).toEqual([false]);
  expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
});

test("Tab stays inside the dialog", async () => {
  render(<Harness onResult={() => {}} />);
  await userEvent.click(screen.getByRole("button", { name: "Open" }));
  await userEvent.tab();
  expect(screen.getByRole("button", { name: "Delete" })).toHaveFocus();
  await userEvent.tab();
  expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
});
