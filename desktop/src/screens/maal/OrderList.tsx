import { useRef, useState } from 'react';
import type { StockItem } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { Button, Card, Notice, pick } from '../../ui/kit';
import { BackButton } from './BackButton';
import { FIELD } from './fieldStyle';
import { qty } from './format';

interface Props {
  items: StockItem[];
  roughAdvice: boolean;
  uiLang: UILanguage;
  onBack: () => void;
}

/** A plain list to paste into WhatsApp. The app itself sends nothing. */
export function OrderList({ items, roughAdvice, uiLang, onBack }: Props) {
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const [text, setText] = useState(() => items.map((i) => `${i.product_name} - ${qty(i.suggested_order_qty)} ${i.unit}`).join('\n'));
  const [copied, setCopied] = useState<boolean | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      box.current?.select();
      setCopied(false);
    }
  };

  return (
    <Card title={t('Order list', 'ऑर्डर लिस्ट', 'Order list')} action={<BackButton uiLang={uiLang} onClick={onBack} />}>
      <div className="space-y-3">
        {roughAdvice && (
          <Notice kind="info">
            {t(
              'Abhi bill kam din ke hain, isliye ginti andaze se hai. Bhejne se pehle dekh lein.',
              'अभी बिल कम दिन के हैं, इसलिए गिनती अंदाज़े से है। भेजने से पहले देख लें।',
              'Based on limited billing history, so quantities are estimates. Review before sending.'
            )}
          </Notice>
        )}
        <label className="block">
          <span className="mb-1 block text-sm font-medium text-slate-700 dark:text-slate-300">
            {t('Maal aur ginti (yahan badal sakte hain)', 'माल और गिनती (यहाँ बदल सकते हैं)', 'Items and quantities (editable)')}
          </span>
          <textarea
            ref={box}
            autoFocus
            data-sarthi-id="maal.order.text"
            rows={Math.min(14, Math.max(5, items.length + 1))}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setCopied(null);
            }}
            className={`${FIELD} p-3`}
          />
        </label>
        <Button tone="primary" data-sarthi-id="maal.order.copy" onClick={copy}>
          {t('Copy karein', 'कॉपी करें', 'Copy list')}
        </Button>
        {copied === true && (
          <Notice kind="good">{t('Copy ho gaya. Ab WhatsApp mein paste karein.', 'कॉपी हो गया। अब WhatsApp में पेस्ट करें।', 'Copied. Paste it into WhatsApp or a message.')}</Notice>
        )}
        {copied === false && <Notice kind="warning">{t('List chun li hai. Ab Ctrl+C dabayein.', 'लिस्ट चुन ली है। अब Ctrl+C दबाएँ।', 'List selected. Press Ctrl+C to copy.')}</Notice>}
      </div>
    </Card>
  );
}
