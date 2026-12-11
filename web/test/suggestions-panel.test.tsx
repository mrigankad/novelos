import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { SuggestionsPanel } from "@/components/manuscript/suggestions";
import { Toaster } from "@/components/ui/toast";
import { ApiError } from "@/lib/api";
import { suggestionsApi, type Suggestion } from "@/lib/api/suggestions";

const item: Suggestion = {
  id: "s1", chapter: 1, run_id: null, quote: "old line", replacement: "new line", reason: "tighter",
  kind: "tighten", status: "open", created_at: "2026-01-01T00:00:00Z",
};

function renderPanel(props: Partial<Parameters<typeof SuggestionsPanel>[0]> = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const all = {
    id: "p1", n: 1, items: [item], activeId: null, onActive: vi.fn(), beforeAction: vi.fn(async () => {}),
    onApplied: vi.fn(), quiet: false, typedAt: 0, requestTick: 0, ...props,
  };
  const ui = (p: typeof all) => (
    <QueryClientProvider client={qc}><Toaster><SuggestionsPanel {...p} /></Toaster></QueryClientProvider>
  );
  const r = render(ui(all));
  return { ...r, all, rerenderWith: (over: Partial<typeof all>) => r.rerender(ui({ ...all, ...over })) };
}

afterEach(() => { vi.restoreAllMocks(); });

test("keyboard focus on a suggestion highlights it, like hover does", async () => {
  const onActive = vi.fn();
  renderPanel({ onActive });
  await userEvent.tab();
  await userEvent.tab();
  // The first focusable control in the list is the Accept button.
  screen.getByRole("button", { name: /Accept/ }).focus();
  expect(onActive).toHaveBeenCalledWith("s1");
});

test("an idle run that cannot start shows its error once and stops retrying", async () => {
  const start = vi.spyOn(suggestionsApi, "start").mockRejectedValue(new ApiError(400, "No AI provider is set for the Editor."));
  const { rerenderWith } = renderPanel({ typedAt: 0 });
  rerenderWith({ typedAt: 1 });
  expect(await screen.findByRole("alert", {}, { timeout: 4000 })).toHaveTextContent("No AI provider is set for the Editor.");
  expect(start).toHaveBeenCalledTimes(1);
  expect(start).toHaveBeenCalledWith("p1", 1, "", "idle");

  // A further pause does not start another idle run or toast an error.
  rerenderWith({ typedAt: 2 });
  await act(async () => { await new Promise((r) => setTimeout(r, 2300)); });
  expect(start).toHaveBeenCalledTimes(1);
  expect(screen.getAllByRole("alert")).toHaveLength(1);
});

test("a manual request clears the idle pause", async () => {
  const start = vi.spyOn(suggestionsApi, "start")
    .mockRejectedValueOnce(new ApiError(400, "No AI provider is set for the Editor."))
    .mockResolvedValue({ run_id: "r1" });
  const { rerenderWith } = renderPanel({ typedAt: 0 });
  rerenderWith({ typedAt: 1 });
  await screen.findByRole("alert", {}, { timeout: 4000 });
  await userEvent.click(screen.getByRole("button", { name: /Suggest edits/ }));
  await waitFor(() => expect(start).toHaveBeenCalledTimes(2));
  expect(start).toHaveBeenLastCalledWith("p1", 1, "", "manual");
  await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
});

test("a 409 on accept gets the passage-changed message", async () => {
  vi.spyOn(suggestionsApi, "accept").mockRejectedValue(new ApiError(409, "stale"));
  renderPanel();
  await userEvent.click(screen.getByRole("button", { name: /Accept/ }));
  expect(await screen.findByText("That passage has changed since the Editor read it.")).toBeInTheDocument();
});
