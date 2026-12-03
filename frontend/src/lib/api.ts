import type { components } from "../generated/openapi";
import type { QuoteRequest } from "./validation";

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

export async function fetchQuote(_request: QuoteRequest): Promise<QuoteResponse> {
  throw new QuoteRequestError("NOT_IMPLEMENTED", "Quote API stub not yet implemented");
}
