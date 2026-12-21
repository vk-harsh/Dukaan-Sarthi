import type { UILanguage } from '../../i18n/strings';
import { Button, pick } from '../../ui/kit';

export function BackButton({ uiLang, onClick, autoFocus }: { uiLang: UILanguage; onClick: () => void; autoFocus?: boolean }) {
  return (
    <Button data-sarthi-id="maal.back" autoFocus={autoFocus} onClick={onClick}>
      {pick(uiLang, '← Maal ki list', '← माल की लिस्ट', '← Back to inventory')}
    </Button>
  );
}
