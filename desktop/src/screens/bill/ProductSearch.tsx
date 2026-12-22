import { Dispatch, KeyboardEvent, RefObject, SetStateAction, useEffect, useMemo, useState } from 'react';
import type { CatalogItem } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { Button, Card, Empty, Input, pick, rupees } from '../../ui/kit';
import type { LooseLine } from './lines';
import { LooseItem } from './LooseItem';
import { findProducts, indexCatalog } from './search';

interface Props {
  catalog: CatalogItem[] | null;
  uiLang: UILanguage;
  searchRef: RefObject<HTMLInputElement>;
  /** Scans made before the list has opened. The bill keeps them, because it cannot be saved without them. */
  early: string[];
  setEarly: Dispatch<SetStateAction<string[]>>;
  onAdd: (item: CatalogItem, quantity: number) => void;
  onAddLoose: (item: LooseLine) => void;
}

export function ProductSearch({ catalog, uiLang, searchRef, early, setEarly, onAdd, onAddLoose }: Props) {
  const [text, setText] = useState('');
  const [looseName, setLooseName] = useState<string | null>(null);
  const index = useMemo(() => indexCatalog(catalog ?? []), [catalog]);
  const found = useMemo(() => findProducts(index, text), [index, text]);

  const add = (item: CatalogItem) => {
    onAdd(item, found.quantity);
    searchRef.current?.focus();
  };

  // Scans made before the list has opened are kept and added when it does.
  const [missed, setMissed] = useState<string[]>([]);
  useEffect(() => {
    if (!catalog || early.length === 0) return;
    setEarly([]);
    setMissed(
      early.filter((scan) => {
        const { items, quantity } = findProducts(index, scan);
        if (items.length > 0) onAdd(items[0], quantity);
        return items.length === 0;
      })
    );
  }, [catalog, early, index, onAdd, setEarly]);

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key !== 'Enter' || !text.trim()) return;
    setMissed([]);
    if (catalog === null) {
      setEarly((all) => [...all, text.trim()]);
      setText('');
      return;
    }
    if (found.items.length > 0) {
      add(found.items[0]);
      setText('');
    } else {
      e.currentTarget.select(); // the next scan replaces the unknown one
    }
  };

  return (
    <Card className="self-start">
      <Input
        ref={searchRef}
        label={pick(uiLang, 'Maal dhoondein ya barcode scan karein (F2)', 'माल ढूँढें या बारकोड स्कैन करें (F2)', 'Search items or scan barcode (F2)')}
        hint={pick(uiLang, 'Enter dabate hi jud jayega. Jaise: 2.5 chini', 'Enter दबाते ही जुड़ जाएगा। जैसे: 2.5 chini', 'Press Enter to add. Example: 2.5 sugar')}
        data-sarthi-id="billing.search"
        autoComplete="off"
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={onKeyDown}
      />

      <div className="mt-3 grid grid-cols-[repeat(auto-fill,minmax(8rem,1fr))] gap-2">
        {found.items.map((p) => (
          <button
            key={p.product_id ?? p.product_name}
            type="button"
            onClick={() => add(p)}
            className="flex min-h-[64px] flex-col justify-between rounded-lg border border-slate-300 bg-white px-3 py-2 text-left hover:bg-slate-50 dark:border-slate-600 dark:bg-slate-800 dark:hover:bg-slate-700"
          >
            <span className="max-w-full break-words font-medium">
              {found.quantity !== 1 && `${found.quantity} × `}
              {p.product_name}
            </span>
            <span className="flex w-full flex-wrap justify-between gap-x-2 text-sm text-slate-600 dark:text-slate-400">
              <span className="font-semibold text-slate-900 dark:text-slate-100">{rupees(p.unit_price)}</span>
              {p.stock !== null && (
                <span>
                  {pick(uiLang, 'Stock', 'स्टॉक', 'Stock')}: {p.stock}
                </span>
              )}
            </span>
          </button>
        ))}
      </div>

      {catalog === null && <Empty>{pick(uiLang, 'Maal ki list khul rahi hai...', 'माल की लिस्ट खुल रही है...', 'Loading inventory…')}</Empty>}
      {early.length > 0 && (
        <p role="status" className="py-2">
          {pick(uiLang, 'List khulte hi judenge', 'लिस्ट खुलते ही जुड़ेंगे', 'Waiting for the list, then added')}: {early.join(', ')}
        </p>
      )}
      {missed.length > 0 && (
        <p role="alert" className="py-2 font-semibold text-amber-800 dark:text-amber-300">
          {pick(uiLang, 'List mein nahi mile, bill mein nahi jude', 'लिस्ट में नहीं मिले, बिल में नहीं जुड़े', 'Not in inventory, not on the bill')}: {missed.join(', ')}
        </p>
      )}
      {catalog && found.items.length === 0 && (
        <p role="status" className="py-3">
          {text.trim()
            ? pick(uiLang, `"${text.trim()}" list mein nahi mila.`, `"${text.trim()}" लिस्ट में नहीं मिला।`, `"${text.trim()}" was not found in inventory.`)
            : pick(
                uiLang,
                'Abhi maal ki list khaali hai. Neeche se jodkar bhi bill ban jayega.',
                'अभी माल की लिस्ट खाली है। नीचे से जोड़कर भी बिल बन जाएगा।',
                'No inventory items yet. You can still add an unlisted item below.'
              )}
        </p>
      )}

      <div className="mt-3">
        {looseName === null ? (
          <Button data-sarthi-id="billing.loose_open" onClick={() => setLooseName(found.items.length ? '' : text.trim())}>
            {pick(uiLang, '+ Jo list mein nahi hai, woh jodein', '+ जो लिस्ट में नहीं है, वह जोड़ें', '+ Add unlisted item')}
          </Button>
        ) : (
          <LooseItem
            initialName={looseName}
            uiLang={uiLang}
            onAdd={(item) => {
              onAddLoose(item);
              setText('');
              setLooseName(null);
              searchRef.current?.focus();
            }}
            onClose={() => setLooseName(null)}
          />
        )}
      </div>
    </Card>
  );
}
