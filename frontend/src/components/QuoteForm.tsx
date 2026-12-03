"use client";

import { useRef, useState, type FormEvent } from "react";
import {
  parseQuoteForm,
  type FieldErrors,
  type QuoteFormValues,
  type QuoteRequest,
} from "@/lib/validation";

export type QuoteFormProps = {
  onSubmit: (request: QuoteRequest) => void;
  submitting: boolean;
};

const INITIAL_VALUES: QuoteFormValues = { loanAmount: "", loanTermInMonths: "", riskBand: "" };
const FIELD_ORDER: Array<keyof QuoteFormValues> = ["loanAmount", "loanTermInMonths", "riskBand"];

export function QuoteForm({ onSubmit, submitting }: QuoteFormProps) {
  const [values, setValues] = useState<QuoteFormValues>(INITIAL_VALUES);
  const [touched, setTouched] = useState<Partial<Record<keyof QuoteFormValues, boolean>>>({});
  const [submitAttempted, setSubmitAttempted] = useState(false);
  const [errors, setErrors] = useState<FieldErrors>({});

  const amountRef = useRef<HTMLInputElement>(null);
  const termRef = useRef<HTMLInputElement>(null);
  const bandRef = useRef<HTMLSelectElement>(null);
  const fieldRefs = {
    loanAmount: amountRef,
    loanTermInMonths: termRef,
    riskBand: bandRef,
  };

  function validate(nextValues: QuoteFormValues): void {
    const result = parseQuoteForm(nextValues);
    setErrors(result.success ? {} : result.errors);
  }

  function handleChange(field: keyof QuoteFormValues, value: string): void {
    const nextValues = { ...values, [field]: value };
    setValues(nextValues);
    // Live revalidation only while a message is already showing, so
    // typing does not shout at the user for fields they have not reached.
    if (errors[field] !== undefined) {
      validate(nextValues);
    }
  }

  function handleBlur(field: keyof QuoteFormValues): void {
    setTouched((previous) => ({ ...previous, [field]: true }));
    validate(values);
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    setSubmitAttempted(true);
    const result = parseQuoteForm(values);
    if (!result.success) {
      setErrors(result.errors);
      for (const field of FIELD_ORDER) {
        if (result.errors[field] !== undefined) {
          fieldRefs[field].current?.focus();
          break;
        }
      }
      return;
    }
    onSubmit(result.data);
  }

  function errorFor(field: keyof QuoteFormValues): string | undefined {
    return submitAttempted || touched[field] ? errors[field] : undefined;
  }

  function fieldState(field: keyof QuoteFormValues): {
    invalid: boolean;
    describedBy: string | undefined;
  } {
    const message = errorFor(field);
    return {
      invalid: message !== undefined,
      describedBy: message !== undefined ? `${field}-error` : undefined,
    };
  }

  return (
    <form className="quote-form" onSubmit={handleSubmit} noValidate aria-busy={submitting}>
      <div className="field">
        <label htmlFor="loanAmount">Loan amount (AUD)</label>
        <input
          id="loanAmount"
          name="loanAmount"
          type="text"
          inputMode="decimal"
          autoComplete="off"
          required
          value={values.loanAmount}
          onChange={(event) => handleChange("loanAmount", event.target.value)}
          onBlur={() => handleBlur("loanAmount")}
          aria-invalid={fieldState("loanAmount").invalid || undefined}
          aria-describedby={fieldState("loanAmount").describedBy}
          ref={amountRef}
        />
        {errorFor("loanAmount") ? (
          <p className="field__error" id="loanAmount-error">
            {errorFor("loanAmount")}
          </p>
        ) : null}
      </div>

      <div className="field">
        <label htmlFor="loanTermInMonths">Loan term (months)</label>
        <input
          id="loanTermInMonths"
          name="loanTermInMonths"
          type="text"
          inputMode="numeric"
          autoComplete="off"
          required
          value={values.loanTermInMonths}
          onChange={(event) => handleChange("loanTermInMonths", event.target.value)}
          onBlur={() => handleBlur("loanTermInMonths")}
          aria-invalid={fieldState("loanTermInMonths").invalid || undefined}
          aria-describedby={fieldState("loanTermInMonths").describedBy}
          ref={termRef}
        />
        {errorFor("loanTermInMonths") ? (
          <p className="field__error" id="loanTermInMonths-error">
            {errorFor("loanTermInMonths")}
          </p>
        ) : null}
      </div>

      <div className="field">
        <label htmlFor="riskBand">Risk band</label>
        <select
          id="riskBand"
          name="riskBand"
          required
          value={values.riskBand}
          onChange={(event) => handleChange("riskBand", event.target.value)}
          onBlur={() => handleBlur("riskBand")}
          aria-invalid={fieldState("riskBand").invalid || undefined}
          aria-describedby={fieldState("riskBand").describedBy}
          ref={bandRef}
        >
          <option value="">Select a risk band</option>
          <option value="LOW">Low</option>
          <option value="MEDIUM">Medium</option>
          <option value="HIGH">High</option>
        </select>
        {errorFor("riskBand") ? (
          <p className="field__error" id="riskBand-error">
            {errorFor("riskBand")}
          </p>
        ) : null}
      </div>

      <button type="submit" className="button" disabled={submitting} aria-busy={submitting}>
        Get quote
      </button>
    </form>
  );
}
