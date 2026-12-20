import type { Product } from '../../api/contract';
import { parseNumber } from './format';

/** The product form as typed. Everything is text until it is saved. */
export interface ProductDraft {
  product_name: string;
  unit_price: string;
  cost_price: string;
  mrp: string;
  opening_stock: string;
  barcode: string;
  category: string;
  unit: string;
  gst_rate: string;
  reorder_level: string;
  sku: string;
  hsn: string;
  track_stock: boolean;
  attributes: Record<string, unknown>;
}

const NUMBER_FIELDS = ['unit_price', 'cost_price', 'mrp', 'opening_stock', 'gst_rate', 'reorder_level'] as const;
export type NumberField = (typeof NUMBER_FIELDS)[number];

const text = (value: number | null | undefined): string => (value === null || value === undefined ? '' : String(value));

export const emptyDraft = (): ProductDraft => ({
  product_name: '',
  unit_price: '',
  cost_price: '',
  mrp: '',
  opening_stock: '',
  barcode: '',
  category: '',
  unit: 'pcs',
  gst_rate: '',
  reorder_level: '',
  sku: '',
  hsn: '',
  track_stock: true,
  attributes: {},
});

export const draftOf = (p: Product): ProductDraft => ({
  product_name: p.product_name,
  unit_price: text(p.unit_price),
  cost_price: text(p.cost_price),
  mrp: text(p.mrp),
  opening_stock: '',
  barcode: p.barcode ?? '',
  category: p.category,
  unit: p.unit,
  gst_rate: text(p.gst_rate),
  reorder_level: text(p.reorder_level),
  sku: p.sku,
  hsn: p.hsn,
  track_stock: p.track_stock,
  attributes: p.attributes,
});

export type DraftProblem = 'name' | 'price' | 'number' | 'mrp';

export function problemIn(draft: ProductDraft): DraftProblem | null {
  if (!draft.product_name.trim()) return 'name';
  if (parseNumber(draft.unit_price) === null) return 'price';
  const numbers = NUMBER_FIELDS.map((f) => parseNumber(draft[f]));
  if (numbers.some((n) => n !== null && !(Number.isFinite(n) && n >= 0))) return 'number';
  const mrp = parseNumber(draft.mrp);
  if (mrp && Number(parseNumber(draft.unit_price)) > mrp) return 'mrp';
  return null;
}

/** The API body. A blank cost or MRP is null (unknown); a blank GST or alert level is 0. */
export function bodyOf(draft: ProductDraft) {
  return {
    product_name: draft.product_name.trim(),
    unit_price: parseNumber(draft.unit_price),
    cost_price: parseNumber(draft.cost_price),
    mrp: parseNumber(draft.mrp),
    barcode: draft.barcode.trim() || null,
    category: draft.category.trim(),
    unit: draft.unit.trim(),
    gst_rate: parseNumber(draft.gst_rate) ?? 0,
    reorder_level: parseNumber(draft.reorder_level) ?? 0,
    sku: draft.sku.trim(),
    hsn: draft.hsn.trim(),
    track_stock: draft.track_stock,
    attributes: Object.fromEntries(Object.entries(draft.attributes).filter(([, value]) => value !== '')),
  };
}

/** Only what the owner changed, so an edit never overwrites a cost that moved meanwhile. */
export function changesIn(before: ProductDraft, after: ProductDraft): Partial<ReturnType<typeof bodyOf>> {
  const old: Record<string, unknown> = bodyOf(before);
  return Object.fromEntries(
    Object.entries(bodyOf(after)).filter(([key, value]) => JSON.stringify(value) !== JSON.stringify(old[key])),
  );
}
