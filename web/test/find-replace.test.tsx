import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FindReplace } from "@/components/manuscript/find-replace";
import { ApiError } from "@/lib/api";
import { findReplaceApi, type FindResult, picksOf } from "@/lib/api/find-replace";

const m = (start: number, before: string) => ({ start, before, found: "orchard", replacement: "grove", after: "." });
const result: FindResult = {
  total: 3, truncated: false,
  chapters: [
    { id: "a", number: 1, title: "First Frost", digest: "d1", matches: [m(4, "The "), m(40, "That ")] },
    { id: "b", number: 2, title: "The River", digest: "d2", matches: [m(9, "Through the ")] },
  ],
};

function show(props: { query?: string; replacement?: string } = { query: "orchard", replacement: "grove" }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><FindReplace id="p1" {...props} /></QueryClientProvider>);
}

beforeEach(() => { vi.spyOn(findReplaceApi, "find").mockResolvedValue(result); });
afterEach(() => { vi.restoreAllMocks(); });

test("picks leave out skipped matches, and a tick does not survive a changed chapter", () => {
  expect(picksOf(result, new Set(["a:d1:4", "b:d2:9"]))).toEqual([{ id: "a", digest: "d1", starts: [40] }]);
  expect(picksOf(result, new Set(["a:old:4"]))[0].starts).toEqual([4, 40]);
});

test("replaces only the ticked matches, then offers undo", async () => {
  const changes = [{ chapter_id: "a", number: 1, version_id: "v1", digest: "n1" }];
  const replace = vi.spyOn(findReplaceApi, "replace").mockResolvedValue({ replaced: 2, changes });
  const undo = vi.spyOn(findReplaceApi, "undo").mockResolvedValue({ chapters: [1] });
  show();
  await userEvent.click(await screen.findByRole("checkbox", { name: "The orchard." }));
  expect(screen.getByRole("checkbox", { name: "All matches in 1. First Frost" })).toHaveAttribute("aria-checked", "mixed");
  await userEvent.click(screen.getByRole("button", { name: "Replace 2 matches" }));
  expect(replace.mock.calls[0][2]).toEqual([{ id: "a", digest: "d1", starts: [40] }, { id: "b", digest: "d2", starts: [9] }]);
  await userEvent.click(await screen.findByRole("button", { name: "Undo all" }));
  expect(undo).toHaveBeenCalledWith("p1", changes);
});

test("a chapter that changed since the preview says nothing was replaced", async () => {
  vi.spyOn(findReplaceApi, "replace").mockRejectedValue(new ApiError(409, "Chapter 2 changed since this preview."));
  show();
  await userEvent.click(await screen.findByRole("button", { name: "Replace 3 matches" }));
  expect(await screen.findByText("Nothing was replaced")).toBeInTheDocument();
  expect(screen.getByText(/Chapter 2 changed since this preview/)).toBeInTheDocument();
});

test("an empty replacement deletes, and says so", async () => {
  show({ query: "orchard" });
  expect(await screen.findByRole("button", { name: "Delete 3 matches" })).toBeInTheDocument();
});

test("too many matches cannot be replaced", async () => {
  vi.spyOn(findReplaceApi, "find").mockResolvedValue({ ...result, truncated: true });
  show();
  expect(await screen.findByText(/Make the search more specific/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Replace/ })).toBeDisabled();
});

test("an empty search asks the server nothing", async () => {
  show({});
  await waitFor(() => expect(screen.getByLabelText("Find")).toHaveFocus());
  expect(findReplaceApi.find).not.toHaveBeenCalled();
});
