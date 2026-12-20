// The same rounding as compute_invoice_line_paise in backend/bi_engine/money.py, so the screen never differs from the
// saved bill. BigInt because the halves must be exact. e2e/billing_e2e.mjs compares both on random lines.
import type { PaymentMode } from '../../api/contract';

export interface MoneyLine {
  quantity: number;
  unit_price: number;
  gst_rate: number;
  discount_pct: number;
}

/** All in paise. */
export interface Totals {
  taxable: number;
  gst: number;
  cgst: number;
  sgst: number;
  total: number;
}

const milli = (value: number) => BigInt(Math.round(value * 1000));
const divideHalfUp = (n: bigint, d: bigint) => (2n * n + d) / (2n * d);

/** Quantity, price, GST and discount may have up to 3 decimals. */
export function lineTotals(line: MoneyLine, gstInclusive: boolean): Totals {
  const rate = milli(line.gst_rate);
  const discount = milli(Math.min(line.discount_pct, 100));
  const gross = milli(line.unit_price) * milli(line.quantity) * (100_000n - discount) * 100n;
  const scale = 100_000_000_000n;
  let taxable: bigint;
  let gst: bigint;
  if (gstInclusive) {
    taxable = divideHalfUp(gross * 100_000n, scale * (100_000n + rate));
    gst = divideHalfUp(gross, scale) - taxable;
  } else {
    taxable = divideHalfUp(gross, scale);
    gst = divideHalfUp(taxable * rate, 100_000n);
  }
  const cgst = gst / 2n;
  return {
    taxable: Number(taxable),
    gst: Number(gst),
    cgst: Number(cgst),
    sgst: Number(gst - cgst),
    total: Number(taxable + gst),
  };
}

export function billTotals(lines: MoneyLine[], gstInclusive: boolean): Totals {
  const sum: Totals = { taxable: 0, gst: 0, cgst: 0, sgst: 0, total: 0 };
  for (const line of lines) {
    const t = lineTotals(line, gstInclusive);
    for (const key of Object.keys(sum) as Array<keyof Totals>) sum[key] += t[key];
  }
  return sum;
}

/** What happens to the money the customer hands over now. Blank means the full amount, or nothing for udhaar. */
export function settle(totalPaise: number, mode: PaymentMode, given: string) {
  const handed = given === '' ? (mode === 'udhaar' ? 0 : totalPaise) : Math.round((Number(given) || 0) * 100);
  const paid = Math.min(handed, totalPaise);
  return { paid, due: totalPaise - paid, extra: handed - paid };
}
