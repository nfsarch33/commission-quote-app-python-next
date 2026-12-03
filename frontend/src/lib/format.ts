const audFormatter = new Intl.NumberFormat("en-AU", {
  style: "currency",
  currency: "AUD",
});

const commissionRateFormatter = new Intl.NumberFormat("en-AU", {
  style: "percent",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export function formatAud(value: number): string {
  return audFormatter.format(value);
}

export function formatCommissionRate(rate: number): string {
  return commissionRateFormatter.format(rate);
}
