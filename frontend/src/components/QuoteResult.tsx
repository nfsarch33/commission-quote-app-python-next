import type { QuoteResponse } from "@/lib/api";
import type { RiskBand } from "@/lib/validation";

export type QuoteResultProps = {
  quote: QuoteResponse;
  riskBand: RiskBand;
};

export function QuoteResult(_props: QuoteResultProps) {
  return <section />;
}
