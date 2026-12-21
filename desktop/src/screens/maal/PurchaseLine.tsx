import { useState } from 'react';
import type { Product } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { Button, pick, rupees } from '../../ui/kit';
import { Combo } from './Combo';
import { FIELD } from './fieldStyle';
import { findProducts, type Cell, type CheckedLine, type Line } from './purchaseDraft';

// On a narrow screen the numbers move below the name, in the heading and in every line alike.
export const LINE = 'flex flex-wrap gap-2';
export const NAME = 'min-w-[12rem] flex-1';
export const NUMBERS = 'ml-auto grid grid-cols-[5rem_6rem_4.5rem_6.5rem_2.75rem] gap-2';

interface Props {
  checked: CheckedLine;
  products: Product[];
  showWrong: boolean;
  uiLang: UILanguage;
  onChange: (change: Partial<Line>) => void;
  onEnter: (from: Cell, text: string) => void;
  onRemove: () => void;
}

export function PurchaseLine({ checked, products, showWrong, uiLang, onChange, onEnter, onRemove }: Props) {
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const { line, product, lossMaking, price, wrong } = checked;
  const [typing, setTyping] = useState(false);
  const named = line.name.trim() !== '' && !typing;
  const isNew = named && !product;
  const askPrice = isNew || line.price !== '' || lossMaking;

  const cell = (key: Exclude<Cell, 'name'>, label: string, value: string) => (
    <input
      aria-label={label}
      aria-invalid={showWrong && wrong === key}
      inputMode="decimal"
      data-sarthi-id={`maal.purchase.line.${key}`}
      data-cell={`${line.id}.${key}`}
      value={value}
      onFocus={(e) => e.target.select()}
      onChange={(e) => onChange({ [key]: e.target.value })}
      onKeyDown={(e) => {
        if (e.key !== 'Enter') return;
        e.preventDefault();
        onEnter(key, value);
      }}
      className={`${FIELD} min-h-[44px] scroll-mb-48 px-2 text-right aria-[invalid=true]:border-red-600`}
    />
  );

  const facts = product && !typing && [
    product.cost_price != null && t(`Purana kharid daam ${rupees(product.cost_price)}`, `पुराना खरीद दाम ${rupees(product.cost_price)}`, `Previous cost ${rupees(product.cost_price)}`),
    t(`Bechte hain ${rupees(product.unit_price)}`, `बेचते हैं ${rupees(product.unit_price)}`, `Selling price ${rupees(product.unit_price)}`),
  ];

  return (
    <li className="border-t border-slate-200 py-2 dark:border-slate-700">
      <div className={LINE}>
        <Combo
          className={NAME}
          label={t('Maal', 'माल', 'Item')}
          hideLabel
          value={line.name}
          choices={findProducts(products, line.name).map((p) => ({
            label: p.product_name,
            hint: p.cost_price != null ? t(`kharid ${rupees(p.cost_price)}`, `खरीद ${rupees(p.cost_price)}`, `cost ${rupees(p.cost_price)}`) : undefined,
          }))}
          newLabel={line.name.trim() && !product ? t(`+ "${line.name.trim()}" naya maal`, `+ "${line.name.trim()}" नया माल`, `+ Add "${line.name.trim()}"`) : undefined}
          sarthiId="maal.purchase.line.name"
          cell={`${line.id}.name`}
          onChange={(name) => onChange({ name })}
          onEnter={(text) => onEnter('name', text)}
          onTyping={setTyping}
        />
        <div className={NUMBERS}>
          {cell('quantity', t('Kitna', 'कितना', 'Qty'), line.quantity)}
          {cell('cost', t('Ek ka daam', 'एक का दाम', 'Unit cost'), line.cost)}
          {cell('gst', 'GST %', line.gst ?? (product ? String(product.gst_rate) : ''))}
          <output className="self-center text-right font-semibold tabular-nums">{rupees(checked.totalPaise / 100)}</output>
          <Button className="!px-0" data-sarthi-id="maal.purchase.line.remove" aria-label={t('Yeh line hatayein', 'यह लाइन हटाएँ', 'Remove line')} onClick={onRemove}>
            ✕
          </Button>
        </div>
      </div>
      <div className="mt-1 space-y-1 text-sm text-slate-700 dark:text-slate-300">
        {facts && <p>{facts.filter(Boolean).join(' · ')}</p>}
        {line.barcode && !product && (
          <p>{t(`Naya barcode ${line.barcode}: maal ka naam likhiye`, `नया बारकोड ${line.barcode}: माल का नाम लिखिए`, `New barcode ${line.barcode}: enter the item name`)}</p>
        )}
        {lossMaking && (
          <p role="status" className="text-base font-semibold text-amber-800 dark:text-amber-300">
            {t(
              `Dhyan dein: kharid ka daam bechne ke daam (${rupees(price)}) ke barabar ya zyada hai. Bechne ka daam badhayein?`,
              `ध्यान दें: खरीद का दाम बेचने के दाम (${rupees(price)}) के बराबर या ज़्यादा है। बेचने का दाम बढ़ाएँ?`,
              `Note: cost price is equal to or higher than selling price (${rupees(price)}). Update the selling price?`
            )}
          </p>
        )}
        {askPrice && (
          <label className="flex flex-wrap items-center gap-3 text-base">
            {isNew
              ? t('Naya maal hai. Kitne mein bechenge (₹)?', 'नया माल है। कितने में बेचेंगे (₹)?', 'New item. Selling price (₹)?')
              : t('Naya bechne ka daam (₹)', 'नया बेचने का दाम (₹)', 'New selling price (₹)')}
            <span className="w-28">{cell('price', t('Bechne ka daam', 'बेचने का दाम', 'Selling price'), line.price)}</span>
          </label>
        )}
      </div>
    </li>
  );
}
