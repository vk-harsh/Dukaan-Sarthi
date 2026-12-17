/**
 * Phase 17 I1: Unified Indian Number Formatting (Rs 1,23,456 / lakh / crore)
 * Used across UI cards, bills, PDFs, exports, and spoken/direct answers.
 */

export function formatINR(value: number | null | undefined, withDecimals = false): string {
  const num = Number(value ?? 0);
  if (!Number.isFinite(num)) return 'Rs 0';
  const abs = Math.abs(num);
  const formatted = abs.toLocaleString('en-IN', {
    minimumFractionDigits: withDecimals ? 2 : 0,
    maximumFractionDigits: withDecimals ? 2 : 2,
  });
  return `${num < 0 ? '-' : ''}₹${formatted}`;
}

export function formatINRCompact(value: number | null | undefined): string {
  const num = Number(value ?? 0);
  if (!Number.isFinite(num)) return '₹0';
  const abs = Math.abs(num);
  const sign = num < 0 ? '-' : '';
  if (abs >= 1e7) return `${sign}₹${(abs / 1e7).toFixed(2)} Cr`;
  if (abs >= 1e5) return `${sign}₹${(abs / 1e5).toFixed(2)} L`;
  return formatINR(num, false);
}

export function formatIndianCount(value: number | null | undefined): string {
  const num = Number(value ?? 0);
  if (!Number.isFinite(num)) return '0';
  return num.toLocaleString('en-IN');
}
