import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { JudgeAgreement, JudgeAgreementStat } from "@/components/voice/judge-agreement";
import { voiceApi, type JudgeAgreement as Agreement } from "@/lib/api/voice";
import { ApiError } from "@/lib/api";

const base: Agreement = {
  proposals: 0, pending: 0, decided: 0, judged: 0, agreements: 0, agreement_rate: null,
  accepted_when_judge_proposed: null, rejected_when_judge_kept_current: null,
};

afterEach(() => { vi.restoreAllMocks(); });

test("shows the rate and the number of decisions it rests on", () => {
  render(<JudgeAgreementStat agreement={{ ...base, judged: 12, agreements: 9, agreement_rate: 0.75 }} />);
  expect(screen.getByText("75%")).toBeInTheDocument();
  expect(screen.getByText("(12 decisions)")).toBeInTheDocument();
  expect(screen.getByText(/Judge agrees with you/)).toBeInTheDocument();
});

test("four decisions is still the empty state", () => {
  render(<JudgeAgreementStat agreement={{ ...base, judged: 4, agreements: 4, agreement_rate: 1 }} />);
  expect(screen.queryByText("100%")).not.toBeInTheDocument();
  expect(screen.getByText(/Not enough decisions yet/)).toBeInTheDocument();
  expect(screen.getByText(/\(4 so far\)/)).toBeInTheDocument();
});

test("five decisions is enough to show the stat", () => {
  render(<JudgeAgreementStat agreement={{ ...base, judged: 5, agreements: 3, agreement_rate: 0.6 }} />);
  expect(screen.getByText("60%")).toBeInTheDocument();
});

test("no data yet shows the empty state, not a number", () => {
  render(<JudgeAgreementStat />);
  expect(screen.getByText(/Not enough decisions yet/)).toBeInTheDocument();
});

test("loads the agreement endpoint for the project", async () => {
  const spy = vi.spyOn(voiceApi, "judgeAgreement").mockResolvedValue({ ...base, judged: 10, agreement_rate: 0.5 });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><JudgeAgreement projectId="p1" /></QueryClientProvider>);
  expect(await screen.findByText("50%")).toBeInTheDocument();
  expect(spy).toHaveBeenCalledWith("p1");
});

test("a failed judge request says so instead of 'not enough decisions'", async () => {
  vi.spyOn(voiceApi, "judgeAgreement").mockRejectedValue(new ApiError(500, "boom"));
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><JudgeAgreement projectId="p1" /></QueryClientProvider>);
  expect(await screen.findByText(/Couldn't load judge agreement/)).toBeInTheDocument();
  expect(screen.queryByText(/Not enough decisions yet/)).not.toBeInTheDocument();
});
