import { useState } from 'react';
import type { Bill } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { Button, Card, Empty, pick, rupees } from '../../ui/kit';
import { CancelDialog } from './CancelDialog';

const FEW = 8;

interface Props {
  bills: Bill[];
  canCancel: boolean;
  uiLang: UILanguage;
  onPrint: (invoiceNo: string) => void;
  onCancelled: (invoiceNo: string) => void;
}

export function RecentBills({ bills, canCancel, uiLang, onPrint, onCancelled }: Props) {
  const [showAll, setShowAll] = useState(false);
  const [cancelling, setCancelling] = useState<Bill | null>(null);
  const modes = {
    cash: pick(uiLang, 'Cash', 'कैश'),
    upi: 'UPI',
    bank: pick(uiLang, 'Bank', 'बैंक'),
    udhaar: pick(uiLang, 'Udhaar', 'उधार'),
  };

  return (
    <Card title={pick(uiLang, 'Pichhle bill', 'पिछले बिल')} data-sarthi-id="billing.recent">
      {bills.length === 0 && <Empty>{pick(uiLang, 'Abhi koi bill nahi bana.', 'अभी कोई बिल नहीं बना।')}</Empty>}
      <ul className="divide-y divide-slate-200 dark:divide-slate-700">
        {bills.slice(0, showAll ? bills.length : FEW).map((b) => (
          <li key={b.invoice_no} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-2">
            <div className="min-w-0 flex-1 basis-48 break-words">
              <p className={b.is_cancelled ? 'line-through' : ''}>
                <strong>{rupees(b.total)}</strong> · {b.customer_name} · {modes[b.payment_mode]}
              </p>
              <p className="text-sm text-slate-600 dark:text-slate-400">
                {b.invoice_no} ·{' '}
                {new Date(b.created_at * 1000).toLocaleString('en-IN', {
                  day: 'numeric',
                  month: 'short',
                  hour: 'numeric',
                  minute: '2-digit',
                })}
                {b.is_cancelled && ` · ${pick(uiLang, 'Cancel ho gaya', 'कैंसिल हो गया')}: ${b.cancel_reason}`}
              </p>
            </div>
            <div className="flex gap-2">
              <Button
                data-sarthi-id="billing.reprint"
                aria-label={pick(uiLang, `${b.invoice_no} phir print karein`, `${b.invoice_no} फिर प्रिंट करें`)}
                onClick={() => onPrint(b.invoice_no)}
              >
                {pick(uiLang, 'Print', 'प्रिंट')}
              </Button>
              {canCancel && !b.is_cancelled && (
                <Button
                  data-sarthi-id="btn.cancel_bill"
                  aria-label={pick(uiLang, `${b.invoice_no} cancel karein`, `${b.invoice_no} कैंसिल करें`)}
                  onClick={() => setCancelling(b)}
                >
                  {pick(uiLang, 'Cancel', 'कैंसिल')}
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
      {!showAll && bills.length > FEW && (
        <Button className="mt-2" data-sarthi-id="billing.recent_more" onClick={() => setShowAll(true)}>
          {pick(uiLang, 'Aur bill dikhayein', 'और बिल दिखाएँ')}
        </Button>
      )}
      {cancelling && (
        <CancelDialog
          bill={cancelling}
          uiLang={uiLang}
          onClose={() => setCancelling(null)}
          onCancelled={() => {
            setCancelling(null);
            onCancelled(cancelling.invoice_no);
          }}
        />
      )}
    </Card>
  );
}
