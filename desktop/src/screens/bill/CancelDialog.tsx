import { FormEvent, useState } from 'react';
import type { Bill } from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import { saveErrorText } from '../../hooks/usePendingSaves';
import type { UILanguage } from '../../i18n/strings';
import { Button, Input, Notice, pick, rupees } from '../../ui/kit';
import { Dialog } from './Dialog';

interface Props {
  bill: Bill;
  uiLang: UILanguage;
  onClose: () => void;
  onCancelled: () => void;
}

export function CancelDialog({ bill, uiLang, onClose, onCancelled }: Props) {
  const { request } = useApi();
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const paid = rupees(bill.amount_paid);
  const due = Math.round((bill.total - bill.amount_paid) * 100) / 100;
  const online = bill.payment_mode === 'upi' || bill.payment_mode === 'bank';

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!reason.trim()) {
      setError(pick(uiLang, 'Cancel karne ki wajah likhein.', 'कैंसिल करने की वजह लिखें।', 'Enter a reason for cancelling.'));
      return;
    }
    setBusy(true);
    try {
      await request('post', `/api/bills/${encodeURIComponent(bill.invoice_no)}/cancel`, { reason: reason.trim() });
      onCancelled();
    } catch (err) {
      setError(
        /already cancelled/i.test((err as Error).message)
          ? pick(uiLang, 'Yeh bill pehle hi cancel ho chuka hai.', 'यह बिल पहले ही कैंसिल हो चुका है।', 'This bill is already cancelled.')
          : saveErrorText(err, uiLang)
      );
      setBusy(false);
    }
  };

  return (
    <Dialog
      title={pick(uiLang, `Bill ${bill.invoice_no} cancel karein?`, `बिल ${bill.invoice_no} कैंसिल करें?`, `Cancel bill ${bill.invoice_no}?`)}
      onClose={onClose}
    >
      <form onSubmit={(e) => void submit(e)} className="space-y-4">
        <ul className="list-disc space-y-1 pl-5">
          <li>{pick(uiLang, 'Is bill ka maal wapas stock mein jud jayega.', 'इस बिल का माल वापस स्टॉक में जुड़ जाएगा।', 'Items on this bill will be added back to stock.')}</li>
          {bill.amount_paid > 0 && (
            <li>
              {online
                ? pick(
                    uiLang,
                    `Hisaab mein ${paid} wapas diya likha jayega. UPI/bank se aap khud wapas bhejein.`,
                    `हिसाब में ${paid} वापस दिया लिखा जाएगा। UPI/बैंक से आप खुद वापस भेजें।`,
                    `${paid} will be marked refunded. Send the UPI/bank refund yourself.`
                  )
                : pick(
                    uiLang,
                    `Galle se ${paid} kam ho jayega. Grahak ko wapas dein.`,
                    `गल्ले से ${paid} कम हो जाएगा। ग्राहक को वापस दें।`,
                    `${paid} will be deducted from the drawer. Return it to the customer.`
                  )}
            </li>
          )}
          {due > 0 && (
            <li>
              {pick(
                uiLang,
                `${bill.customer_name} ke khate se ${rupees(due)} udhaar hat jayega.`,
                `${bill.customer_name} के खाते से ${rupees(due)} उधार हट जाएगा।`,
                `${rupees(due)} will be removed from ${bill.customer_name}'s credit balance.`
              )}
            </li>
          )}
          <li>
            {pick(
              uiLang,
              'Cancel kiya bill wapas chalu nahi hota. Galti ho to naya bill banayein.',
              'कैंसिल किया बिल वापस चालू नहीं होता। गलती हो तो नया बिल बनाएँ।',
              'A cancelled bill cannot be restored. Create a new bill if needed.'
            )}
          </li>
        </ul>
        <Input
          label={pick(uiLang, 'Cancel karne ki wajah', 'कैंसिल करने की वजह', 'Reason for cancellation')}
          data-sarthi-id="billing.cancel_reason"
          autoFocus
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
        {error && <Notice kind="error">{error}</Notice>}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" tone="danger" disabled={busy} data-sarthi-id="billing.cancel_confirm">
            {pick(uiLang, 'Haan, bill cancel karein', 'हाँ, बिल कैंसिल करें', 'Yes, cancel bill')}
          </Button>
          <Button data-sarthi-id="billing.cancel_keep" onClick={onClose}>
            {pick(uiLang, 'Nahi, rehne dein', 'नहीं, रहने दें', 'Keep bill')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
