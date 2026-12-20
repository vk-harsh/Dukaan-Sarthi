/** Text shared by several screens. Everything else sits next to its screen and uses `pick` from ui/kit. */

export type UILanguage = 'hinglish' | 'hi';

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
};

export function sanitizeUiError(raw: unknown, lang: UILanguage = 'hinglish'): string {
  const msg = raw instanceof Error ? raw.message : String(raw || '');
  // Never expose raw Python Traceback or internal Windows stack paths to shopkeeper
  if (/traceback|file "|line \d+|stack|syntaxerror|sqlite3\.|duckdb\./i.test(msg)) {
    return UI_STRINGS[lang].friendlyServerError;
  }
  return msg.slice(0, 180) || UI_STRINGS[lang].friendlyServerError;
}
