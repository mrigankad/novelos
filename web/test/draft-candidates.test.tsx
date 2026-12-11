import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { DraftCandidates } from "@/components/manuscript/draft-candidates";
import { projectsApi, type Project } from "@/lib/api";

const project = (n?: number) => ({ id: "p1", bible: n === undefined ? {} : { draft_candidates: n } }) as unknown as Project;

function renderIt(p: Project) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={qc}><DraftCandidates id="p1" project={p} /></QueryClientProvider>);
}

afterEach(() => { vi.restoreAllMocks(); });

test("shows the cost hint in one line", () => {
  renderIt(project(2));
  expect(screen.getByText("Each extra candidate adds one model call per beat.")).toBeInTheDocument();
});

test("defaults to 2 when the bible has no value", () => {
  renderIt(project());
  expect(screen.getByRole("button", { name: "Draft candidates per beat" })).toHaveTextContent("2 (default)");
});

test("saves the chosen count through the typed endpoint", async () => {
  const spy = vi.spyOn(projectsApi, "setDraftCandidates").mockResolvedValue(project(4));
  renderIt(project(2));
  fireEvent.click(screen.getByRole("button", { name: "Draft candidates per beat" }));
  fireEvent.click(await screen.findByRole("option", { name: "4" }));
  await waitFor(() => expect(spy).toHaveBeenCalledWith("p1", 4));
});
