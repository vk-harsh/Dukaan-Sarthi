// How numbers in reports are written: rupees with at most two decimals, shares as %, quantities to three places.
// Run: node e2e/check_money.mjs
import assert from 'node:assert/strict';
import { rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { build } from 'esbuild';

const out = join(tmpdir(), `dukaan-kit-${process.pid}.cjs`);
await build({ entryPoints: ['src/ui/kit.tsx'], bundle: true, platform: 'node', format: 'cjs', outfile: out, logLevel: 'error' });
const { rupees, showValue } = (await import(pathToFileURL(out).href)).default;

const cases = [
  [rupees, 1.8599999999999994, '₹1.86'], [rupees, 1.7999999999999972, '₹1.80'], [rupees, 1.005, '₹1.01'], [rupees, 0, '₹0'],
  [rupees, -0.001, '₹0'], [rupees, -12.5, '-₹12.50'], [rupees, 1.9999999999, '₹2'], [rupees, 12345678.9, '₹1,23,45,678.90'],
  [rupees, null, '—'], [rupees, undefined, '—'], [rupees, NaN, '—'], [rupees, Infinity, '—'],
  ...[
    ['total_profit', 1.4700000000000006, '₹1.47'], ['profit_amount', '1.8599999999999994', '₹1.86'], ['profit_amount', -3.3000000000000003, '-₹3.30'],
    ['avg_bill_value', 250, '₹250'], ['stock_value', 1200.5, '₹1,200.50'], ['total_gst', 0, '₹0'], ['paid_amount', 9.999, '₹10'],
    ['margin_pct', 12.345678, '12.35%'], ['avg_margin', 8.100000000000001, '8.1%'], ['gst_rate', 18, '18%'],
    ['total_units', 12.299999999999999, '12.3'], ['units_sold', 1200, '1200'], ['current_stock', 0.30000000000000004, '0.3'], ['total_bills', 7, '7'],
    ['range_80', [1.2000000000000002, 3], '1.2 – 3'], ['product_name', 'Atta 5kg', 'Atta 5kg'], ['invoice_no', '2026-27/0001', '2026-27/0001'],
    ['mobile', '9876543210', '9876543210'], ['total_profit', null, '—'], ['total_sales', '', '—'],
  ].map(([col, value, want]) => [(v) => showValue(col, v), value, want]),
];
for (const [show, value, want] of cases) assert.equal(show(value), want, String(value));
await rm(out);
console.log(`check_money: ${cases.length} values written as expected`);
