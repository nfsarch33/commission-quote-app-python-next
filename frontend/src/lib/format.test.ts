import { describe, expect, it } from "vitest";
import { formatAud, formatCommissionRate } from "./format";

describe("formatAud", () => {
  it("formats amounts in AUD with two decimal places", () => {
    expect(formatAud(1234.5)).toBe("$1,234.50");
    expect(formatAud(1234)).toBe("$1,234.00");
    expect(formatAud(10_000_000)).toBe("$10,000,000.00");
    expect(formatAud(0.05)).toBe("$0.05");
  });
});

describe("formatCommissionRate", () => {
  it("renders the decimal fraction as a two-decimal percentage", () => {
    expect(formatCommissionRate(0.0065)).toBe("0.65%");
    expect(formatCommissionRate(0.005)).toBe("0.50%");
    expect(formatCommissionRate(0.008)).toBe("0.80%");
  });
});
