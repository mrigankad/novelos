import { render, screen } from "@testing-library/react";
import { DeltaReadout } from "@/components/voice/score-card";
import type { VoiceDelta } from "@/lib/api/voice";

const base: VoiceDelta = { chapter: 2, title: "", delta: null, label: "", words: 1200, reference_chunks: 8, mfw: 0 };

test("shows one number with two decimals and its label", () => {
  render(<DeltaReadout delta={{ ...base, delta: 0.8, label: "Close to your voice", mfw: 38 }} />);
  expect(screen.getByText("0.80")).toBeInTheDocument();
  expect(screen.getByText("Close to your voice")).toBeInTheDocument();
});

test("without a number it shows the reason instead", () => {
  render(<DeltaReadout delta={{ ...base, reason: "Needs more of your writing (about 1,500 words) to measure against." }} />);
  expect(screen.getByText(/Needs more of your writing/)).toBeInTheDocument();
  expect(screen.queryByLabelText(/Burrows Delta/)).not.toBeInTheDocument();
});

test("renders nothing before a chapter is measured", () => {
  const { container } = render(<DeltaReadout />);
  expect(container).toBeEmptyDOMElement();
});

test("shows the chapter length and flags low confidence under 2,000 words", () => {
  const { unmount } = render(
    <DeltaReadout delta={{ ...base, delta: 0.8, label: "Close to your voice", mfw: 38, words: 1200, confidence: "low" }} />,
  );
  expect(screen.getByText(/Scored on 1,200 words/)).toBeInTheDocument();
  expect(screen.getByText(/low confidence/)).toBeInTheDocument();
  unmount();
  render(<DeltaReadout delta={{ ...base, delta: 0.8, label: "Close to your voice", mfw: 38, words: 2400, confidence: "ok" }} />);
  expect(screen.getByText(/Scored on 2,400 words/)).toBeInTheDocument();
  expect(screen.queryByText(/low confidence/)).not.toBeInTheDocument();
});
