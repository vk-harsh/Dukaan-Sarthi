import { FormEvent, useState } from 'react';
import type { UILanguage } from '../../i18n/strings';
import { Button, Input, Notice, pick } from '../../ui/kit';
import { DecimalInput } from './DecimalInput';
import { LooseLine, num } from './lines';

interface Props {
  initialName: string;
  uiLang: UILanguage;
  onAdd: (item: LooseLine) => void;
  onClose: () => void;
}

/** Something sold without being in the product list. */
export function LooseItem({ initialName, uiLang, onAdd, onClose }: Props) {
  const [name, setName] = useState(initialName);
  const [quantity, setQuantity] = useState('1');
  const [rate, setRate] = useState('');
  const [gst, setGst] = useState('0');
  const [error, setError] = useState('');

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim() || num(quantity) <= 0 || num(rate) <= 0) {
      setError(pick(uiLang, 'Naam, kitna aur rate, teeno bharein.', 'नाम, कितना और रेट, तीनों भरें।', 'Enter name, quantity, and price.'));
    } else if (num(gst) > 100) {
      setError(pick(uiLang, 'GST 100% se zyada nahi ho sakta.', 'GST 100% से ज़्यादा नहीं हो सकता।', 'GST cannot exceed 100%.'));
    } else {
      onAdd({ product_name: name.trim(), quantity, rate, gst_rate: num(gst) });
    }
  };

  return (
    <form onSubmit={submit} className="space-y-3 border-t border-slate-200 pt-3 dark:border-slate-700">
      <Input
        label={pick(uiLang, 'Saamaan ka naam', 'सामान का नाम', 'Item name')}
        data-sarthi-id="billing.loose_name"
        autoFocus
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <div className="grid grid-cols-3 gap-2">
        <DecimalInput
          label={pick(uiLang, 'Kitna', 'कितना', 'Qty')}
          data-sarthi-id="billing.loose_quantity"
          places={3}
          value={quantity}
          onValue={setQuantity}
        />
        <DecimalInput
          label={pick(uiLang, 'Rate ₹', 'रेट ₹', 'Price (₹)')}
          data-sarthi-id="billing.loose_rate"
          places={2}
          value={rate}
          onValue={setRate}
        />
        <DecimalInput label="GST %" data-sarthi-id="billing.loose_gst" places={2} value={gst} onValue={setGst} />
      </div>
      {error && <Notice kind="error">{error}</Notice>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" tone="primary" data-sarthi-id="billing.loose_add">
          {pick(uiLang, 'Bill mein jodein', 'बिल में जोड़ें', 'Add to bill')}
        </Button>
        <Button data-sarthi-id="billing.loose_cancel" onClick={onClose}>
          {pick(uiLang, 'Rehne dein', 'रहने दें', 'Cancel')}
        </Button>
      </div>
    </form>
  );
}
