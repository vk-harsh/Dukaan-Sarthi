import { useState, type FormEvent } from 'react';
import type { StockItem } from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import type { UILanguage } from '../../i18n/strings';
import { Button, Card, Input, Notice, pick, Select } from '../../ui/kit';
import { errorText, parseNumber, qty } from './format';

const REASONS: Array<[string, string, string]> = [
  ['Gin kar dekha', 'गिनकर देखा', 'Counted on shelf'],
  ['Toot gaya ya kharab hua', 'टूट गया या खराब हुआ', 'Damaged or expired'],
  ['Chori ya gum', 'चोरी या गुम', 'Missing or lost'],
  ['Ghar mein istemal', 'घर में इस्तेमाल', 'Personal use'],
];
const OTHER = 'other';

interface Props {
  item: StockItem;
  recorded: number;
  uiLang: UILanguage;
  onCounted: () => void;
}

/** The real count in the shop replaces the recorded stock, with a reason. */
export function StockCount({ item, recorded, uiLang, onCounted }: Props) {
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const { request } = useApi();
  const [counted, setCounted] = useState('');
  const [choice, setChoice] = useState('0');
  const [other, setOther] = useState('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [saving, setSaving] = useState(false);

  const value = parseNumber(counted);
  const valid = value !== null && Number.isFinite(value) && value >= 0;
  const gap = valid ? value - recorded : 0;

  const save = async (e: FormEvent) => {
    e.preventDefault();
    const reason = choice === OTHER ? other.trim() : t(...REASONS[Number(choice)]);
    if (!valid) return setError(t('Ginti number mein likhiye.', 'गिनती नंबर में लिखिए।', 'Enter a valid number.'));
    if (!reason) return setError(t('Wajah likhiye.', 'वजह लिखिए।', 'Enter a reason.'));
    setSaving(true);
    setError('');
    setMessage('');
    try {
      const res = await request<{ stock: number }>('post', `/api/products/${item.id}/stock-count`, { counted_stock: value, reason });
      setCounted('');
      setMessage(t(`Stock ab ${qty(res.stock)} ${item.unit} hai.`, `स्टॉक अब ${qty(res.stock)} ${item.unit} है।`, `Stock updated to ${qty(res.stock)} ${item.unit}.`));
      onCounted();
    } catch (err) {
      setError(errorText(err, uiLang));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card title={t('Stock ki ginti', 'स्टॉक की गिनती', 'Stock count')}>
      <form onSubmit={save} className="flex flex-wrap items-end gap-3" noValidate>
        <Input
          label={t(`Dukaan mein kitna hai (${item.unit})`, `दुकान में कितना है (${item.unit})`, `Counted in shop (${item.unit})`)}
          className="w-56"
          inputMode="decimal"
          data-sarthi-id="maal.count.value"
          value={counted}
          onChange={(e) => setCounted(e.target.value)}
        />
        <Select label={t('Wajah', 'वजह', 'Reason')} className="w-60" data-sarthi-id="maal.count.reason" value={choice} onChange={(e) => setChoice(e.target.value)}>
          {REASONS.map((r, i) => (
            <option key={r[0]} value={i}>
              {t(...r)}
            </option>
          ))}
          <option value={OTHER}>{t('Kuch aur', 'कुछ और', 'Other')}</option>
        </Select>
        {choice === OTHER && (
          <Input
            label={t('Wajah likhiye', 'वजह लिखिए', 'Enter reason')}
            className="w-60"
            data-sarthi-id="maal.count.other_reason"
            value={other}
            onChange={(e) => setOther(e.target.value)}
          />
        )}
        <Button type="submit" tone="primary" disabled={saving} data-sarthi-id="maal.count.save">
          {t('Ginti save karein', 'गिनती सेव करें', 'Save count')}
        </Button>
      </form>
      {gap !== 0 && (
        <p className="mt-2">
          {gap < 0
            ? t(`Likhe hue stock se ${qty(-gap)} kam.`, `लिखे हुए स्टॉक से ${qty(-gap)} कम।`, `${qty(-gap)} less than recorded stock.`)
            : t(`Likhe hue stock se ${qty(gap)} zyada.`, `लिखे हुए स्टॉक से ${qty(gap)} ज़्यादा।`, `${qty(gap)} more than recorded stock.`)}
        </p>
      )}
      {(error || message) && (
        <div className="mt-3">
          <Notice kind={error ? 'error' : 'good'}>{error || message}</Notice>
        </div>
      )}
    </Card>
  );
}
