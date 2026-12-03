import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchQuote, QuoteRequestError, type QuoteResponse } from "./api";

const validRequest = {
  loanAmount: 2500.5,
  loanTermInMonths: 60,
  riskBand: "HIGH",
} as const;

const quoteBody: QuoteResponse = {
  quoteId: "3f6d3a68-cd5e-4a39-a357-0c0f5f2d5194",
  commissionRate: 0.008,
  totalCommission: 20.0,
};

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("fetchQuote", () => {
  it("posts the quote request to /api/quotes and returns the quote", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(quoteBody, 200));
    vi.stubGlobal("fetch", fetchMock);

    const quote = await fetchQuote(validRequest);

    expect(quote).toEqual(quoteBody);
    expect(fetchMock).toHaveBeenCalledOnce();
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/quotes");
    expect(init.method).toBe("POST");
    expect(init.redirect).toBe("error");
    expect(init.signal).toBeInstanceOf(AbortSignal);
    const headers = init.headers as Record<string, string>;
    expect(headers["content-type"]).toBe("application/json");
    expect(init.body).toBe(JSON.stringify(validRequest));
  });

  it("throws the contract error body fields on a non-ok response", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          {
            error: {
              code: "UPSTREAM_UNAVAILABLE",
              message: "The quote service is temporarily unavailable.",
              requestId: "req-123",
            },
          },
          503,
        ),
      ),
    );

    const error = await fetchQuote(validRequest).catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(QuoteRequestError);
    const quoteError = error as QuoteRequestError;
    expect(quoteError.code).toBe("UPSTREAM_UNAVAILABLE");
    expect(quoteError.message).toBe("The quote service is temporarily unavailable.");
    expect(quoteError.requestId).toBe("req-123");
    expect(quoteError.status).toBe(503);
  });

  it("keeps a contract error body without a requestId", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          { error: { code: "VALIDATION_ERROR", message: "loanAmount is invalid." } },
          400,
        ),
      ),
    );

    const error = (await fetchQuote(validRequest).catch((caught: unknown) => caught)) as QuoteRequestError;

    expect(error.code).toBe("VALIDATION_ERROR");
    expect(error.requestId).toBeUndefined();
  });

  it("falls back to a generic message when the error body is not the contract shape", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("<html>Bad Gateway</html>", { status: 502 })),
    );

    const error = (await fetchQuote(validRequest).catch((caught: unknown) => caught)) as QuoteRequestError;

    expect(error.code).toBe("HTTP_502");
    expect(error.message).toBe("Something went wrong while getting your quote. Please try again.");
    expect(error.requestId).toBeUndefined();
    expect(error.status).toBe(502);
  });

  it("throws BAD_RESPONSE when a 200 body is not a valid quote", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse({ unexpected: true }, 200)),
    );

    const error = (await fetchQuote(validRequest).catch((caught: unknown) => caught)) as QuoteRequestError;

    expect(error.code).toBe("BAD_RESPONSE");
  });

  it("throws BAD_RESPONSE when a 200 body is not JSON", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("not json", { status: 200 })),
    );

    const error = (await fetchQuote(validRequest).catch((caught: unknown) => caught)) as QuoteRequestError;

    expect(error.code).toBe("BAD_RESPONSE");
  });

  it("throws BAD_RESPONSE when a 200 body is empty", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("", { status: 200 })),
    );

    const error = (await fetchQuote(validRequest).catch((caught: unknown) => caught)) as QuoteRequestError;

    expect(error.code).toBe("BAD_RESPONSE");
  });

  it("throws REQUEST_TIMEOUT when fetch rejects with TimeoutError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new DOMException("The operation timed out.", "TimeoutError")),
    );

    const error = (await fetchQuote(validRequest).catch((caught: unknown) => caught)) as QuoteRequestError;

    expect(error.code).toBe("REQUEST_TIMEOUT");
    expect(error.message).toBe("The quote service took too long to respond. Please try again.");
  });

  it("throws NETWORK_ERROR when fetch rejects for another reason", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));

    const error = (await fetchQuote(validRequest).catch((caught: unknown) => caught)) as QuoteRequestError;

    expect(error.code).toBe("NETWORK_ERROR");
    expect(error.message).toBe(
      "We could not reach the quote service. Check your connection and try again.",
    );
  });

  it("throws REQUEST_TIMEOUT when reading a 200 body times out", async () => {
    const stalledResponse = {
      ok: true,
      status: 200,
      text: () => Promise.reject(new DOMException("The operation timed out.", "TimeoutError")),
    } as unknown as Response;
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(stalledResponse));

    const error = (await fetchQuote(validRequest).catch((caught: unknown) => caught)) as QuoteRequestError;

    expect(error.code).toBe("REQUEST_TIMEOUT");
  });

  it("throws BAD_RESPONSE when reading a 200 body fails for another reason", async () => {
    const brokenResponse = {
      ok: true,
      status: 200,
      text: () => Promise.reject(new TypeError("terminated")),
    } as unknown as Response;
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(brokenResponse));

    const error = (await fetchQuote(validRequest).catch((caught: unknown) => caught)) as QuoteRequestError;

    expect(error.code).toBe("BAD_RESPONSE");
  });
});
