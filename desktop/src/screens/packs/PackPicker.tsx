import type { UILanguage } from '../../i18n/strings';
import { Card, pick } from '../../ui/kit';

/** "Aapki dukaan kis cheez ki hai?" Owned by the business-pack work; this is the agreed signature. */
export function PackPicker({ uiLang }: { uiLang: UILanguage; onChanged?: () => void }) {
  return <Card title={pick(uiLang, 'Dukaan ka type', 'दुकान का प्रकार')} />;
}
