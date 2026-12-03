import { z } from "zod";
import type { components } from "../generated/openapi";
import type { QuoteRequest } from "./validation";

// Longer than the backend's whole-call budget, so a hung backend
// becomes a readable client error instead of a dead spinner.
export const REQUEST_TIMEOUT_MS = 15_000;

export type QuoteResponse = components["schemas"]["QuoteResponse"];

export type ApiErrorBody = {
  error: {
    code: string;
    message: string;
    requestId?: string;
  };
};

export class QuoteRequestError extends Error {
  readonly code: string;
  readonly requestId?: string;
  readonly status?: number;

  constructor(
    code: string,
    message: string,
    options?: { requestId?: string; status?: number; cause?: unknown },
  ) {
    super(message);
    this.name = "QuoteRequestError";
    this.code = code;
    this.requestId = options?.requestId;
    this.status = options?.status;
  }
}

const quoteResponseSchema = z.object({
  quoteId: z.string().min(1),
  commissionRate: z.number().finite(),
  totalCommission: z.number().finite(),
});

const errorBodySchema = z.object({
  error: z.object({
    code: z.string(),
    message: z.string(),
    requestId: z.string().optional(),
  }),
});

const GENERIC_ERROR_MESSAGE = "Something went wrong while getting your quote. Please try again.";

// Duck-typed on name: DOMException instances come from a different realm
// under jsdom, so instanceof checks fail across environments.
function isTimeout(error: unknown): boolean {
  return (
    typeof error === "object" && error !== null && (error as { name?: unknown }).name === "TimeoutError"
  );
}

// Reads the body once and never lets a parse failure pose as a network
// fault: only a genuine timeout rethrows.
async function readBody(response: Response): Promise<unknown> {
  let text: string;
  try {
    text = await response.text();
  } catch (cause) {
    if (isTimeout(cause)) {
      throw cause;
    }
    return undefined;
  }
  if (!text) {
    return undefined;
  }
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return undefined;
  }
}

export async function fetchQuote(request: QuoteRequest): Promise<QuoteResponse> {
  let response: Response;
  try {
    response = await fetch("/api/quotes", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(request),
      redirect: "error",
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    });
  } catch (cause) {
    if (isTimeout(cause)) {
      throw new QuoteRequestError("REQUEST_TIMEOUT", "The quote service took too long to respond. Please try again.", { cause });
    }
    throw new QuoteRequestError(
      "NETWORK_ERROR",
      "We could not reach the quote service. Check your connection and try again.",
      { cause },
    );
  }

  let body: unknown;
  try {
    body = await readBody(response);
  } catch (cause) {
    // readBody rethrows only timeouts, by construction.
    throw new QuoteRequestError("REQUEST_TIMEOUT", "The quote service took too long to respond. Please try again.", { cause });
  }

  if (!response.ok) {
    const contractError = errorBodySchema.safeParse(body);
    if (contractError.success) {
      throw new QuoteRequestError(contractError.data.error.code, contractError.data.error.message, {
        requestId: contractError.data.error.requestId,
        status: response.status,
      });
    }
    throw new QuoteRequestError(`HTTP_${response.status}`, GENERIC_ERROR_MESSAGE, {
      status: response.status,
    });
  }

  const quote = quoteResponseSchema.safeParse(body);
  if (!quote.success) {
    throw new QuoteRequestError("BAD_RESPONSE", GENERIC_ERROR_MESSAGE, { status: response.status });
  }
  return quote.data;
}
