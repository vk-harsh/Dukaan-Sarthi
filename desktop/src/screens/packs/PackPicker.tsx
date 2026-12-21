import { useEffect, useState } from 'react';
import type { Pack, PackList } from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import { packDisplayName, packFieldDisplayLabel } from '../../i18n/packLabels';
import type { UILanguage } from '../../i18n/strings';
import { Button, Card, Notice, pick } from '../../ui/kit';

/** One line on what a pack adds, read from its own data. */
function whatItAdds(pack: Pack, uiLang: UILanguage): string {
  const labels = (fields: Pack['fields']) => fields.map((f) => packFieldDisplayLabel(f, uiLang)).join(', ');
  const parts: string[] = [];
  if (pack.fields.length) parts.push(`${pick(uiLang, 'Maal mein', 'माल में', 'Inventory fields')}: ${labels(pack.fields)}`);
  if (pack.bill_fields.length) parts.push(`${pick(uiLang, 'Bill mein', 'बिल में', 'Bill fields')}: ${labels(pack.bill_fields)}`);
  return parts.join('. ') || pick(uiLang, 'Seedha saada: sirf naam, rate aur stock', 'सीधा सादा: सिर्फ़ नाम, रेट और स्टॉक', 'Simple: name, price, and stock only');
}

export function PackPicker({ uiLang, onChanged }: { uiLang: UILanguage; onChanged?: () => void }) {
  const { request } = useApi();
  const [list, setList] = useState<PackList | null>(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ kind: 'good' | 'error'; text: string } | null>(null);

  const load = async () => {
    try {
      setList(await request<PackList>('get', '/api/packs'));
      setMessage(null);
    } catch (e) {
      setMessage({ kind: 'error', text: (e as Error).message });
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const choose = async (pack: Pack) => {
    setSaving(true);
    try {
      setList(await request<PackList>('post', '/api/packs/active', { pack_id: pack.id }));
      const name = packDisplayName(pack, uiLang);
      setMessage({ kind: 'good', text: pick(uiLang, `Chun liya: ${name}`, `चुन लिया: ${name}`, `Selected: ${name}`) });
      onChanged?.();
    } catch (e) {
      setMessage({ kind: 'error', text: (e as Error).message });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card
      title={pick(uiLang, 'Aapki dukaan kis cheez ki hai?', 'आपकी दुकान किस चीज़ की है?', 'What kind of shop do you run?')}
      className="space-y-3"
      data-sarthi-id="packs.picker"
    >
      <p>
        {pick(
          uiLang,
          'Kabhi bhi badal sakte hain. Pehle se likhi maal ki jaankari nahi mitegi.',
          'कभी भी बदल सकते हैं। पहले से लिखी माल की जानकारी नहीं मिटेगी।',
          'You can change this anytime. Existing item details will not be deleted.'
        )}
      </p>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,16rem),1fr))] gap-3">
        {list?.packs.map((pack) => {
          const active = pack.id === list.active;
          return (
            <button
              key={pack.id}
              type="button"
              aria-pressed={active}
              disabled={saving}
              data-sarthi-id={`packs.choose.${pack.id}`}
              onClick={() => void choose(pack)}
              className={`min-h-[88px] rounded-lg border-2 p-4 text-left ${
                active
                  ? 'border-brand-600 bg-brand-50 dark:bg-brand-950'
                  : 'border-slate-300 bg-white hover:bg-slate-50 dark:border-slate-600 dark:bg-slate-800 dark:hover:bg-slate-700'
              }`}
            >
              <span className="block text-lg font-semibold">
                {active && '✓ '}
                {packDisplayName(pack, uiLang)}
              </span>
              <span className="mt-1 block text-slate-600 dark:text-slate-300">{whatItAdds(pack, uiLang)}</span>
            </button>
          );
        })}
      </div>
      {message && <Notice kind={message.kind}>{message.text}</Notice>}
      {!list && message && (
        <Button data-sarthi-id="packs.retry" onClick={() => void load()}>
          {pick(uiLang, 'Dobara kholein', 'दोबारा खोलें', 'Retry')}
        </Button>
      )}
    </Card>
  );
}
