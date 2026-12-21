/** Display-only view preference and pure integer-paise helpers for Home. Never stores shop data or permissions. */

export type HomeViewMode = 'simple' | 'pro';

export const HOME_VIEW_STORAGE_KEY = 'dukaan_home_view_v1';

export function readHomeViewMode(): HomeViewMode {
  try {
    return window.localStorage.getItem(HOME_VIEW_STORAGE_KEY) === 'pro' ? 'pro' : 'simple';
  } catch {
    return 'simple';
  }
}

export function writeHomeViewMode(mode: HomeViewMode): void {
  try {
    window.localStorage.setItem(HOME_VIEW_STORAGE_KEY, mode === 'pro' ? 'pro' : 'simple');
  } catch {
    // storage can be blocked
  }
}

/**
 * Average rupees per bill using integer paise with half-up rounding.
 * Returns null when bill count is zero or inputs are missing/non-finite.
 */
export function avgBillAmount(
  sales: number | null | undefined,
  bills: number | null | undefined
): number | null {
  if (sales === null || sales === undefined || bills === null || bills === undefined) return null;
  if (!Number.isFinite(sales) || !Number.isFinite(bills) || bills <= 0) return null;
  const salesPaise = Math.round(sales * 100);
  const sign = salesPaise < 0 ? -1 : 1;
  const avgPaise = Math.floor((Math.abs(salesPaise) * 2 + bills) / (2 * bills));
  return (sign * avgPaise) / 100;
}

export type ComparisonResult =
  | { kind: 'missing' }
  | { kind: 'same' }
  | { kind: 'up'; amount: number }
  | { kind: 'down'; amount: number };

/** Compare today's net sales against same weekday last week using integer paise. */
export function compareToLastWeek(
  sales: number | null | undefined,
  lastWeekSales: number | null | undefined
): ComparisonResult {
  if (
    sales === null ||
    sales === undefined ||
    lastWeekSales === null ||
    lastWeekSales === undefined ||
    !Number.isFinite(sales) ||
    !Number.isFinite(lastWeekSales)
  ) {
    return { kind: 'missing' };
  }
  const diffPaise = Math.round(sales * 100) - Math.round(lastWeekSales * 100);
  if (diffPaise === 0) return { kind: 'same' };
  return diffPaise > 0
    ? { kind: 'up', amount: diffPaise / 100 }
    : { kind: 'down', amount: Math.abs(diffPaise) / 100 };
}

/** Safe percent change between equivalent periods. Returns null when baseline is zero, negative, or missing. */
export function periodDeltaPct(
  current: number | null | undefined,
  previous: number | null | undefined
): number | null {
  if (
    current === null ||
    current === undefined ||
    previous === null ||
    previous === undefined ||
    !Number.isFinite(current) ||
    !Number.isFinite(previous) ||
    previous <= 0
  ) {
    return null;
  }
  const currPaise = Math.round(current * 100);
  const prevPaise = Math.round(previous * 100);
  return Math.round((100 * (currPaise - prevPaise)) / prevPaise);
}

/** Safe CSS bar height percentage (0..100). Zero or negative values render as 0%. */
export function barHeightPct(total: number, maxPositive: number): number {
  if (!Number.isFinite(total) || !Number.isFinite(maxPositive) || total <= 0 || maxPositive <= 0) return 0;
  return Math.min(100, Math.max(0, (100 * total) / maxPositive));
}

/** Sum of a 7-day series using integer paise to avoid floating-point drift. */
export function sumDaysRupees(days: ReadonlyArray<{ total: number }>): number {
  const totalPaise = days.reduce((sum, d) => sum + (Number.isFinite(d.total) ? Math.round(d.total * 100) : 0), 0);
  return totalPaise / 100;
}
