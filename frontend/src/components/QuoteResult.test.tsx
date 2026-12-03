import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { QuoteResult } from "./QuoteResult";

afterEach(cleanup);

const quote = {
  quoteId: "3f6d3a68-cd5e-4a39-a357-0c0f5f2d5194",
  commissionRate: 0.008,
  totalCommission: 20,
};

describe("QuoteResult", () => {
  it("shows the quote id, rate, total and risk band", () => {
    render(<QuoteResult quote={quote} riskBand="HIGH" />);

    expect(screen.getByText("3f6d3a68-cd5e-4a39-a357-0c0f5f2d5194")).toBeInTheDocument();
    expect(screen.getByText("0.80%")).toBeInTheDocument();
    expect(screen.getByText("$20.00")).toBeInTheDocument();
    expect(screen.getByText("High risk")).toBeInTheDocument();
  });

  it.each([
    ["LOW", "Low risk"],
    ["MEDIUM", "Medium risk"],
    ["HIGH", "High risk"],
  ] as const)("summarises risk band %s as %s", (riskBand, label) => {
    render(<QuoteResult quote={quote} riskBand={riskBand} />);

    expect(screen.getByText(label)).toBeInTheDocument();
  });
});
