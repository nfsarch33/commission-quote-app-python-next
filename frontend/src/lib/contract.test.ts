import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, expectTypeOf, it } from "vitest";
import { parse as parseYaml } from "yaml";
import type { components } from "../generated/openapi";
import type { QuoteResponse } from "./api";
import {
  LOAN_AMOUNT_MAX,
  LOAN_AMOUNT_MIN,
  LOAN_TERM_MAX_MONTHS,
  LOAN_TERM_MIN_MONTHS,
  RISK_BANDS,
  type QuoteRequest,
  type RiskBand,
} from "./validation";

type OpenApiSchemas = components["schemas"];

describe("OpenAPI 3.1 contract parity (frontend <-> contracts/openapi.yaml)", () => {
  const specPath = resolve(process.cwd(), "../contracts/openapi.yaml");
  const spec = parseYaml(readFileSync(specPath, "utf8")) as {
    openapi: string;
    paths: Record<string, Record<string, unknown>>;
    components: {
      schemas: Record<
        string,
        {
          enum?: string[];
          required?: string[];
          properties?: Record<string, { minimum?: number; maximum?: number }>;
        }
      >;
    };
  };

  it("declares OpenAPI 3.1.0 with BFF and vendor endpoints", () => {
    expect(spec.openapi).toBe("3.1.0");
    expect(Object.keys(spec.paths)).toEqual(
      expect.arrayContaining(["/api/quotes", "/healthz", "/readyz", "/v1/commission-quotes"]),
    );
  });

  it("keeps frontend validation constants aligned with contracts/openapi.yaml", () => {
    const req = spec.components.schemas.QuoteRequest!;
    const risk = spec.components.schemas.RiskBand!;

    expect(risk.enum).toEqual([...RISK_BANDS]);
    expect(req.properties?.loanAmount?.minimum).toBe(LOAN_AMOUNT_MIN);
    expect(req.properties?.loanAmount?.maximum).toBe(LOAN_AMOUNT_MAX);
    expect(req.properties?.loanTermInMonths?.minimum).toBe(LOAN_TERM_MIN_MONTHS);
    expect(req.properties?.loanTermInMonths?.maximum).toBe(LOAN_TERM_MAX_MONTHS);
  });

  it("matches generated OpenAPI TypeScript types at compile time", () => {
    expectTypeOf<RiskBand>().toEqualTypeOf<OpenApiSchemas["RiskBand"]>();
    expectTypeOf<QuoteRequest>().toEqualTypeOf<OpenApiSchemas["QuoteRequest"]>();
    expectTypeOf<QuoteResponse>().toEqualTypeOf<OpenApiSchemas["QuoteResponse"]>();
  });
});
