"use client";

import type { QuoteRequest } from "@/lib/validation";

export type QuoteFormProps = {
  onSubmit: (request: QuoteRequest) => void;
  submitting: boolean;
};

export function QuoteForm(_props: QuoteFormProps) {
  return <form aria-label="Commission quote form stub" />;
}
