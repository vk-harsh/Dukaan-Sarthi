import { useState } from 'react';
import type { Bill, BillReturn as SavedReturn } from '../../api/contract';
import { localeFor, type UILanguage } from '../../i18n/strings';
import { Button, Card, Empty, pick, rupees } from '../../ui/kit';
import { BillReturn } from '../returns/BillReturn';
import { CancelDialog } from './CancelDialog';

const FEW = 8;

/** One line on where the money of a return went. */
function describeReturn(saved: SavedReturn, customer: string, uiLang: UILanguage): string {
  const parts = [pick(uiLang, `Maal wapas ho gaya (${saved.invoice_no}).`, `माल वापस हो गया (${saved.invoice_no})।`, `Return recorded (${saved.invoice_no}).`)];
  if (saved.money_back > 0) {
    const how = { cash: pick(uiLang, 'cash', 'कैश', 'cash'), upi: 'UPI', bank: pick(uiLang, 'bank', 'बैंक', 'bank'), khata: '' }[saved.refund_mode];
    const money = rupees(saved.money_back);
    parts.push(pick(uiLang, `Grahak ko ${money} ${how} se wapas.`, `ग्राहक को ${money} ${how} से वापस।`, `Refunded ${money} via ${how}.`));
  }
  if (saved.khata_reduced > 0) {
    const off = rupees(saved.khata_reduced);
    parts.push(pick(uiLang, `${customer} ke khate se ${off} kam hua.`, `${customer} के खाते से ${off} कम हुआ।`, `Reduced ${customer}'s credit balance by ${off}.`));
  }
  return parts.join(' ');
}

interface Props {
  bills: Bill[];
  isOwner: boolean;
  uiLang: UILanguage;
  onPrint: (invoiceNo: string) => void;
  /** A bill was cancelled or got a return; `message` says what changed. */
  onChanged: (message: string) => void;
}

export function RecentBills({ bills, isOwner, uiLang, onPrint, onChanged }: Props) {
  const [showAll, setShowAll] = useState(false);
  const [cancelling, setCancelling] = useState<Bill | null>(null);
  const [returning, setReturning] = useState<Bill | null>(null);
  const modes = {
    cash: pick(uiLang, 'Cash', 'कैश', 'Cash'),
    upi: 'UPI',
    bank: pick(uiLang, 'Bank', 'बैंक', 'Bank'),
    udhaar: pick(uiLang, 'Udhaar', 'उधार', 'Credit'),
  };

  return (
    <Card title={pick(uiLang, 'Pichhle bill', 'पिछले बिल', 'Recent bills')} data-sarthi-id="billing.recent">
      {bills.length === 0 && <Empty>{pick(uiLang, 'Abhi koi bill nahi bana.', 'अभी कोई बिल नहीं बना।', 'No bills yet.')}</Empty>}
      <ul className="divide-y divide-slate-200 dark:divide-slate-700">
        {bills.slice(0, showAll ? bills.length : FEW).map((b) => (
          <li key={b.invoice_no} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-2">
            <div className="min-w-0 flex-1 basis-48 break-words">
              <p className={b.is_cancelled ? 'line-through' : ''}>
                <strong>{rupees(b.total)}</strong> · {b.customer_name} · {modes[b.payment_mode]}
              </p>
              <p className="text-sm text-slate-600 dark:text-slate-400">
                {b.invoice_no} ·{' '}
                {new Date(b.created_at * 1000).toLocaleString(localeFor(uiLang), {
                  day: 'numeric',
                  month: 'short',
                  hour: 'numeric',
                  minute: '2-digit',
                })}
                {b.is_cancelled && ` · ${pick(uiLang, 'Cancel ho gaya', 'कैंसिल हो गया', 'Cancelled')}: ${b.cancel_reason}`}
              </p>
              {b.returned > 0 && (
                <p className="font-medium">
                  {pick(uiLang, 'Maal wapas', 'माल वापस', 'Returned')}: {rupees(b.returned)}
                </p>
              )}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                data-sarthi-id="billing.reprint"
                aria-label={pick(uiLang, `${b.invoice_no} phir print karein`, `${b.invoice_no} फिर प्रिंट करें`, `Reprint ${b.invoice_no}`)}
                onClick={() => onPrint(b.invoice_no)}
              >
                {pick(uiLang, 'Print', 'प्रिंट', 'Print')}
              </Button>
              {isOwner && !b.is_cancelled && b.returned < b.total && (
                <Button
                  data-sarthi-id="billing.return"
                  aria-label={pick(uiLang, `${b.invoice_no} ka maal wapas`, `${b.invoice_no} का माल वापस`, `Return items from ${b.invoice_no}`)}
                  onClick={() => setReturning(b)}
                >
                  {pick(uiLang, 'Maal wapas', 'माल वापस', 'Return')}
                </Button>
              )}
              {/* The server refuses to cancel a bill that already has returns. */}
              {isOwner && !b.is_cancelled && b.returned === 0 && (
                <Button
                  data-sarthi-id="btn.cancel_bill"
                  aria-label={pick(uiLang, `${b.invoice_no} cancel karein`, `${b.invoice_no} कैंसिल करें`, `Cancel ${b.invoice_no}`)}
                  onClick={() => setCancelling(b)}
                >
                  {pick(uiLang, 'Cancel', 'कैंसिल', 'Cancel')}
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
      {!showAll && bills.length > FEW && (
        <Button className="mt-2" data-sarthi-id="billing.recent_more" onClick={() => setShowAll(true)}>
          {pick(uiLang, 'Aur bill dikhayein', 'और बिल दिखाएँ', 'Show more bills')}
        </Button>
      )}
      {cancelling && (
        <CancelDialog
          bill={cancelling}
          uiLang={uiLang}
          onClose={() => setCancelling(null)}
          onCancelled={() => {
            setCancelling(null);
            const no = cancelling.invoice_no;
            onChanged(pick(uiLang, `Bill ${no} cancel ho gaya.`, `बिल ${no} कैंसिल हो गया।`, `Bill ${no} cancelled.`));
          }}
        />
      )}
      {returning && (
        <BillReturn
          invoiceNo={returning.invoice_no}
          uiLang={uiLang}
          onClose={() => setReturning(null)}
          onSaved={(saved) => {
            setReturning(null);
            onChanged(describeReturn(saved, returning.customer_name, uiLang));
          }}
        />
      )}
    </Card>
  );
}
