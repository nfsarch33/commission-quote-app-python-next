import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent, { type UserEvent } from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { QuoteWorkbench } from "./QuoteWorkbench";

const quoteResponse = {
  quoteId: "3f6d3a68-cd5e-4a39-a357-0c0f5f2d5194",
  commissionRate: 0.008,
  totalCommission: 20,
};

async function submitQuote(user: UserEvent) {
  await user.type(screen.getByLabelText("Loan amount (AUD)"), "2500.50");
  await user.type(screen.getByLabelText("Loan term (months)"), "60");
  await user.selectOptions(screen.getByLabelText("Risk band"), "HIGH");
  await user.click(screen.getByRole("button", { name: "Get quote" }));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("QuoteWorkbench", () => {
  it("shows only the form while idle", () => {
    vi.stubGlobal("fetch", vi.fn());
    render(<QuoteWorkbench />);

    expect(screen.getByRole("button", { name: "Get quote" })).toBeEnabled();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("disables the button while loading, then announces the result", async () => {
    const user = userEvent.setup();
    let resolveFetch: ((response: Response) => void) | undefined;
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(
        () =>
          new Promise<Response>((resolve) => {
            resolveFetch = resolve;
          }),
      ),
    );
    render(<QuoteWorkbench />);

    await submitQuote(user);

    expect(screen.getByRole("button", { name: "Get quote" })).toBeDisabled();

    resolveFetch?.(
      new Response(JSON.stringify(quoteResponse), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const result = await screen.findByRole("status");
    expect(result).toHaveTextContent("3f6d3a68-cd5e-4a39-a357-0c0f5f2d5194");
    expect(result).toHaveTextContent("$20.00");
    expect(result).toHaveTextContent("0.80%");
    expect(result).toHaveTextContent("High risk");
    expect(screen.getByRole("button", { name: "Get quote" })).toBeEnabled();
  });

  it("shows the error banner with reference id and keeps the form values", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            error: {
              code: "UPSTREAM_UNAVAILABLE",
              message: "The quote service is temporarily unavailable. Please try again.",
              requestId: "req-42",
            },
          }),
          { status: 503, headers: { "content-type": "application/json" } },
        ),
      ),
    );
    render(<QuoteWorkbench />);

    await submitQuote(user);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(
      "The quote service is temporarily unavailable. Please try again.",
    );
    expect(alert).toHaveTextContent("req-42");
    expect(screen.getByLabelText("Loan amount (AUD)")).toHaveValue("2500.50");
  });

  it("retries without clearing the form", async () => {
    const user = userEvent.setup();
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            error: { code: "UPSTREAM_TIMEOUT", message: "Too slow.", requestId: "req-1" },
          }),
          { status: 504, headers: { "content-type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(quoteResponse), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      );
    vi.stubGlobal("fetch", fetchMock);
    render(<QuoteWorkbench />);

    await submitQuote(user);
    await screen.findByRole("alert");

    await user.click(screen.getByRole("button", { name: "Try again" }));

    await waitFor(async () => {
      expect(screen.getByRole("status")).toHaveTextContent("$20.00");
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(screen.getByLabelText("Loan amount (AUD)")).toHaveValue("2500.50");
  });

  it("shows the timeout message when the client times out", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new DOMException("The operation timed out.", "TimeoutError")),
    );
    render(<QuoteWorkbench />);

    await submitQuote(user);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The quote service took too long to respond. Please try again.");
  });

  it("shows a generic message for unexpected failures", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "fetchQuote").mockRejectedValue(new RangeError("surprise"));
    render(<QuoteWorkbench />);

    await submitQuote(user);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Something went wrong while getting your quote. Please try again.");
    expect(alert).not.toHaveTextContent("Reference ID:");
  });

  it("shows the contract error message when there is no reference id", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            error: { code: "VALIDATION_ERROR", message: "loanAmount must be at least 1000." },
          }),
          { status: 400, headers: { "content-type": "application/json" } },
        ),
      ),
    );
    render(<QuoteWorkbench />);

    await submitQuote(user);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("loanAmount must be at least 1000.");
    expect(alert).not.toHaveTextContent("Reference ID:");
  });
});
