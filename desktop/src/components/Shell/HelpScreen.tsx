import { UI_STRINGS, type UILanguage } from '../../i18n/strings';
import { Card, pick } from '../../ui/kit';

const MODES = [
  {
    name: 'Guide',
    text: 'Sarthi sirf dikhata hai ki kahan dabana hai. Khud kuch nahi dabata.',
    hi: 'सारथी सिर्फ़ दिखाता है कि कहाँ दबाना है। खुद कुछ नहीं दबाता।',
    en: 'Sarthi only shows where to tap or click. It does not click anything on its own.',
  },
  {
    name: 'Approve',
    text: 'Sarthi form bhar deta hai aur aapke haan kehne tak rukta hai.',
    hi: 'सारथी फ़ॉर्म भर देता है और आपके हाँ कहने तक रुकता है।',
    en: 'Sarthi fills the form and waits until you approve.',
  },
  {
    name: 'Auto',
    text: 'Screen khud khol deta hai. Paise ya khate mein likhne se pehle hamesha poochhta hai.',
    hi: 'स्क्रीन खुद खोल देता है। पैसे या खाते में लिखने से पहले हमेशा पूछता है।',
    en: 'Opens screens automatically. Always asks before recording money or credit.',
  },
];

export function HelpScreen({ uiLang }: { uiLang: UILanguage }) {
  return (
    <div className="space-y-4">
      <Card title={pick(uiLang, 'Dukaan Sarthi kaise chalayein', 'दुकान सारथी कैसे चलाएँ', 'How to use Dukaan Sarthi')}>
        <ol className="list-decimal space-y-3 pl-6">
          {UI_STRINGS[uiLang].tourSteps.map((s) => (
            <li key={s.title}>
              <strong>{s.title}.</strong> {s.body}
            </li>
          ))}
        </ol>
      </Card>
      <Card title={pick(uiLang, 'Sarthi se kaam karwana', 'सारथी से काम करवाना', 'Working with Sarthi')}>
        <dl className="space-y-3">
          {MODES.map((m) => (
            <div key={m.name}>
              <dt className="font-semibold">{m.name}</dt>
              <dd>{pick(uiLang, m.text, m.hi, m.en)}</dd>
            </div>
          ))}
          <div>
            <dt className="font-semibold">{pick(uiLang, 'Turant rokna ho', 'तुरंत रोकना हो', 'Emergency stop')}</dt>
            <dd>
              {pick(
                uiLang,
                'Esc do baar dabaiye. Jab pointer chal raha ho, mouse hilane se bhi ruk jaata hai.',
                'Esc दो बार दबाइए। जब पॉइंटर चल रहा हो, माउस हिलाने से भी रुक जाता है।',
                'Press Esc twice. When the pointer is moving, moving your mouse also stops it.'
              )}
            </dd>
          </div>
        </dl>
      </Card>
    </div>
  );
}
