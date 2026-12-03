import type { QuoteResponse } from "@/lib/api";
import { formatAud, formatCommissionRate } from "@/lib/format";
import type { RiskBand } from "@/lib/validation";

const RISK_BAND_LABELS: Record<RiskBand, string> = {
  LOW: "Low risk",
  MEDIUM: "Medium risk",
  HIGH: "High risk",
};

export type QuoteResultProps = {
  quote: QuoteResponse;
  riskBand: RiskBand;
};

export function QuoteResult({ quote, riskBand }: QuoteResultProps) {
  return (
    <section aria-labelledby="quote-result-heading" className="quote-result">
      <h2 id="quote-result-heading">Your quote</h2>
      <dl className="quote-result__details">
        <div className="quote-result__row">
          <dt>Quote ID</dt>
          <dd>
            <code>{quote.quoteId}</code>
          </dd>
        </div>
        <div className="quote-result__row">
          <dt>Commission rate</dt>
          <dd>{formatCommissionRate(quote.commissionRate)}</dd>
        </div>
        <div className="quote-result__row">
          <dt>Total commission</dt>
          <dd className="quote-result__total">{formatAud(quote.totalCommission)}</dd>
        </div>
        <div className="quote-result__row">
          <dt>Risk band</dt>
          <dd>{RISK_BAND_LABELS[riskBand]}</dd>
        </div>
      </dl>
    </section>
  );
}
