export function formatExactMoney(value, currency = "INR") {
  if (value == null || !Number.isFinite(Number(value))) return "Not available";
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency,
    maximumFractionDigits: 0,
  }).format(Number(value));
}

export function formatApproximateMoney(value, currency = "INR") {
  if (value == null || !Number.isFinite(Number(value))) return "Not available";
  return `Approx. ${formatExactMoney(value, currency)}`;
}
