import { useState, type FormEvent } from 'react';
import type { Supplier } from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import { isUncertainSaveError, hasOtherOwnerSave, trackOwnerSave } from '../../hooks/usePendingSaves';
import { isSaveConflict, saveUnknownText, type UILanguage } from '../../i18n/strings';
import { Button, Input, Notice, pick, rupees, Select } from '../../ui/kit';
import { errorText, isPositive, newKey, parseNumber } from './format';

interface Props {
  supplier: Supplier;
  uiLang: UILanguage;
  onPaid: (message: string) => void;
  /** A payment may have been saved without an answer, so the amount due on screen can be old. */
  onStale: () => void;
  onClose: () => void;
}

/** Records money already given to a supplier. It does not transfer anything. */
export function PaySupplier({ supplier, uiLang, onPaid, onStale, onClose }: Props) {
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const { request } = useApi();
  const [key, setKey] = useState(() => newKey('pay'));
  const [amount, setAmount] = useState(supplier.balance_due > 0 ? String(supplier.balance_due) : '');
  const [mode, setMode] = useState('cash');
  const [note, setNote] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const value = parseNumber(amount);
  const extra = isPositive(value) ? Math.round((value - Math.max(0, supplier.balance_due)) * 100) / 100 : 0;

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!isPositive(value)) return setError(t('Kitna diya, likhiye.', 'कितना दिया, लिखिए।', 'Enter the amount paid.'));
    if (hasOtherOwnerSave('supplier_payment', key, supplier.name)) {
      setError(t('Pehle pichhle save ka record check karein.', 'पहले पिछले सेव का रिकॉर्ड जाँचें।', 'Check the previous save in the banner first.'));
      return;
    }
    setSaving(true);
    setError('');
    const finish = trackOwnerSave('supplier_payment', key, supplier.name, value);
    try {
      await request('post', `/api/suppliers/${supplier.id}/payments`, {
        amount: value,
        payment_mode: mode,
        note: note.trim(),
        confirmed: true,
        idempotency_key: key,
      });
      finish(false);
      onPaid(t(`${supplier.name} ko ${rupees(value)} diya, likh liya.`, `${supplier.name} को ${rupees(value)} दिया, लिख लिया।`, `Recorded ${rupees(value)} paid to ${supplier.name}.`));
    } catch (err) {
      finish(isUncertainSaveError(err));
      const conflict = isSaveConflict(err);
      const unknown = isUncertainSaveError(err);
      if (conflict) setKey(newKey('pay'));
      // The payment may be in the books although its answer was lost; the amount due must not stay old.
      if (conflict || unknown) onStale();
      setError(unknown ? saveUnknownText(uiLang) : errorText(err, uiLang));
      setSaving(false);
    }
  };

  return (
    <form onSubmit={save} noValidate className="mt-3 space-y-3 rounded-lg bg-slate-50 p-3 dark:bg-slate-800">
      <div className="flex flex-wrap items-end gap-3">
        <Input
          label={t('Kitna diya (₹)', 'कितना दिया (₹)', 'Amount paid (₹)')}
          className="w-40"
          autoFocus
          inputMode="decimal"
          data-sarthi-id="maal.supplier.pay_amount"
          value={amount}
          onFocus={(e) => e.target.select()}
          onChange={(e) => setAmount(e.target.value)}
        />
        <Select
          label={t('Kaise diya', 'कैसे दिया', 'Payment method')}
          className="w-32"
          data-sarthi-id="maal.supplier.pay_mode"
          value={mode}
          onChange={(e) => setMode(e.target.value)}
        >
          <option value="cash">Cash</option>
          <option value="upi">UPI</option>
          <option value="bank">Bank</option>
        </Select>
        <Input
          label={t('Note (agar hai)', 'नोट (अगर है)', 'Note (optional)')}
          className="min-w-[10rem] flex-1"
          data-sarthi-id="maal.supplier.pay_note"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      </div>
      {extra > 0 && <p>{t(`${rupees(extra)} advance ban jayega.`, `${rupees(extra)} एडवांस बन जाएगा।`, `${rupees(extra)} will be saved as an advance.`)}</p>}
      {error && <Notice kind="error">{error}</Notice>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" tone="primary" disabled={saving} data-sarthi-id="maal.supplier.pay_save">
          {t('Paisa diya, likh lein', 'पैसा दिया, लिख लें', 'Save payment')}
        </Button>
        <Button data-sarthi-id="maal.supplier.pay_close" onClick={onClose}>
          {t('Rehne dein', 'रहने दें', 'Cancel')}
        </Button>
      </div>
    </form>
  );
}
