import { sanitizeUiError, type UILanguage } from '../../i18n/strings';
import { pick } from '../../ui/kit';

export const qty = (value: number): string => value.toLocaleString('en-IN', { maximumFractionDigits: 3 });

/** null = left blank, NaN = not a number. */
export function parseNumber(text: string): number | null {
  const clean = text.replace(/[₹,\s]/g, '');
  return clean === '' ? null : Number(clean);
}

export const isPositive = (value: number | null): value is number => value !== null && Number.isFinite(value) && value > 0;

export const isBarcode = (text: string): boolean => /^\d{8,14}$/.test(text);

/** The same test the server uses to find a product or supplier by name. */
export const nameKey = (name: string): string => name.trim().replace(/\s+/g, ' ').toLowerCase();

export const newKey = (kind: string): string => `${kind}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;

export const dateTime = (seconds: number, lang: UILanguage): string =>
  new Date(seconds * 1000).toLocaleString(lang === 'hi' ? 'hi-IN' : 'en-IN', {
    day: 'numeric',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
  });

export const dateOnly = (isoDate: string, lang: UILanguage): string =>
  new Date(`${isoDate}T00:00:00`).toLocaleDateString(lang === 'hi' ? 'hi-IN' : 'en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });

const KNOWN_ERRORS: Array<[RegExp, string, string, string]> = [
  [/network error|timeout/i, 'App ka engine jawab nahi de raha. Thodi der mein phir koshish karein.', 'ऐप का इंजन जवाब नहीं दे रहा। थोड़ी देर में फिर कोशिश करें।', 'The app engine is not responding. Please try again in a moment.'],
  [/from this supplier is already saved/i, 'Is supplier ka yeh bill number pehle se save hai.', 'इस सप्लायर का यह बिल नंबर पहले से सेव है।', 'This bill number from this supplier is already saved.'],
  [/product with this name already/i, 'Is naam ka maal pehle se hai.', 'इस नाम का माल पहले से है।', 'An item with this name already exists.'],
  [/supplier with this name already/i, 'Is naam ka supplier pehle se hai.', 'इस नाम का सप्लायर पहले से है।', 'A supplier with this name already exists.'],
  [/already uses this barcode/i, 'Yeh barcode kisi aur maal par laga hai.', 'यह बारकोड किसी और माल पर लगा है।', 'Another item already uses this barcode.'],
  [/more than MRP/i, 'Bechne ka daam MRP se zyada nahi ho sakta.', 'बेचने का दाम MRP से ज़्यादा नहीं हो सकता।', 'Selling price cannot exceed MRP.'],
  [/no product name column/i, 'Is file mein maal ke naam wala column nahi mila.', 'इस फ़ाइल में माल के नाम वाला कॉलम नहीं मिला।', 'No product name column was found in this file.'],
  [/active purchase not found/i, 'Yeh kharid pehle hi cancel ho chuki hai.', 'यह खरीद पहले ही कैंसिल हो चुकी है।', 'This purchase has already been cancelled.'],
  [/product not found/i, 'Yeh maal ab list mein nahi hai.', 'यह माल अब लिस्ट में नहीं है।', 'This item is no longer in inventory.'],
  [/owner permission/i, 'Yeh kaam sirf malik kar sakte hain.', 'यह काम सिर्फ़ मालिक कर सकते हैं।', 'Only the owner can do this.'],
];

/** Server errors are English; say the usual ones in the shopkeeper's language. */
export function errorText(error: unknown, lang: UILanguage): string {
  const raw = error instanceof Error ? error.message : String(error);
  const known = KNOWN_ERRORS.find(([pattern]) => pattern.test(raw));
  return known ? pick(lang, known[1], known[2], known[3]) : sanitizeUiError(raw, lang);
}
