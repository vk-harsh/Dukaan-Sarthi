import { useEffect, useState } from 'react';
import type { MaalFocus } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { pick } from '../../ui/kit';
import { PurchaseTab } from './PurchaseTab';
import { StockTab } from './StockTab';
import { SuppliersTab } from './SuppliersTab';

const TABS = [
  { id: 'stock', hinglish: 'Stock', hi: 'स्टॉक', en: 'Stock' },
  { id: 'purchase', hinglish: 'Maal aaya', hi: 'माल आया', en: 'Record Purchase' },
  { id: 'suppliers', hinglish: 'Supplier', hi: 'सप्लायर', en: 'Suppliers' },
] as const;

/** Products, stock, purchases and suppliers. `focus` opens a tab with some products already chosen. */
export function MaalScreen({ role, uiLang, focus }: { role: 'owner' | 'staff'; uiLang: UILanguage; focus?: MaalFocus }) {
  const [open, setOpen] = useState<MaalFocus>(focus ?? {});
  // Compared by value, so a parent that passes a fresh object on every render does not reset the tab.
  useEffect(() => setOpen(focus ?? {}), [focus?.tab, focus?.product_ids?.join()]);

  useEffect(() => {
    const openTab = (e: Event) => {
      const wanted = TABS.find((item) => item.id === (e as CustomEvent<{ tab?: string }>).detail?.tab);
      if (!wanted) return;
      e.preventDefault();
      setOpen({ tab: wanted.id });
    };
    window.addEventListener('sarthi:shop-tab', openTab);
    return () => window.removeEventListener('sarthi:shop-tab', openTab);
  }, []);

  if (role === 'staff') {
    return (
      <div data-sarthi-id="maal.screen">
        <StockTab key="staff" isOwner={false} uiLang={uiLang} focusIds={open.product_ids} />
      </div>
    );
  }
  const tab = open.tab ?? 'stock';
  const focusKey = open.product_ids?.join() ?? '';
  return (
    <div data-sarthi-id="maal.screen" className="space-y-4">
      <nav aria-label={pick(uiLang, 'Maal ke hisse', 'माल के हिस्से', 'Inventory sections')} className="flex flex-wrap gap-2">
        {TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            data-sarthi-id={`maal.tab.${item.id}`}
            aria-current={tab === item.id ? 'page' : undefined}
            onClick={() => setOpen({ tab: item.id })}
            className={`min-h-[44px] rounded-lg border px-4 text-base font-semibold ${
              tab === item.id
                ? 'border-brand-600 bg-brand-600 text-white'
                : 'border-slate-300 bg-white text-slate-800 hover:bg-slate-50 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100'
            }`}
          >
            {pick(uiLang, item.hinglish, item.hi, item.en)}
          </button>
        ))}
      </nav>
      {tab === 'stock' && <StockTab key={focusKey} isOwner uiLang={uiLang} focusIds={open.product_ids} />}
      {tab === 'purchase' && <PurchaseTab key={focusKey} uiLang={uiLang} focusIds={open.product_ids} />}
      {tab === 'suppliers' && <SuppliersTab uiLang={uiLang} />}
    </div>
  );
}
