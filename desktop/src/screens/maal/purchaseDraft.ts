import type { Product } from '../../api/contract';
import { isPositive, nameKey, newKey, parseNumber } from './format';

export interface Line {
  id: string;
  name: string;
  quantity: string;
  cost: string;
  gst: string | null; // null = not touched, so the product's own rate is used
  price: string; // new selling price
  barcode: string; // scanned but not in the list yet
}

export interface PurchaseDraft {
  key: string; // idempotency key: one per form, kept on every retry
  supplier: string;
  billNo: string;
  lines: Line[];
  gstIncluded: boolean;
  pay: 'none' | 'part' | 'full';
  paid: string;
  mode: 'cash' | 'upi' | 'bank';
}

export type Cell = 'name' | 'quantity' | 'cost' | 'gst' | 'price';

export const newLine = (name = ''): Line => ({ id: newKey('line'), name, quantity: '', cost: '', gst: null, price: '', barcode: '' });

export const newPurchase = (names: string[] = []): PurchaseDraft => ({
  key: newKey('purchase'),
  supplier: '',
  billNo: '',
  lines: names.length ? names.map(newLine) : [newLine()],
  gstIncluded: false,
  pay: 'none',
  paid: '',
  mode: 'cash',
});

export const isBlank = (line: Line): boolean => !line.name.trim() && !line.quantity && !line.cost;
export const isUntouched = (draft: PurchaseDraft): boolean => !draft.supplier && !draft.billNo && draft.lines.every(isBlank);
/** Product names alone may have been filled in by another screen, so they are not worth restoring. */
const isWorthKeeping = (draft: PurchaseDraft): boolean =>
  Boolean(draft.supplier || draft.billNo) || draft.lines.some((l) => l.quantity || l.cost);

const STORE = 'maal.purchase.v1';

/** A half-typed bill survives a tab change, a restart or a power cut. */
export function loadPurchase(): PurchaseDraft | null {
  try {
    const saved = window.localStorage.getItem(STORE);
    return saved ? (JSON.parse(saved) as PurchaseDraft) : null;
  } catch {
    return null; // storage blocked or damaged
  }
}

export function storePurchase(draft: PurchaseDraft): void {
  try {
    if (isWorthKeeping(draft)) window.localStorage.setItem(STORE, JSON.stringify(draft));
    else window.localStorage.removeItem(STORE);
  } catch {
    // Without storage the form still works; it is only not remembered.
  }
}

const toPaise = (rupees: number): number => Math.round(Number((rupees * 100).toFixed(4)));

/** Line total in paise, rounded exactly like compute_invoice_line_paise on the server. */
export function lineTotalPaise(cost: number, quantity: number, gstRate: number, gstIncluded: boolean): number {
  const gross = Math.round((toPaise(cost) * Math.round(quantity * 1000)) / 1000);
  return gstIncluded ? gross : gross + Math.round((gross * Math.round(gstRate * 1000)) / 100000);
}

export interface CheckedLine {
  line: Line;
  product?: Product;
  quantity: number;
  cost: number;
  gstRate: number;
  totalPaise: number;
  price: number | null; // selling price after this purchase; null = not known
  lossMaking: boolean;
  wrong: Cell | null; // first field that stops the save
}

export function checkLine(line: Line, products: Map<string, Product>, gstIncluded: boolean): CheckedLine {
  const product = products.get(nameKey(line.name));
  const quantity = parseNumber(line.quantity);
  const cost = parseNumber(line.cost);
  const gstRate = line.gst === null ? (product?.gst_rate ?? 0) : (parseNumber(line.gst) ?? 0);
  const typedPrice = parseNumber(line.price);
  const price = typedPrice ?? product?.unit_price ?? null;

  const costOk = cost !== null && Number.isFinite(cost) && cost >= 0;
  const gstOk = gstRate >= 0 && gstRate <= 100;
  let wrong: Cell | null = null;
  if (!line.name.trim()) wrong = 'name';
  else if (!isPositive(quantity)) wrong = 'quantity';
  else if (!costOk) wrong = 'cost';
  else if (!gstOk) wrong = 'gst';
  else if (typedPrice !== null ? !isPositive(typedPrice) : !product) wrong = 'price';

  const unitCost = costOk && gstOk ? lineTotalPaise(cost, 1, gstRate, gstIncluded) / 100 : 0;
  return {
    line,
    product,
    quantity: quantity ?? 0,
    cost: cost ?? 0,
    gstRate,
    totalPaise: isPositive(quantity) && costOk && gstOk ? lineTotalPaise(cost, quantity, gstRate, gstIncluded) : 0,
    price,
    lossMaking: unitCost > 0 && price !== null && Number.isFinite(price) && unitCost >= price,
    wrong,
  };
}

export const purchaseItem = (c: CheckedLine) => ({
  product_id: c.product?.id,
  product_name: c.line.name.trim(),
  quantity: c.quantity,
  unit_cost: c.cost,
  gst_rate: c.gstRate,
  unit_price: parseNumber(c.line.price) ?? undefined,
  barcode: c.line.barcode || undefined,
});

/** Products for what was typed or scanned: exact code or name first, then names starting with it, then the rest. */
export function findProducts(products: Product[], typed: string, limit = 6): Product[] {
  const q = nameKey(typed);
  if (!q) return [];
  const rank = (p: Product): number => {
    const name = p.product_name.toLowerCase();
    if (name === q || p.barcode?.toLowerCase() === q || p.sku.toLowerCase() === q) return 0;
    if (name.startsWith(q)) return 1;
    return name.includes(q) ? 2 : 3;
  };
  return products
    .map((p) => ({ p, r: rank(p) }))
    .filter(({ r }) => r < 3)
    .sort((a, b) => a.r - b.r)
    .slice(0, limit)
    .map(({ p }) => p);
}
