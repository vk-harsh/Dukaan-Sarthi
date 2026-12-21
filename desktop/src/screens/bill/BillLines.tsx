import type { KeyboardEvent } from 'react';
import { FiMinus, FiPlus, FiTrash2 } from 'react-icons/fi';
import type { PackField } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { Button, Empty, pick, rupees } from '../../ui/kit';
import { PackFields } from '../packs/PackFields';
import { DecimalInput } from './DecimalInput';
import { CartLine, lineProblem, lineWarnings, num, stepQuantity, toMoneyLine } from './lines';
import { lineTotals } from './money';

interface Props {
  lines: CartLine[];
  billFields: PackField[];
  gstInclusive: boolean;
  uiLang: UILanguage;
  onChange: (id: number, patch: Partial<CartLine>) => void;
  onRemove: (id: number) => void;
  onDone: () => void;
}

export function BillLines({ lines, billFields, gstInclusive, uiLang, onChange, onRemove, onDone }: Props) {
  if (lines.length === 0) {
    return <Empty>{pick(uiLang, 'Bill khaali hai. Maal dhoondkar jodein.', 'बिल खाली है। माल ढूँढकर जोड़ें।', 'Bill is empty. Search and add items.')}</Empty>;
  }

  // Enter in any box of the bill, such as a scan into the IMEI box, goes back to the search.
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'Enter' && e.target instanceof HTMLInputElement) onDone();
  };

  return (
    <ul onKeyDown={onKeyDown} className="divide-y divide-slate-200 dark:divide-slate-700">
      {lines.map((line) => {
        const total = lineTotals(toMoneyLine(line), gstInclusive).total;
        const problem = lineProblem(line, lines, gstInclusive, uiLang);
        const notes = [...(problem ? [problem] : []), ...lineWarnings(line, uiLang)];
        return (
          <li key={line.id} data-sarthi-id="billing.line" className="py-3 first:pt-0">
            <div className="flex items-start justify-between gap-2">
              <span className="min-w-0 break-words pt-2 font-medium">{line.product_name}</span>
              <span className="flex shrink-0 items-center gap-1">
                <strong className="whitespace-nowrap">{rupees(total / 100)}</strong>
                <Button
                  className="w-11 px-0"
                  aria-label={pick(uiLang, `${line.product_name} hatayein`, `${line.product_name} हटाएँ`, `Remove ${line.product_name}`)}
                  onClick={() => {
                    onRemove(line.id);
                    onDone();
                  }}
                >
                  <FiTrash2 aria-hidden />
                </Button>
              </span>
            </div>
            <div className="mt-1 flex flex-wrap items-end gap-2">
              <div className="flex items-end gap-1">
                <Button
                  className="w-11 px-0"
                  aria-label={pick(uiLang, `${line.product_name} ek kam`, `${line.product_name} एक कम`, `Decrease ${line.product_name} quantity`)}
                  disabled={num(line.quantity) <= 1}
                  onClick={() => onChange(line.id, { quantity: stepQuantity(line, -1) })}
                >
                  <FiMinus aria-hidden />
                </Button>
                <DecimalInput
                  className="w-24"
                  label={`${pick(uiLang, 'Kitna', 'कितना', 'Qty')}${line.unit ? ` (${line.unit})` : ''}`}
                  data-sarthi-id="billing.line_quantity"
                  places={3}
                  value={line.quantity}
                  onValue={(quantity) => onChange(line.id, { quantity })}
                />
                <Button
                  className="w-11 px-0"
                  aria-label={pick(uiLang, `${line.product_name} ek aur`, `${line.product_name} एक और`, `Increase ${line.product_name} quantity`)}
                  onClick={() => onChange(line.id, { quantity: stepQuantity(line, 1) })}
                >
                  <FiPlus aria-hidden />
                </Button>
              </div>
              <DecimalInput
                className="w-24"
                label={pick(uiLang, 'Rate ₹', 'रेट ₹', 'Price (₹)')}
                data-sarthi-id="billing.line_rate"
                places={2}
                value={line.rate}
                onValue={(rate) => onChange(line.id, { rate })}
              />
              <DecimalInput
                className="w-20"
                label={pick(uiLang, 'Chhoot %', 'छूट %', 'Discount %')}
                data-sarthi-id="billing.line_discount"
                places={2}
                value={line.discount}
                onValue={(discount) => onChange(line.id, { discount })}
              />
              <PackFields
                fields={billFields}
                value={line.attributes}
                onChange={(attributes) => onChange(line.id, { attributes })}
                uiLang={uiLang}
              />
            </div>
            {notes.map((note) => (
              <p key={note} role="status" className="mt-1 font-medium text-amber-800 dark:text-amber-300">
                {note}
              </p>
            ))}
          </li>
        );
      })}
    </ul>
  );
}
