import { describe, expect, it } from "vitest";
import {
  DECIMAL_STRING_REGEX,
  RISK_BANDS,
  decimalPlaces,
  parseQuoteForm,
  quoteFormSchema,
} from "./validation";

describe("DECIMAL_STRING_REGEX", () => {
  it.each(["1000", "1000.5", "1000.55", "0", "007"])(
    "accepts plain decimal %s",
    (value) => {
      expect(DECIMAL_STRING_REGEX.test(value)).toBe(true);
    },
  );

  it.each(["0x1F", "1e3", "1E3", "1.", ".5", "-1000", "+1000", "1 000", "1,000", "", " 1000", "1000 "])(
    "rejects smuggled formats %s",
    (value) => {
      expect(DECIMAL_STRING_REGEX.test(value)).toBe(false);
    },
  );
});

describe("decimalPlaces", () => {
  it("counts fractional digits", () => {
    expect(decimalPlaces("1000")).toBe(0);
    expect(decimalPlaces("1000.5")).toBe(1);
    expect(decimalPlaces("1000.55")).toBe(2);
    expect(decimalPlaces("1000.555")).toBe(3);
  });
});

describe("quoteFormSchema", () => {
  it("accepts valid values", () => {
    const result = quoteFormSchema.safeParse({
      loanAmount: "2500.50",
      loanTermInMonths: "60",
      riskBand: "MEDIUM",
    });
    expect(result.success).toBe(true);
  });

  it("accepts the exact bounds", () => {
    expect(
      quoteFormSchema.safeParse({ loanAmount: "1000", loanTermInMonths: "1", riskBand: "LOW" })
        .success,
    ).toBe(true);
    expect(
      quoteFormSchema.safeParse({
        loanAmount: "10000000",
        loanTermInMonths: "360",
        riskBand: "HIGH",
      }).success,
    ).toBe(true);
  });

  it.each(["999", "999.99", "10000000.01", "10000001"])(
    "rejects out-of-range loan amount %s",
    (loanAmount) => {
      const result = quoteFormSchema.safeParse({
        loanAmount,
        loanTermInMonths: "12",
        riskBand: "LOW",
      });
      expect(result.success).toBe(false);
      if (!result.success) {
        const messages = result.error.issues.map((issue) => issue.message);
        expect(messages).toContain("Enter an amount between $1,000 and $10,000,000.");
      }
    },
  );

  it("rejects more than 2 decimal places", () => {
    const result = quoteFormSchema.safeParse({
      loanAmount: "1000.123",
      loanTermInMonths: "12",
      riskBand: "LOW",
    });
    expect(result.success).toBe(false);
    if (!result.success) {
      expect(result.error.issues.map((issue) => issue.message)).toContain(
        "Use at most 2 decimal places.",
      );
    }
  });

  it.each(["0x1F", "1e3", "12.", ".5", "-1000", "abc", "", " 1000"])(
    "rejects malformed loan amount %s",
    (loanAmount) => {
      const result = quoteFormSchema.safeParse({
        loanAmount,
        loanTermInMonths: "12",
        riskBand: "LOW",
      });
      expect(result.success).toBe(false);
    },
  );

  it.each(["0", "361", "12.5", "abc", "", "-12"])(
    "rejects invalid loan term %s",
    (loanTermInMonths) => {
      const result = quoteFormSchema.safeParse({
        loanAmount: "5000",
        loanTermInMonths,
        riskBand: "LOW",
      });
      expect(result.success).toBe(false);
    },
  );

  it("reports the term range message for out-of-range terms", () => {
    const result = quoteFormSchema.safeParse({
      loanAmount: "5000",
      loanTermInMonths: "361",
      riskBand: "LOW",
    });
    expect(result.success).toBe(false);
    if (!result.success) {
      expect(result.error.issues.map((issue) => issue.message)).toContain(
        "Enter a term between 1 and 360 months.",
      );
    }
  });

  it.each(["low", "URGENT", "", "LOW "])("rejects unknown risk band %s", (riskBand) => {
    const result = quoteFormSchema.safeParse({
      loanAmount: "5000",
      loanTermInMonths: "12",
      riskBand,
    });
    expect(result.success).toBe(false);
  });

  it("accepts every documented risk band", () => {
    expect(RISK_BANDS).toEqual(["LOW", "MEDIUM", "HIGH"]);
    for (const riskBand of RISK_BANDS) {
      const result = quoteFormSchema.safeParse({
        loanAmount: "5000",
        loanTermInMonths: "12",
        riskBand,
      });
      expect(result.success).toBe(true);
    }
  });
});

describe("parseQuoteForm", () => {
  it("converts valid strings into a typed quote request", () => {
    const result = parseQuoteForm({
      loanAmount: "2500.5",
      loanTermInMonths: "60",
      riskBand: "HIGH",
    });
    expect(result).toEqual({
      success: true,
      data: { loanAmount: 2500.5, loanTermInMonths: 60, riskBand: "HIGH" },
    });
  });

  it("maps the first issue of each field to a readable error", () => {
    const result = parseQuoteForm({
      loanAmount: "1e3",
      loanTermInMonths: "361",
      riskBand: "",
    });
    expect(result.success).toBe(false);
    if (!result.success) {
      expect(result.errors).toEqual({
        loanAmount:
          "Use digits only, with at most a decimal point (for example 250000 or 2500.50).",
        loanTermInMonths: "Enter a term between 1 and 360 months.",
        riskBand: "Select a risk band.",
      });
    }
  });

  it("reports only the fields that failed", () => {
    const result = parseQuoteForm({
      loanAmount: "5000",
      loanTermInMonths: "12.5",
      riskBand: "LOW",
    });
    expect(result.success).toBe(false);
    if (!result.success) {
      expect(result.errors).toEqual({ loanTermInMonths: "Enter a whole number of months." });
    }
  });
});
