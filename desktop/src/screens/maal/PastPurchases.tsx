import { useRef, useState } from 'react';
import type { Purchase } from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import type { UILanguage } from '../../i18n/strings';
import { Button, Card, Empty, Input, Notice, pick, rupees } from '../../ui/kit';
import { dateOnly, errorText, qty } from './format';
import { LoadState } from './LoadState';
import { useLoad } from './useLoad';

const PAGE = 20;
const MOST = 500; // the server's limit

export function PastPurchases({ uiLang, onCancelled }: { uiLang: UILanguage; onCancelled: () => void }) {
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const [limit, setLimit] = useState(PAGE);
  const { data, error, reload } = useLoad<{ purchases: Purchase[] }>(`/api/purchases?limit=${limit}`);
  const [openId, setOpenId] = useState<number | null>(null);
  const openRow = useRef<HTMLButtonElement | null>(null);

  return (
    <Card title={t('Purani kharid', 'पुरानी खरीद', 'Past purchases')} data-sarthi-id="maal.past">
      {(!data || Boolean(error)) && <LoadState error={error} retry={reload} uiLang={uiLang} />}
      {data?.purchases.length === 0 && (
        <Empty>{t('Abhi koi kharid save nahi hui. Upar bill likhkar shuru karein.', 'अभी कोई खरीद सेव नहीं हुई। ऊपर बिल लिखकर शुरू करें।', 'No purchases recorded yet. Enter a bill above to get started.')}</Empty>
      )}
      <ul>
        {data?.purchases.map((p) => (
          <li key={p.id} className="border-t border-slate-200 first:border-t-0 dark:border-slate-700">
            <button
              type="button"
              data-sarthi-id="maal.past.open"
              aria-expanded={openId === p.id}
              onClick={(e) => {
                openRow.current = e.currentTarget;
                setOpenId(openId === p.id ? null : p.id);
              }}
              className="flex min-h-[44px] w-full flex-wrap items-center gap-x-4 py-2 text-left"
            >
              <span className="min-w-[10rem] flex-1">
                <span className="block font-semibold">{p.supplier_name}</span>
                <span className="text-sm text-slate-600 dark:text-slate-400">
                  {[dateOnly(p.business_date, uiLang), p.bill_no && `${t('Bill', 'बिल', 'Bill')} ${p.bill_no}`].filter(Boolean).join(' · ')}
                </span>
              </span>
              {p.is_cancelled && <span>{t('Cancel ho chuki', 'कैंसिल हो चुकी', 'Cancelled')}</span>}
              <span className={`font-semibold tabular-nums ${p.is_cancelled ? 'line-through' : ''}`}>{rupees(p.total)}</span>
              <span aria-hidden="true">{openId === p.id ? '▴' : '▾'}</span>
            </button>
            {openId === p.id && (
              <PurchaseDetail
                purchase={p}
                uiLang={uiLang}
                onCancelled={() => {
                  openRow.current?.focus();
                  void reload();
                  onCancelled();
                }}
              />
            )}
          </li>
        ))}
      </ul>
      {data?.purchases.length === limit && limit < MOST && (
        <Button className="mt-3 w-full" data-sarthi-id="maal.past.more" onClick={() => setLimit(Math.min(MOST, limit * 2))}>
          {t('Aur purani dikhayein', 'और पुरानी दिखाएँ', 'Show older purchases')}
        </Button>
      )}
    </Card>
  );
}

function PurchaseDetail({ purchase, uiLang, onCancelled }: { purchase: Purchase; uiLang: UILanguage; onCancelled: () => void }) {
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const { request } = useApi();
  const { data, error: loadError, reload } = useLoad<{ purchase: Purchase }>(`/api/purchases/${purchase.id}`);
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  if (!data) return <LoadState error={loadError} retry={reload} uiLang={uiLang} />;

  const cancel = async () => {
    if (!reason.trim()) return setError(t('Wajah likhiye.', 'वजह लिखिए।', 'Enter a reason.'));
    setBusy(true);
    setError('');
    try {
      await request('post', `/api/purchases/${purchase.id}/cancel`, { reason: reason.trim() });
      setAsking(false);
      onCancelled();
    } catch (e) {
      setError(errorText(e, uiLang));
    } finally {
      setBusy(false);
    }
  };
  const paidNote =
    purchase.paid > 0
      ? t(
          ` Diye hue ${rupees(purchase.paid)} supplier ke paas advance rahenge.`,
          ` दिए हुए ${rupees(purchase.paid)} सप्लायर के पास एडवांस रहेंगे।`,
          ` The ${rupees(purchase.paid)} paid will remain as a supplier advance.`
        )
      : '';

  return (
    <div className="space-y-3 pb-4">
      <ul className="rounded-lg bg-slate-50 px-3 dark:bg-slate-800">
        {data.purchase.items?.map((i, index) => (
          <li key={index} className="flex flex-wrap justify-between gap-x-4 py-2">
            <span className="min-w-0 break-words">{i.product_name}</span>
            <span className="tabular-nums">
              {qty(i.quantity)} × {rupees(i.unit_cost)}
              {i.gst_rate > 0 && ` (GST ${i.gst_rate}%)`} = {rupees(i.total)}
            </span>
          </li>
        ))}
      </ul>
      <p>
        {t('Bill ke samay diya', 'बिल के समय दिया', 'Paid at purchase')}: {rupees(purchase.paid)}
        {purchase.gst > 0 && ` · GST: ${rupees(purchase.gst)}`}
      </p>
      {purchase.is_cancelled && (
        <p>
          {t('Cancel ki wajah', 'कैंसिल की वजह', 'Cancellation reason')}: {purchase.cancel_reason}
        </p>
      )}
      {!purchase.is_cancelled && !asking && (
        <Button tone="danger" data-sarthi-id="maal.past.cancel" onClick={() => setAsking(true)}>
          {t('Yeh kharid cancel karein', 'यह खरीद कैंसिल करें', 'Cancel this purchase')}
        </Button>
      )}
      {!purchase.is_cancelled && asking && (
        <div className="space-y-3">
          <Notice kind="warning">
            {t(
              `Yeh maal stock se ghat jayega aur supplier ke hisaab se ${rupees(purchase.total)} hat jayenge.`,
              `यह माल स्टॉक से घट जाएगा और सप्लायर के हिसाब से ${rupees(purchase.total)} हट जाएँगे।`,
              `These items will be removed from stock and ${rupees(purchase.total)} will be removed from the supplier balance.`
            )}
            {paidNote}
          </Notice>
          <Input
            label={t('Wajah (zaroori)', 'वजह (ज़रूरी)', 'Reason (required)')}
            autoFocus
            data-sarthi-id="maal.past.cancel_reason"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
          <div className="flex flex-wrap gap-2">
            <Button tone="danger" disabled={busy} data-sarthi-id="maal.past.cancel_yes" onClick={cancel}>
              {t('Haan, cancel karein', 'हाँ, कैंसिल करें', 'Yes, cancel purchase')}
            </Button>
            <Button data-sarthi-id="maal.past.cancel_no" onClick={() => setAsking(false)}>
              {t('Nahi, rehne dein', 'नहीं, रहने दें', 'Keep purchase')}
            </Button>
          </div>
          {error && <Notice kind="error">{error}</Notice>}
        </div>
      )}
    </div>
  );
}
