import { type FormEvent, useEffect, useState } from 'react';
import type { DayTotal } from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import { sanitizeUiError, type UILanguage } from '../../i18n/strings';
import { Button, Card, Input, Notice, pick, rupees } from '../../ui/kit';
import { dateLabel, weekdayName, weekdayOf } from './conclusions';

const DAYS_BACK = 7; // the same window "Aaj ke 3 kaam" looks at

interface Daybook {
  business_date: string;
  opening: number;
  expected_cash: number;
  estimated_opening?: number | null;
  is_closed: boolean;
}

/** Offers to count the drawer for the last day with sales, until that day is closed. */
export function CloseDay({ days, uiLang, date, onSaved }: { date?:string; onSaved?:()=>void; days: DayTotal[]; uiLang: UILanguage }) {
  const { request } = useApi();
  const lastDay = date || days
    .slice(0, -1)
    .slice(-DAYS_BACK)
    .filter((d) => d.total > 0)
    .pop()?.business_date;
  const [book, setBook] = useState<Daybook | null>(null);
  const [opening, setOpening] = useState('0');
  const [counted, setCounted] = useState('');
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setBook(null);
    setCounted('');
    setSaved(false);
    setError(null);
    if (!lastDay) return;
    let current = true;
    request<Daybook>('get', `/api/daybook/summary?business_date=${lastDay}`)
      .then((b) => {
        if (!current) return;
        setBook(b);
        setOpening(String(b.opening ?? 0));
      })
      .catch(() => undefined); // the report below does not depend on it
    return () => {
      current = false;
    };
  }, [lastDay]);

  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  if (!book) return null;
  const day = `${weekdayName(uiLang, weekdayOf(book.business_date))}, ${dateLabel(uiLang, book.business_date)}`;
  if (saved) return <Notice kind="good">{t(`${day} ka hisaab band ho gaya.`, `${day} का हिसाब बंद हो गया।`, `Closed the day for ${day}.`)}</Notice>;
  if (book.is_closed) return null;

  const expected = Math.round((book.expected_cash - (book.opening ?? 0) + (Number(opening) || 0)) * 100) / 100;
  const gap = Math.round((Number(counted) - expected) * 100) / 100;

  const close = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await request('post', '/api/daybook/close', {
        business_date: book.business_date,
        opening_balance: Number(opening) || 0,
        counted_cash: Number(counted),
      });
      setSaved(true); onSaved?.();
    } catch (err) {
      setError(sanitizeUiError(err, uiLang));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card data-sarthi-id="hisaab.close_day" title={t(`${day} ka hisaab band karna baaki hai`, `${day} का हिसाब बंद करना बाकी है`, `Close day pending for ${day}`)}>
      {book.estimated_opening != null && (
        <Notice kind="info">{t(
          `Pichhla hisaab khula hai. Andaza ${rupees(book.estimated_opening)}. Subah ka cash jaanchein.`,
          `पिछला हिसाब खुला है। अनुमानित शुरुआती नकद ${rupees(book.estimated_opening)}। सुबह की रकम जाँचें।`,
          `Earlier records are unclosed. Estimated opening cash ${rupees(book.estimated_opening)}. Verify the opening amount.`
        )}</Notice>
      )}
      <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => void close(e)}>
        <Input
          label={t('Subah galle mein tha (₹)', 'सुबह गल्ले में था (₹)', 'Opening cash in drawer (₹)')}
          data-sarthi-id="hisaab.close_day.opening"
          type="number"
          min="0"
          step="any"
          value={opening}
          onChange={(e) => setOpening(e.target.value)}
          className="w-52"
        />
        <Input
          label={t('Band karte samay gina (₹)', 'बंद करते समय गिना (₹)', 'Cash counted at close (₹)')}
          data-sarthi-id="hisaab.close_day.counted"
          type="number"
          min="0"
          step="any"
          required
          value={counted}
          onChange={(e) => setCounted(e.target.value)}
          className="w-52"
        />
        <Button type="submit" tone="primary" data-sarthi-id="hisaab.close_day.save" disabled={saving || counted === ''}>
          {t('Hisaab band karo', 'हिसाब बंद करो', 'Close day')}
        </Button>
      </form>
      <p className="mt-2" role="status">
        {t(`Galle mein ${rupees(expected)} hone chahiye the.`, `गल्ले में ${rupees(expected)} होने चाहिए थे।`, `Expected cash in drawer: ${rupees(expected)}.`)}{' '}
        {counted !== '' &&
          (gap === 0
            ? t('Hisaab barabar hai.', 'हिसाब बराबर है।', 'Cash matches.')
            : gap > 0
              ? t(`${rupees(gap)} zyada hain.`, `${rupees(gap)} ज़्यादा हैं।`, `${rupees(gap)} over.`)
              : t(`${rupees(-gap)} kam hain.`, `${rupees(-gap)} कम हैं।`, `${rupees(-gap)} short.`))}
      </p>
      {error && (
        <div className="mt-2">
          <Notice kind="error">{error}</Notice>
        </div>
      )}
    </Card>
  );
}
