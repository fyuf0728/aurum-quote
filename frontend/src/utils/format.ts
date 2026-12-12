export function formatPrice(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return val.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export function formatVolume(vol: number | null | undefined, market: string): string {
  if (vol === null || vol === undefined || Number.isNaN(vol)) return "—";
  if (market === "CN") {
    const hands = vol / 100;
    if (hands >= 1e8) return `${(hands / 1e8).toFixed(2)} 亿手`;
    if (hands >= 1e4) return `${(hands / 1e4).toFixed(2)} 万手`;
    return `${Math.round(hands)} 手`;
  }
  if (vol >= 1e9) return `${(vol / 1e9).toFixed(2)}B`;
  if (vol >= 1e6) return `${(vol / 1e6).toFixed(2)}M`;
  if (vol >= 1e3) return `${(vol / 1e3).toFixed(1)}K`;
  return String(Math.round(vol));
}

export function formatAmount(
  amount: number | null | undefined,
  currency: string
): string {
  if (amount === null || amount === undefined || Number.isNaN(amount)) return "—";
  if (currency === "CNY" || currency === "HKD") {
    if (amount >= 1e12) return `${(amount / 1e12).toFixed(2)} 万亿`;
    if (amount >= 1e8) return `${(amount / 1e8).toFixed(2)} 亿`;
    if (amount >= 1e4) return `${(amount / 1e4).toFixed(1)} 万`;
    return amount.toFixed(0);
  }
  const prefix = currency === "USD" ? "$" : `${currency} `;
  if (amount >= 1e12) return `${prefix}${(amount / 1e12).toFixed(2)}T`;
  if (amount >= 1e9) return `${prefix}${(amount / 1e9).toFixed(2)}B`;
  if (amount >= 1e6) return `${prefix}${(amount / 1e6).toFixed(2)}M`;
  return `${prefix}${amount.toLocaleString("en-US")}`;
}

export function formatPe(pe: number | null | undefined): string {
  if (pe === null || pe === undefined || Number.isNaN(pe)) return "—";
  return `${pe.toFixed(2)}x`;
}

export function formatIndicator(
  val: number | null | undefined,
  digits = 2
): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return val.toFixed(digits);
}

export function formatBeijingAxisTick(tsSeconds: number, showDate: boolean): string {
  // Format UNIX epoch seconds explicitly in Asia/Shanghai (UTC+8)
  const d = new Date((tsSeconds + 8 * 3600) * 1000);
  const pad = (n: number) => String(n).padStart(2, "0");
  const hhmm = `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
  if (!showDate) return hhmm;
  return `${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())} ${hhmm}`;
}

export function formatChartTime(time: number | string): string {
  if (typeof time === "string") return time;
  return formatBeijingAxisTick(time, true);
}
