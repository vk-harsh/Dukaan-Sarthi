import { useCallback, useEffect, useRef, useState } from 'react';
import type { BillDetail, BillReturn as SavedReturn, ReturnAmounts } from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import { saveErrorText, isUncertainSaveError, hasOtherOwnerSave, trackOwnerSave } from '../../hooks/usePendingSaves';
import { isSaveConflict, sanitizeUiError, saveConflictText, type UILanguage } from '../../i18n/strings';
import { Button, Input, Notice, pick, rupees, Select } from '../../ui/kit';
import { Dialog } from '../bill/Dialog';

/** "Maal wapas": choose items of one saved bill, see exactly what will be paid back, then confirm. */
export function BillReturn({
  invoiceNo,
  uiLang,
  onClose,
  onSaved,
}: {
  invoiceNo: string;
  uiLang: UILanguage;
  onClose: () => void;
  onSaved: (saved: SavedReturn) => void;
}) {
  const { request } = useApi();
  const key = useRef(`return-${crypto.randomUUID()}`);
  const [bill, setBill] = useState<BillDetail | null>(null);
  const [quantities, setQuantities] = useState<Record<number, string>>({});
  const [damaged, setDamaged] = useState<Record<number, boolean>>({});
  const [mode, setMode] = useState<SavedReturn['refund_mode']>('cash');
  const [reason, setReason] = useState('');
  const [amounts, setAmounts] = useState<ReturnAmounts | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  // Goes up when an earlier version of this return turns out to be saved: the bill and the amounts are read again.
  const [version, reload] = useState(0);

  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const url = `/api/bills/${encodeURIComponent(invoiceNo)}`;

  useEffect(() => {
    request<{ bill: BillDetail }>('get', url)
      .then((r) => {
        setBill(r.bill);
        if (version === 0 && (r.bill.payment_mode === 'upi' || r.bill.payment_mode === 'bank')) setMode(r.bill.payment_mode);
      })
      .catch((e) => setError(sanitizeUiError(e, uiLang)));
  }, [request, url, version, uiLang]);

  const items = useCallback(
    () =>
      Object.entries(quantities)
        .filter(([, q]) => Number(q) > 0)
        .map(([line, q]) => ({ line_no: Number(line), quantity: Number(q), restock: !damaged[Number(line)] })),
    [quantities, damaged],
  );

  // The server works out the split between khata and money, so the screen can never promise a different amount.
  useEffect(() => {
    const chosen = items();
    setAmounts(null);
    setError(null);
    if (chosen.length === 0) return;
    let current = true;
    const timer = window.setTimeout(() => {
      request<ReturnAmounts>('post', `${url}/returns/preview`, { items: chosen, refund_mode: mode })
        .then((a) => current && setAmounts(a))
        .catch((e) => current && setError(sanitizeUiError(e, uiLang)));
    }, 250);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [items, mode, request, url, version, uiLang]);

  const save = async () => {
    if (!reason.trim()) {
      setError(t('Kyun wapas aaya, likhein.', 'क्यों वापस आया, लिखें।', 'Enter a reason for the return.'));
      return;
    }
    if (hasOtherOwnerSave('refund', key.current, invoiceNo)) {
      setError(t('Pehle pichhle save ka record check karein.', 'पहले पिछले सेव का रिकॉर्ड जाँचें।', 'Check the previous save in the banner first.'));
      return;
    }
    setSaving(true);
    setError(null);
    const finish = trackOwnerSave('refund', key.current, invoiceNo, (amounts?.money_back ?? 0) + (amounts?.khata_reduced ?? 0));
    try {
      const r = await request<{ bill_return: SavedReturn }>('post', `${url}/returns`, {
        items: items(),
        refund_mode: mode,
        reason,
        confirmed: true,
        idempotency_key: key.current,
      });
      finish(false);
      onSaved(r.bill_return);
    } catch (e) {
      finish(isUncertainSaveError(e));
      if (isSaveConflict(e)) {
        // An earlier version of this return went through. Show the bill as it is now and start again.
        key.current = `return-${crypto.randomUUID()}`;
        reload((v) => v + 1);
      } else setError(saveErrorText(e, uiLang));
      setSaving(false);
    }
  };

  const firstOpen = bill?.lines.find((line) => line.returned_quantity < line.quantity)?.line_no;
  const title = [t('Maal wapas', 'माल वापस', 'Return items'), invoiceNo, ...(bill ? [bill.customer_name] : [])].join(' · ');

  return (
    <Dialog title={title} onClose={onClose}>
      <form
        noValidate
        data-sarthi-id="bill.return"
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        {bill?.lines.map((line) => {
          const left = Number((line.quantity - line.returned_quantity).toFixed(3));
          return (
            <div key={line.line_no} className="flex flex-wrap items-end gap-3 border-b border-slate-200 pb-3 dark:border-slate-700">
              <div className="min-w-[12rem] flex-1">
                <p className="font-medium">{line.product_name}</p>
                <p className="text-sm text-slate-600 dark:text-slate-400">
                  {line.quantity} × {rupees(line.unit_price)}
                  {line.returned_quantity > 0 && ` · ${t('pehle wapas', 'पहले वापस', 'previously returned')}: ${line.returned_quantity}`}
                </p>
              </div>
              <Input
                className="w-32"
                type="number"
                min={0}
                max={left}
                step="any"
                disabled={left <= 0}
                autoFocus={line.line_no === firstOpen}
                data-sarthi-id="bill.return.quantity"
                label={t(`Wapas (${left} tak)`, `वापस (${left} तक)`, `Return (up to ${left})`)}
                aria-label={`${line.product_name}: ${t('kitna wapas', 'कितना वापस', 'quantity to return')}`}
                value={quantities[line.line_no] ?? ''}
                onChange={(e) => setQuantities((q) => ({ ...q, [line.line_no]: e.target.value }))}
              />
              <label className="flex min-h-[44px] items-center gap-2">
                <input
                  type="checkbox"
                  className="h-5 w-5"
                  disabled={left <= 0}
                  data-sarthi-id="bill.return.damaged"
                  checked={damaged[line.line_no] ?? false}
                  onChange={(e) => setDamaged((d) => ({ ...d, [line.line_no]: e.target.checked }))}
                />
                {t('Kharab hai', 'ख़राब है', 'Damaged')}
              </label>
            </div>
          );
        })}

        {bill && (
          <div className="grid gap-3 sm:grid-cols-2">
            <Select
              label={t('Paise kaise wapas', 'पैसे कैसे वापस', 'Refund method')}
              data-sarthi-id="bill.return.mode"
              value={mode}
              onChange={(e) => setMode(e.target.value as SavedReturn['refund_mode'])}
            >
              <option value="cash">{t('Cash', 'नकद', 'Cash')}</option>
              <option value="upi">UPI</option>
              <option value="bank">{t('Bank', 'बैंक', 'Bank')}</option>
              {!/^walk-?in/i.test(bill.customer_name) && (
                <option value="khata">{t('Khate mein jama', 'खाते में जमा', 'Adjust credit balance')}</option>
              )}
            </Select>
            <Input
              label={t('Kyun wapas?', 'क्यों वापस?', 'Reason for return')}
              data-sarthi-id="bill.return.reason"
              value={reason}
              onChange={(e) => {
                setReason(e.target.value);
                setError(null);
              }}
            />
          </div>
        )}

        {version > 0 && <Notice kind="error">{saveConflictText(uiLang)}</Notice>}
        {error && <Notice kind="error">{error}</Notice>}
        {amounts && (
          <Notice kind="info">
            {amounts.money_back > 0 && (
              <p>
                {t('Grahak ko dein', 'ग्राहक को दें', 'Refund to customer')}: <strong>{rupees(amounts.money_back)}</strong>
              </p>
            )}
            {amounts.khata_reduced > 0 && (
              <p>
                {t('Khate se kam hoga', 'खाते से कम होगा', 'Deduct from credit due')}: <strong>{rupees(amounts.khata_reduced)}</strong>
              </p>
            )}
          </Notice>
        )}

        <div className="flex justify-end gap-3">
          <Button data-sarthi-id="bill.return.close" onClick={onClose}>{t('Band karein', 'बंद करें', 'Close')}</Button>
          <Button type="submit" tone="primary" disabled={!amounts || saving} data-sarthi-id="bill.return.save">
            {t('Maal wapas lo', 'माल वापस लो', 'Confirm return')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
