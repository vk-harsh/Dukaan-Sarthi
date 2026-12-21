import type { BillDraftItem, CatalogItem } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { pick, rupees } from '../../ui/kit';
import type { MoneyLine } from './money';

/** Numbers stay as typed text, so "0." on the way to "0.25" is never lost. */
export interface CartLine {
  id: number;
  product_id: number | null;
  product_name: string;
  unit: string;
  mrp: number | null;
  stock: number | null;
  gst_rate: number;
  quantity: string;
  rate: string;
  discount: string;
  attributes: Record<string, unknown>;
}

export type LooseLine = Pick<CartLine, 'product_name' | 'quantity' | 'rate' | 'gst_rate'>;

export const num = (text: string): number => Number(text) || 0;
const asText = (value: number) => (value ? String(value) : '');
const round3 = (value: number) => Math.round(value * 1000) / 1000;

/** The text if it can be the start of a number with at most `places` decimals, otherwise null. */
export function decimalText(text: string, places: number): string | null {
  const plain = text.replace(/,/g, '');
  return new RegExp(`^\\d{0,7}(\\.\\d{0,${places}})?$`).test(plain) ? plain : null;
}

export const toMoneyLine = (line: CartLine): MoneyLine => ({
  quantity: num(line.quantity),
  unit_price: num(line.rate),
  gst_rate: line.gst_rate,
  discount_pct: num(line.discount),
});

export const stepQuantity = (line: CartLine, by: number) => String(round3(num(line.quantity) + by));

const append = (lines: CartLine[], line: Omit<CartLine, 'id'>): CartLine[] => [
  ...lines,
  { ...line, id: Math.max(0, ...lines.map((l) => l.id)) + 1 },
];

export function addProduct(lines: CartLine[], p: CatalogItem, quantity: number): CartLine[] {
  // A line that already has its own IMEI stays alone; the next phone gets a new line.
  const same = lines.find(
    (l) =>
      l.product_id === p.product_id && l.product_name === p.product_name && !Object.values(l.attributes).some(Boolean)
  );
  if (same) return lines.map((l) => (l === same ? { ...l, quantity: stepQuantity(l, quantity) } : l));
  return append(lines, {
    product_id: p.product_id,
    product_name: p.product_name,
    unit: p.unit,
    mrp: p.mrp,
    stock: p.stock,
    gst_rate: p.gst_rate,
    quantity: String(quantity),
    rate: asText(p.unit_price),
    discount: '',
    attributes: {},
  });
}

export const addLoose = (lines: CartLine[], item: LooseLine): CartLine[] =>
  append(lines, { ...item, product_id: null, unit: '', mrp: null, stock: null, discount: '', attributes: {} });

export function linesFromDraft(items: BillDraftItem[], catalog: CatalogItem[]): CartLine[] {
  return items.map((it, i) => ({
    id: i + 1,
    product_id: it.product_id,
    product_name: it.product_name,
    unit: catalog.find((c) => c.product_name === it.product_name)?.unit ?? '',
    mrp: it.mrp,
    stock: it.available_stock,
    gst_rate: it.gst_rate,
    quantity: asText(round3(it.quantity)),
    rate: asText(it.unit_price),
    discount: asText(it.discount_pct),
    attributes: {},
  }));
}

/** Add spoken items to the bill as it stands. What the cashier already typed is never replaced. */
export function mergeDraft(lines: CartLine[], items: BillDraftItem[], catalog: CatalogItem[]): CartLine[] {
  return linesFromDraft(items, catalog).reduce((bill, { id: _id, ...line }) => {
    const same = bill.find(
      (l) => l.product_id !== null && l.product_id === line.product_id && !Object.values(l.attributes).some(Boolean)
    );
    return same
      ? bill.map((l) => (l === same ? { ...l, quantity: stepQuantity(l, num(line.quantity)) } : l))
      : append(bill, line);
  }, lines);
}

const serialOf = (line: CartLine) => String(line.attributes.imei ?? '').replace(/[\s-]/g, '').toUpperCase();

/** A 15-digit IMEI ends in a Luhn check digit. Other serial numbers have no rule to check. */
function imeiLooksWrong(serial: string): boolean {
  if (!/^\d{15}$/.test(serial)) return false;
  const sum = [...serial].reduce((acc, digit, i) => {
    const n = Number(digit) * (i % 2 ? 2 : 1);
    return acc + (n > 9 ? n - 9 : n);
  }, 0);
  return sum % 10 !== 0;
}

/** Why this line cannot be saved yet, or null. */
export function lineProblem(line: CartLine, lines: CartLine[], gstInclusive: boolean, lang: UILanguage): string | null {
  if (num(line.quantity) <= 0) return pick(lang, 'Kitna dena hai, likhein.', 'कितना देना है, लिखें।', 'Enter a quantity.');
  if (num(line.rate) <= 0) return pick(lang, 'Rate bharein.', 'रेट भरें।', 'Enter a price.');
  if (line.mrp !== null && num(line.rate) > line.mrp) {
    return pick(lang, `Rate MRP ${rupees(line.mrp)} se zyada hai.`, `रेट MRP ${rupees(line.mrp)} से ज़्यादा है।`, `Price exceeds MRP ${rupees(line.mrp)}.`);
  }
  // MRP includes all taxes. The server refuses the same thing.
  const withGst = num(line.rate) * (1 - num(line.discount) / 100) * (1 + line.gst_rate / 100);
  if (!gstInclusive && line.mrp !== null && withGst > line.mrp + 0.01) {
    return pick(
      lang,
      `GST jodkar ${rupees(withGst)} hota hai, MRP ${rupees(line.mrp)} se zyada.`,
      `GST जोड़कर ${rupees(withGst)} होता है, MRP ${rupees(line.mrp)} से ज़्यादा।`,
      `With GST this is ${rupees(withGst)}, above MRP ${rupees(line.mrp)}.`
    );
  }
  if (num(line.discount) > 100) return pick(lang, 'Chhoot 100% se zyada hai.', 'छूट 100% से ज़्यादा है।', 'Discount cannot exceed 100%.');
  const serial = serialOf(line);
  if (serial && lines.some((l) => l.id !== line.id && serialOf(l) === serial)) {
    return pick(lang, 'Yeh IMEI isi bill mein do baar hai.', 'यह IMEI इसी बिल में दो बार है।', 'This IMEI appears twice on this bill.');
  }
  return null;
}

/** Worth a second look, but never stops the bill. */
export function lineWarnings(line: CartLine, lang: UILanguage): string[] {
  const out: string[] = [];
  const serial = serialOf(line);
  if (imeiLooksWrong(serial)) {
    out.push(pick(lang, 'IMEI sahi nahi lag raha. Ek baar milaayein.', 'IMEI सही नहीं लग रहा। एक बार मिलाएँ।', 'IMEI looks invalid. Please double-check.'));
  }
  if (serial && num(line.quantity) > 1) {
    out.push(
      pick(
        lang,
        'Ek IMEI ek hi piece ka hota hai. Doosra piece alag se jodein.',
        'एक IMEI एक ही पीस का होता है। दूसरा पीस अलग से जोड़ें।',
        'One IMEI belongs to one unit. Add the second unit separately.'
      )
    );
  }
  if (line.stock !== null && num(line.quantity) > line.stock) {
    out.push(pick(lang, `Stock mein ${line.stock} hi likha hai.`, `स्टॉक में ${line.stock} ही लिखा है।`, `Only ${line.stock} recorded in stock.`));
  }
  return out;
}
