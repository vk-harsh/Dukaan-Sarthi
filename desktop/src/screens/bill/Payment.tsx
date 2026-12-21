import type { RefObject } from 'react';
import type { KhataBalance, PaymentMode } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { Button, Input, pick, rupees } from '../../ui/kit';
import { DecimalInput } from './DecimalInput';

export interface PaymentState {
  customer: string;
  mode: PaymentMode;
  given: string;
}

export const NEW_PAYMENT: PaymentState = { customer: '', mode: 'cash', given: '' };

const MODES: Array<[PaymentMode, string, string, string]> = [
  ['cash', 'Cash', 'कैश', 'Cash'],
  ['upi', 'UPI', 'UPI', 'UPI'],
  ['udhaar', 'Udhaar', 'उधार', 'Credit'],
];

interface Props {
  value: PaymentState;
  onChange: (next: PaymentState) => void;
  money: { due: number; extra: number };
  names: string[];
  balances: KhataBalance[];
  modesRef: RefObject<HTMLDivElement>;
  nameRef: RefObject<HTMLInputElement>;
  uiLang: UILanguage;
}

export function Payment({ value, onChange, money, names, balances, modesRef, nameRef, uiLang }: Props) {
  const typed = value.customer.trim().toLowerCase();
  const dueOf = new Map(balances.map((b) => [b.customer.toLowerCase(), b.balance]));
  const known = [...new Map([...balances.map((b) => b.customer), ...names].map((n) => [n.toLowerCase(), n])).values()];
  const suggestions = known.filter((n) => n.toLowerCase().includes(typed)).slice(0, 20);
  const oldDue = dueOf.get(typed) ?? 0;

  return (
    <div className="space-y-3 border-t border-slate-200 pt-3 dark:border-slate-700">
      <p id="billing-pay-label" className="font-medium">
        {pick(uiLang, 'Paisa kaise mila? (F4)', 'पैसा कैसे मिला? (F4)', 'How was it paid? (F4)')}
      </p>
      <div ref={modesRef} role="group" aria-labelledby="billing-pay-label" className="grid grid-cols-3 gap-2">
        {MODES.map(([mode, label, labelHi, labelEn]) => (
          <Button
            key={mode}
            tone={value.mode === mode ? 'primary' : 'secondary'}
            aria-pressed={value.mode === mode}
            className="min-h-[52px] px-2"
            data-sarthi-id={`billing.pay_${mode}`}
            onClick={() => onChange({ ...value, mode })}
          >
            {pick(uiLang, label, labelHi, labelEn)}
          </Button>
        ))}
      </div>

      <div className="grid grid-cols-[repeat(auto-fit,minmax(8rem,1fr))] gap-3">
        <DecimalInput
          label={pick(uiLang, 'Abhi kitna diya? ₹', 'अभी कितना दिया? ₹', 'Amount received (₹)')}
          hint={
            value.mode === 'udhaar'
              ? pick(uiLang, 'Khaali = abhi kuch nahi diya', 'खाली = अभी कुछ नहीं दिया', 'Blank = nothing paid now')
              : pick(uiLang, 'Khaali = poora de diya', 'खाली = पूरा दे दिया', 'Blank = paid in full')
          }
          data-sarthi-id="billing.given"
          places={2}
          value={value.given}
          onValue={(given) => onChange({ ...value, given })}
        />
        <Input
          ref={nameRef}
          label={
            money.due > 0
              ? pick(uiLang, 'Grahak ka naam (zaroori)', 'ग्राहक का नाम (ज़रूरी)', 'Customer name (required)')
              : pick(uiLang, 'Grahak ka naam', 'ग्राहक का नाम', 'Customer name')
          }
          hint={oldDue > 0 ? pick(uiLang, `Purana udhaar: ${rupees(oldDue)}`, `पुराना उधार: ${rupees(oldDue)}`, `Previous due: ${rupees(oldDue)}`) : undefined}
          data-sarthi-id="billing.customer"
          list="billing-customers-list"
          autoComplete="off"
          required={money.due > 0}
          value={value.customer}
          onChange={(e) => onChange({ ...value, customer: e.target.value })}
        />
        <datalist id="billing-customers-list">
          {suggestions.map((name) => {
            const due = dueOf.get(name.toLowerCase()) ?? 0;
            return (
              <option key={name} value={name}>
                {due > 0 && pick(uiLang, `Udhaar ${rupees(due)}`, `उधार ${rupees(due)}`, `Due ${rupees(due)}`)}
              </option>
            );
          })}
        </datalist>
      </div>

      {money.due > 0 && (
        <p role="status" className="font-semibold">
          {pick(uiLang, `Khate mein jayega: ${rupees(money.due / 100)}`, `खाते में जाएगा: ${rupees(money.due / 100)}`, `Added to credit book: ${rupees(money.due / 100)}`)}
        </p>
      )}
      {money.extra > 0 && value.mode === 'cash' && (
        <p role="status" className="font-semibold">
          {pick(uiLang, `Wapas dein: ${rupees(money.extra / 100)}`, `वापस दें: ${rupees(money.extra / 100)}`, `Change to return: ${rupees(money.extra / 100)}`)}
        </p>
      )}
    </div>
  );
}
