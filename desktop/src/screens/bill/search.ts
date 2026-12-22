import type { CatalogItem } from '../../api/contract';

export interface CatalogIndex {
  rows: Array<{ item: CatalogItem; name: string }>;
  byBarcode: Map<string, CatalogItem>;
}

export interface Found {
  items: CatalogItem[];
  quantity: number;
}

const MAX_SHOWN = 8;

export function indexCatalog(items: CatalogItem[]): CatalogIndex {
  return {
    rows: items.map((item) => ({ item, name: item.product_name.toLowerCase() })),
    byBarcode: new Map(items.flatMap((item) => (item.barcode ? [[item.barcode, item] as const] : []))),
  };
}

function byName({ rows }: CatalogIndex, text: string): CatalogItem[] {
  const words = text.split(/\s+/);
  const starts: CatalogItem[] = [];
  const rest: CatalogItem[] = [];
  for (const { item, name } of rows) {
    if (name.startsWith(text)) starts.push(item);
    else if (rest.length < MAX_SHOWN && words.every((w) => name.includes(w))) rest.push(item);
    if (starts.length === MAX_SHOWN) break;
  }
  return [...starts, ...rest].slice(0, MAX_SHOWN);
}

/** A whole barcode, part of a name, or a quantity and a name ("2.5 chini"). */
export function findProducts(index: CatalogIndex, query: string): Found {
  const text = query.trim().toLowerCase();
  const scanned = index.byBarcode.get(query.trim());
  if (scanned) return { items: [scanned], quantity: 1 };
  // "500 gram dal" must not become 500 packets of dal.
  const spoken = /^(\d{1,5}(?:\.\d{1,3})?)\s+(?!(?:g|gm|gms|gram|ml)\b)(.+)$/.exec(text);
  const counted = (): Found | null =>
    spoken && Number(spoken[1]) > 0 ? { items: byName(index, spoken[2]), quantity: Number(spoken[1]) } : null;
  // The number is how many, even when the pack size has the same digit: "2 parle" is two of Parle-G 250g.
  // Not so when it belongs to the name ("7 up", "5 star") or is a size ("5 kg atta").
  const inName = index.rows.some(({ name }) => ` ${name}`.includes(` ${text}`));
  if (spoken && !inName && !/^(?:kgs?|kilo|l|ltr|litre|liter)\b/.test(spoken[2])) {
    const some = counted();
    if (some?.items.length) return some;
  }
  const items = byName(index, text);
  if (items.length > 0) return { items, quantity: 1 };
  return counted() ?? { items: [], quantity: 1 };
}
