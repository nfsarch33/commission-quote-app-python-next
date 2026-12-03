import { z } from "zod";
import type { components } from "../generated/openapi";

export type RiskBand = components["schemas"]["RiskBand"];
export const RISK_BANDS = ["LOW", "MEDIUM", "HIGH"] as const satisfies readonly RiskBand[];

export const LOAN_AMOUNT_MIN = 1_000;
export const LOAN_AMOUNT_MAX = 10_000_000;
export const LOAN_TERM_MIN_MONTHS = 1;
export const LOAN_TERM_MAX_MONTHS = 360;
export const LOAN_AMOUNT_MAX_DECIMAL_PLACES = 2;

// Digits only: rejects hex (0x1F), exponent (1e3), signs, separators and whitespace.
export const DECIMAL_STRING_REGEX = /^\d+(\.\d+)?$/;
export const INTEGER_STRING_REGEX = /^\d+$/;

export function decimalPlaces(value: string): number {
  const dot = value.indexOf(".");
  return dot === -1 ? 0 : value.length - dot - 1;
}

export type QuoteFormValues = {
  loanAmount: string;
  loanTermInMonths: string;
  riskBand: string;
};

export type QuoteRequest = components["schemas"]["QuoteRequest"];

export type FieldErrors = Partial<Record<keyof QuoteFormValues, string>>;

export const quoteFormSchema = z.object({
  loanAmount: z
    .string()
    .min(1, "Enter a loan amount.")
    .regex(DECIMAL_STRING_REGEX, "Use digits only, with at most a decimal point (for example 250000 or 2500.50).")
    .refine(
      (value) => decimalPlaces(value) <= LOAN_AMOUNT_MAX_DECIMAL_PLACES,
      "Use at most 2 decimal places.",
    )
    .refine(
      (value) => {
        const amount = Number(value);
        return Number.isFinite(amount) && amount >= LOAN_AMOUNT_MIN && amount <= LOAN_AMOUNT_MAX;
      },
      "Enter an amount between $1,000 and $10,000,000.",
    ),
  loanTermInMonths: z
    .string()
    .min(1, "Enter a loan term.")
    .regex(INTEGER_STRING_REGEX, "Enter a whole number of months.")
    .refine(
      (value) => Number(value) >= LOAN_TERM_MIN_MONTHS && Number(value) <= LOAN_TERM_MAX_MONTHS,
      "Enter a term between 1 and 360 months.",
    ),
  riskBand: z.enum(RISK_BANDS, { error: "Select a risk band." }),
});

export type ParseQuoteFormResult =
  | { success: true; data: QuoteRequest }
  | { success: false; errors: FieldErrors };

export function parseQuoteForm(values: QuoteFormValues): ParseQuoteFormResult {
  const result = quoteFormSchema.safeParse(values);
  if (result.success) {
    return {
      success: true,
      data: {
        loanAmount: Number(result.data.loanAmount),
        loanTermInMonths: Number(result.data.loanTermInMonths),
        riskBand: result.data.riskBand,
      },
    };
  }

  const errors: FieldErrors = {};
  for (const issue of result.error.issues) {
    const field = issue.path[0];
    if ((field === "loanAmount" || field === "loanTermInMonths" || field === "riskBand") && !errors[field]) {
      errors[field] = issue.message;
    }
  }
  return { success: false, errors };
}
