/** Shared localization helpers and multi-screen text. Screen-specific text uses `pick(uiLang, hinglish, hi, en)`. */

export const UI_LANGUAGES = ['hinglish', 'hi', 'en'] as const;
export type UILanguage = (typeof UI_LANGUAGES)[number];

export const UI_LANG_STORAGE_KEY = 'dukaan_sarthi_lang';

export function isUiLanguage(value: unknown): value is UILanguage {
  return value === 'hinglish' || value === 'hi' || value === 'en';
}

/**
 * Normalize saved or legacy language identifiers ('english' -> 'en', 'hindi' -> 'hi').
 * Invalid or missing values fall back safely to 'hinglish' to preserve existing behavior.
 */
export function normalizeUiLang(value: unknown): UILanguage {
  if (typeof value !== 'string') return 'hinglish';
  const cleaned = value.trim().toLowerCase();
  if (cleaned === 'en' || cleaned === 'english') return 'en';
  if (cleaned === 'hi' || cleaned === 'hindi') return 'hi';
  return 'hinglish';
}

/** Returns a valid UILanguage if recognized (including legacy aliases), or null otherwise. */
export function parseSavedUiLang(value: unknown): UILanguage | null {
  if (typeof value !== 'string') return null;
  const cleaned = value.trim().toLowerCase();
  if (cleaned === 'en' || cleaned === 'english') return 'en';
  if (cleaned === 'hi' || cleaned === 'hindi') return 'hi';
  if (cleaned === 'hinglish') return 'hinglish';
  return null;
}

/** HTML lang attribute value for document.documentElement.lang. */
export function htmlLangFor(lang: UILanguage): string {
  return lang === 'hi' ? 'hi' : lang === 'en' ? 'en' : 'hi-Latn';
}

/** Intl locale tag. Always Indian numbering/formatting conventions. */
export function localeFor(lang: UILanguage): string {
  return lang === 'hi' ? 'hi-IN' : 'en-IN';
}

/** Pick one UI language at a time. Never show two languages together. */
export const pick = (lang: UILanguage, hinglish: string, hi: string, en: string): string =>
  lang === 'hi' ? hi : lang === 'en' ? en : hinglish;

interface UIMessages {
  tourSteps: { title: string; body: string }[];
  friendlyServerError: string;
}

export const UI_STRINGS: Record<UILanguage, UIMessages> = {
  hinglish: {
    tourSteps: [
      { title: 'Maal jodiye', body: 'Maal screen par cheezein, daam aur stock likhein. Bill bante hi stock apne aap kam hota hai.' },
      { title: 'Bill banaiye', body: 'Bill screen par cheez chuniye aur save kijiye. Udhaar wala bill khate mein khud chala jaata hai.' },
      { title: 'Udhaar aur galla dekhiye', body: 'Khata screen par kis se kitna lena hai, aur din ka cash dikhta hai.' },
      { title: 'Hisaab samajhiye', body: 'Hisaab screen batati hai kya zyada bika, kis samay bika aur aage kitni bikri ho sakti hai.' },
    ],
    friendlyServerError: 'Kaam poora nahi ho paaya. Dobara koshish karein.',
  },
  hi: {
    tourSteps: [
      { title: 'माल जोड़िए', body: 'माल स्क्रीन पर चीज़ें, दाम और स्टॉक लिखें। बिल बनते ही स्टॉक अपने आप कम होता है।' },
      { title: 'बिल बनाइए', body: 'बिल स्क्रीन पर चीज़ चुनिए और सेव कीजिए। उधार वाला बिल खाते में खुद चला जाता है।' },
      { title: 'उधार और गल्ला देखिए', body: 'खाता स्क्रीन पर किससे कितना लेना है, और दिन का नकद दिखता है।' },
      { title: 'हिसाब समझिए', body: 'हिसाब स्क्रीन बताती है क्या ज़्यादा बिका, किस समय बिका और आगे कितनी बिक्री हो सकती है।' },
    ],
    friendlyServerError: 'काम पूरा नहीं हो पाया। दोबारा कोशिश करें।',
  },
  en: {
    tourSteps: [
      { title: 'Add inventory', body: 'Add your items, prices, and stock on the Inventory screen. Stock updates automatically when you bill.' },
      { title: 'Create a bill', body: 'Pick items on the Bill screen and save. Credit bills are recorded in Customer Credit automatically.' },
      { title: 'Track dues and drawer', body: 'See who owes what and today’s cash in the drawer on the Customer Credit screen.' },
      { title: 'Understand reports', body: 'Reports show what sold best, busiest hours, and expected sales ahead.' },
    ],
    friendlyServerError: 'Could not complete that action. Please try again.',
  },
};

/** The server already holds an earlier version of this form under the same key, so the changed one was not saved. */
export const isSaveConflict = (raw: unknown): boolean =>
  (raw instanceof Error ? raw.message : String(raw || '')).includes('SAVE_CONFLICT:');

export const saveConflictText = (lang: UILanguage): string =>
  pick(
    lang,
    'Iska pehle wala roop save ho chuka hai. Abhi wala save nahi hua. Dobara save karne se pehle haal ke record dekhein.',
    'इसका पहले वाला रूप सेव हो चुका है। अभी वाला सेव नहीं हुआ। दोबारा सेव करने से पहले हाल के रिकॉर्ड देखें।',
    'An earlier version of this was already saved. What is on screen is not saved. Check the recent records before saving again.',
  );

/** The answer to a save never came. Only for forms where the same save twice is written once. */
export const saveUnknownText = (lang: UILanguage): string =>
  pick(
    lang,
    'Save hua ya nahi, pata nahi chala. Bina kuch badle phir se save karein. Yeh do baar nahi likha jayega.',
    'सेव हुआ या नहीं, पता नहीं चला। बिना कुछ बदले फिर से सेव करें। यह दो बार नहीं लिखा जाएगा।',
    'It is not known whether this was saved. Save again without changing anything. It will not be recorded twice.',
  );

export function sanitizeUiError(raw: unknown, lang: UILanguage = 'hinglish'): string {
  const safeLang = isUiLanguage(lang) ? lang : 'hinglish';
  const msg = raw instanceof Error ? raw.message : String(raw || '');
  if (isSaveConflict(raw)) return saveConflictText(safeLang);
  // Never expose raw Python Traceback or internal Windows stack paths to shopkeeper
  if (/traceback|file "|line \d+|stack|syntaxerror|sqlite3\.|duckdb\./i.test(msg)) {
    return UI_STRINGS[safeLang].friendlyServerError;
  }
  return msg.slice(0, 180) || UI_STRINGS[safeLang].friendlyServerError;
}
