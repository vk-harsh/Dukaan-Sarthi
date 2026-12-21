import type { StockItem } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { pick, rupees } from '../../ui/kit';
import { daysText, needsOrder, stateLabel, stockCount } from './stockWords';

const FULL_BAR_DAYS = 30;

interface Props {
  item: StockItem;
  uiLang: UILanguage;
  roughAdvice: boolean;
  selected: boolean;
  onSelect?: (id: number) => void; // missing for staff
  onOpen?: (id: number) => void;
}

export function StockRow({ item, uiLang, roughAdvice, selected, onSelect, onOpen }: Props) {
  // Red is only for a product that really sells and is gone.
  const urgent = item.status === 'out' && item.avg_daily_sales > 0 && !roughAdvice;
  const stateColor = urgent
    ? 'text-red-700 dark:text-red-300'
    : needsOrder(item)
      ? 'text-amber-800 dark:text-amber-300'
      : 'text-slate-700 dark:text-slate-300';
  const details = (
    <span className="block text-sm text-slate-600 dark:text-slate-400">
      {item.category && `${item.category} · `}
      {item.unit_price > 0 ? rupees(item.unit_price) : pick(uiLang, 'Daam nahi likha', 'दाम नहीं लिखा', 'Price not set')}
    </span>
  );

  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-slate-200 py-2 dark:border-slate-700">
      {onSelect && (
        <span className="flex h-11 w-8 items-center justify-center">
          {needsOrder(item) && (
            <input
              type="checkbox"
              data-sarthi-id="maal.stock.select"
              aria-label={pick(uiLang, `${item.product_name} order list mein`, `${item.product_name} ऑर्डर लिस्ट में`, `Select ${item.product_name} for order list`)}
              checked={selected}
              onChange={() => onSelect(item.id)}
              className="h-6 w-6"
            />
          )}
        </span>
      )}
      <div className="min-w-[11rem] flex-1">
        {onOpen ? (
          <button
            type="button"
            data-sarthi-id="maal.stock.open"
            data-product-id={item.id}
            onClick={() => onOpen(item.id)}
            className="min-h-[44px] w-full text-left"
          >
            <span className="block break-words font-semibold text-brand-700 dark:text-brand-300">{item.product_name}</span>
            {details}
          </button>
        ) : (
          <>
            <span className="block break-words font-semibold">{item.product_name}</span>
            {details}
          </>
        )}
      </div>
      <div className="w-44">
        {item.days_left !== null && (
          <div aria-hidden="true" className="mb-1 h-2 rounded bg-slate-200 dark:bg-slate-700">
            <div
              className={`h-2 rounded ${needsOrder(item) ? 'bg-amber-500' : 'bg-brand-600'}`}
              style={{ width: `${Math.min(100, (item.days_left / FULL_BAR_DAYS) * 100)}%` }}
            />
          </div>
        )}
        {item.stock !== null && daysText(item, uiLang)}
      </div>
      <div className="w-20 text-right font-semibold tabular-nums">{stockCount(item)}</div>
      <div className={`w-28 font-semibold ${stateColor}`}>{stateLabel(item.status, uiLang)}</div>
    </li>
  );
}
