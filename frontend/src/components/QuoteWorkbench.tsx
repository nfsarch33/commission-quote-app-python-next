"use client";

import { useState } from "react";
import { fetchQuote, QuoteRequestError, type QuoteResponse } from "@/lib/api";
import type { QuoteRequest } from "@/lib/validation";
import { ErrorBanner } from "./ErrorBanner";
import { QuoteForm } from "./QuoteForm";
import { QuoteResult } from "./QuoteResult";

type WorkbenchState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "success"; quote: QuoteResponse; request: QuoteRequest }
  | { status: "error"; message: string; requestId?: string; request: QuoteRequest };

export function QuoteWorkbench() {
  const [state, setState] = useState<WorkbenchState>({ status: "idle" });

  async function runQuote(request: QuoteRequest): Promise<void> {
    setState({ status: "loading" });
    try {
      const quote = await fetchQuote(request);
      setState({ status: "success", quote, request });
    } catch (cause) {
      if (cause instanceof QuoteRequestError) {
        setState({
          status: "error",
          message: cause.message,
          requestId: cause.requestId,
          request,
        });
      } else {
        setState({
          status: "error",
          message: "Something went wrong while getting your quote. Please try again.",
          request,
        });
      }
    }
  }

  return (
    <div className="workbench">
      {state.status === "success" ? (
        <div role="status">
          <QuoteResult quote={state.quote} riskBand={state.request.riskBand} />
        </div>
      ) : null}
      {state.status === "error" ? (
        <ErrorBanner
          message={state.message}
          requestId={state.requestId}
          onRetry={() => void runQuote(state.request)}
        />
      ) : null}
      <QuoteForm onSubmit={(request) => void runQuote(request)} submitting={state.status === "loading"} />
    </div>
  );
}
