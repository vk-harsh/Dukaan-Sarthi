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
  const items = byName(index, text);
  if (items.length > 0) return { items, quantity: 1 };
  // "500 gram dal" must not become 500 packets of dal.
  const spoken = /^(\d{1,5}(?:\.\d{1,3})?)\s+(?!(?:g|gm|gms|gram|ml)\b)(.+)$/.exec(text);
  return spoken && Number(spoken[1]) > 0
    ? { items: byName(index, spoken[2]), quantity: Number(spoken[1]) }
    : { items: [], quantity: 1 };
}
