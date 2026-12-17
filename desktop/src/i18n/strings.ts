/**
 * Phase 17 I2 & I5: Centralized Hinglish & Devanagari Hindi UI String Table.
 * Zero raw stack traces; friendly messages for every empty, loading, and error state.
 */

export type UILanguage = 'hinglish' | 'hi';

export interface UIMessages {
  demoBadge: string;
  resetDemoBtn: string;
  resetDemoDone: string;
  guidedTourBtn: string;
  tourTitle: string;
  tourClose: string;
  tourNext: string;
  tourSteps: { title: string; body: string }[];
  fontSizeLabel: string;
  scriptToggleLabel: string;
  loadingData: string;
  emptyTableHint: string;
  friendlyServerError: string;
  friendlyNetworkError: string;
  navDashboard: string;
  navBilling: string;
  navData: string;
  navInsights: string;
  navSetup: string;
  navHelp: string;
}

export const UI_STRINGS: Record<UILanguage, UIMessages> = {
  hinglish: {
    demoBadge: 'Demo Data (Synthetic Sample)',
    resetDemoBtn: 'Reset Demo',
    resetDemoDone: 'Demo data fresh reload ho gaya!',
    guidedTourBtn: 'Quick Tour',
    tourTitle: 'Dukaan Sarthi - 1-Minute Tour',
    tourClose: 'Samajh gaya',
    tourNext: 'Agla Step',
    tourSteps: [
      {
        title: '1. Data Load ya Upload karein',
        body: 'Demo Data se turant test karein ya apni Tally/Excel/CSV file drag-and-drop karein. Sab kuch 100% offline rehta hai.',
      },
      {
        title: '2. Sawal Poochein (Samjhao & Kyun?)',
        body: 'Hinglish ya English mein bolein ya likhein. Har jawab ke saath "Samjhao" button batata hai data kahan se aaya.',
      },
      {
        title: '3. Bill, Khata & Daybook (Safe WRITE)',
        body: 'Naya bill, udhaar entry, aur kharcha hamesha draft dikha kar Enter/Click confirmation ke baad hi save hota hai.',
      },
      {
        title: '4. Offline Backup & Computer Check',
        body: 'Computer Check tab mein apni PC speed (Dhimi/Theek/Tez — recommendation only) aur pen-drive backup manage karein.',
      },
    ],
    fontSizeLabel: 'Text Size',
    scriptToggleLabel: 'हिंदी (Devanagari)',
    loadingData: 'Data load ho raha hai, thoda intezaar karein...',
    emptyTableHint: 'Abhi koi data load nahi hai. Upar "Reset Demo" dabayein ya CSV/Excel file upload karein.',
    friendlyServerError: 'Kaam poora nahi ho paaya. Kripaya dobara koshish karein ya Settings -> Support Report dekhein.',
    friendlyNetworkError: 'Local backend engine se connection nahi mila. App thodi der mein dobara jodega.',
    navDashboard: 'Dashboard',
    navBilling: 'Billing & Khata',
    navData: 'Data Sources',
    navInsights: 'Insights & Charts',
    navSetup: 'Computer Check',
    navHelp: 'Help & Shortcuts',
  },
  hi: {
    demoBadge: 'डेमो डेटा (सिंथेटिक सैंपल)',
    resetDemoBtn: 'डेमो रीसेट करें',
    resetDemoDone: 'डेमो डेटा फिर से ताज़ा लोड हो गया!',
    guidedTourBtn: 'गाइडेड टूर',
    tourTitle: 'दुकान सारथी - 1 मिनट का परिचय',
    tourClose: 'ठीक है, समझ गया',
    tourNext: 'अगला चरण',
    tourSteps: [
      {
        title: '1. डेटा लोड या अपलोड करें',
        body: 'डेमो डेटा से तुरंत जाँच करें या अपनी Tally/Excel/CSV फ़ाइल डालें। सब कुछ 100% ऑफ़लाइन आपके कंप्यूटर में रहता है।',
      },
      {
        title: '2. सवाल पूछें ("समझाओ" और "क्यों?")',
        body: 'हिंदी, हिंग्लिश या अंग्रेज़ी में बोलें या लिखें। हर जवाब में "समझाओ" बटन दिखाता है कि हिसाब कैसे निकला।',
      },
      {
        title: '3. बिल, खाता और डे-बुक (सुरक्षित)',
        body: 'नया बिल, उधार और खर्च हमेशा ड्राफ़्ट दिखाकर आपकी क्लिक/एंटर पुष्टि के बाद ही सेव होता है।',
      },
      {
        title: '4. ऑफ़लाइन बैकअप और कंप्यूटर जाँच',
        body: 'कंप्यूटर और प्लान टैब में पीसी की रफ़्तार (धीमी/ठीक/तेज़), फ़ोन माइक QR और पेन-ड्राइव बैकअप चलाएँ।',
      },
    ],
    fontSizeLabel: 'फ़ॉन्ट आकार',
    scriptToggleLabel: 'Hinglish UI',
    loadingData: 'डेटा लोड हो रहा है, कृपया प्रतीक्षा करें...',
    emptyTableHint: 'अभी कोई डेटा लोड नहीं है। ऊपर "डेमो रीसेट करें" दबाएँ या CSV/Excel फ़ाइल चुनें।',
    friendlyServerError: 'यह कार्य पूरा नहीं हो सका। कृपया दोबारा प्रयास करें या सपोर्ट रिपोर्ट देखें।',
    friendlyNetworkError: 'लोकल बैकएंड इंजन से संपर्क नहीं हो पाया। कृपया थोड़ी देर में पुनः प्रयास करें।',
    navDashboard: 'डैशबोर्ड',
    navBilling: 'बिलिंग और खाता',
    navData: 'डेटा स्रोत',
    navInsights: 'चार्ट और सुझाव',
    navSetup: 'कंप्यूटर और प्लान',
    navHelp: 'मदद और शॉर्टकट',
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
