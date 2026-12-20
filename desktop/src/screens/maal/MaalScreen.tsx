import type { MaalFocus } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { Card, pick } from '../../ui/kit';

/** Products, stock, purchases and suppliers. Owned by the stock work; this is the agreed signature. */
export function MaalScreen({ uiLang }: { role: 'owner' | 'staff'; uiLang: UILanguage; focus?: MaalFocus }) {
  return <Card title={pick(uiLang, 'Maal', 'माल')} />;
}
