import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { FirstRunImport } from "@/components/onboarding/first-run-import";
import { projectsApi } from "@/lib/api";
import { transferApi } from "@/lib/api/transfer";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => vi.fn() }));

afterEach(() => { vi.restoreAllMocks(); });

function renderWith(run: unknown) {
  vi.spyOn(transferApi, "preview").mockResolvedValue({ title: "Book", words: 10, chapters: [{ number: 1, title: "One", words: 10 }] } as never);
  vi.spyOn(transferApi, "startImport").mockResolvedValue({ project: { id: "p1" }, run_id: "r1" } as never);
  vi.spyOn(transferApi, "importRun").mockResolvedValue(run as never);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><FirstRunImport onSample={() => {}} sampling={false} /></QueryClientProvider>);
}

async function startAFailingImport() {
  const { container } = renderWith({ id: "r1", status: "failed", error: "disk full", output: {} });
  const input = container.querySelector('input[type="file"]') as HTMLInputElement;
  fireEvent.change(input, { target: { files: [new File(["x"], "book.txt", { type: "text/plain" })] } });
  await screen.findByRole("button", { name: /Import 1 chapter/ });
  fireEvent.click(screen.getByRole("button", { name: /Import 1 chapter/ }));
  await screen.findByText("disk full");
}

test("a failed import offers Retry and Delete, never Open the book", async () => {
  await startAFailingImport();
  expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Delete" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Open the book" })).not.toBeInTheDocument();
});

test("Delete removes the stuck book", async () => {
  const remove = vi.spyOn(projectsApi, "remove").mockResolvedValue(undefined as never);
  await startAFailingImport();
  fireEvent.click(screen.getByRole("button", { name: "Delete" }));
  await waitFor(() => expect(remove).toHaveBeenCalledWith("p1"));
});

test("Retry removes the failed book and starts the same file again", async () => {
  const remove = vi.spyOn(projectsApi, "remove").mockResolvedValue(undefined as never);
  await startAFailingImport();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(remove).toHaveBeenCalledWith("p1"));
  await waitFor(() => expect(transferApi.startImport).toHaveBeenCalledTimes(2));
});

test("a finished import with no errors opens the book", async () => {
  const { container } = renderWith({ id: "r1", status: "done", output: { chapters: 1, errors: [] } });
  const input = container.querySelector('input[type="file"]') as HTMLInputElement;
  fireEvent.change(input, { target: { files: [new File(["x"], "book.txt", { type: "text/plain" })] } });
  await screen.findByRole("button", { name: /Import 1 chapter/ });
  fireEvent.click(screen.getByRole("button", { name: /Import 1 chapter/ }));
  await waitFor(() => expect(transferApi.importRun).toHaveBeenCalled());
});
