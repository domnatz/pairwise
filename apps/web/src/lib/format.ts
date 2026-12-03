export function label(text: string) {
  return text
    .replaceAll("_", " ")
    .replace(/^./, (letter) => letter.toUpperCase());
}

export function money(amount: string | null | undefined, currency?: string) {
  if (amount == null) return "—";
  const [integer, fraction = ""] = amount.split(".");
  const formatted =
    integer.replace(/\B(?=(\d{3})+(?!\d))/g, ",") +
    "." +
    fraction.padEnd(2, "0");
  return [currency, formatted].filter(Boolean).join(" ");
}

export function stamp(value: string | null) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "UTC",
    timeZoneName: "short",
  }).format(new Date(value));
}

export function coverage(value?: number | null) {
  return value == null
    ? "N/A"
    : new Intl.NumberFormat("en", {
        style: "percent",
        maximumFractionDigits: 1,
      }).format(value);
}

export const exceptionLabels: Record<string, string> = {
  missing_counterpart: "Missing counterpart",
  suspected_duplicate: "Suspected duplicate",
  amount_mismatch: "Amount mismatch",
  ambiguous_candidate: "Ambiguous match",
};
