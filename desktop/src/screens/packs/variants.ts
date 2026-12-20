export interface Variant {
  product_name: string;
  attributes: { size?: string; colour?: string };
}

export const SIZE_SETS = ['S, M, L, XL, XXL', '28, 30, 32, 34, 36', 'Free size'];

const squeeze = (text: string) => text.trim().replace(/\s+/g, ' ');

/** "Blue, Red, blue" -> ["Blue", "Red"] */
const splitList = (text: string): string[] => {
  const all = text.split(',').map(squeeze).filter(Boolean);
  return all.filter((s, i) => all.findIndex((other) => other.toLowerCase() === s.toLowerCase()) === i);
};

/** Every size and colour together: "Cotton Kurta - M - Blue". Either list may be empty, but not both. */
export function makeVariants(name: string, sizes: string, colours: string): Variant[] {
  const base = squeeze(name);
  const sizeList = splitList(sizes);
  const colourList = splitList(colours);
  if (!base || sizeList.length + colourList.length === 0) return [];
  return (sizeList.length ? sizeList : [undefined]).flatMap((size) =>
    (colourList.length ? colourList : [undefined]).map((colour) => ({
      product_name: [base, size, colour].filter(Boolean).join(' - '),
      attributes: { ...(size && { size }), ...(colour && { colour }) },
    }))
  );
}
