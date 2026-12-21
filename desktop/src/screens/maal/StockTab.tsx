import { useEffect, useMemo, useRef, useState } from 'react';
import type { StockItem, StockState, StockStatus } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { Button, Card, Empty, Input, Notice, pick } from '../../ui/kit';
import { AddProduct } from './AddProduct';
import { ImportPanel } from './ImportPanel';
import { LoadState } from './LoadState';
import { OrderList } from './OrderList';
import { ProductPanel } from './ProductPanel';
import { StockRow } from './StockRow';
import { byAttention, needsOrder, stateLabel } from './stockWords';
import { useLoad } from './useLoad';

const PAGE = 50;
const CHIPS: StockState[] = ['out', 'low', 'slow', 'ok', 'untracked'];

type View = { name: 'list' } | { name: 'product'; id: number } | { name: 'add'; typed: string } | { name: 'import' } | { name: 'order' };

export function StockTab({ isOwner, uiLang, focusIds }: { isOwner: boolean; uiLang: UILanguage; focusIds?: number[] }) {
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const { data, error, reload } = useLoad<StockStatus>('/api/stock/status');
  const [view, setView] = useState<View>({ name: 'list' });
  const [onlyIds, setOnlyIds] = useState(focusIds?.length ? focusIds : null);
  const [query, setQuery] = useState('');
  const [chip, setChip] = useState<StockState | null>(null);
  const [shown, setShown] = useState(PAGE);
  const [picked, setPicked] = useState<Set<number> | null>(null);
  const [message, setMessage] = useState('');
  const returnTo = useRef<number | 'search' | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  const sorted = useMemo(() => [...(data?.items ?? [])].sort(byAttention), [data]);
  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    const matches = (i: StockItem) =>
      i.product_name.toLowerCase().includes(q) || i.sku.toLowerCase().includes(q) || (i.barcode ?? '').toLowerCase().includes(q);
    return sorted.filter((i) => (!onlyIds || onlyIds.includes(i.id)) && (!chip || i.status === chip) && (!q || matches(i)));
  }, [sorted, query, chip, onlyIds]);
  // Products sent by another screen start ticked, until the owner changes the ticks. Restocked ones drop out.
  const selected = useMemo(() => {
    const ticked = picked ?? new Set(focusIds);
    return new Set(sorted.filter((i) => ticked.has(i.id) && needsOrder(i)).map((i) => i.id));
  }, [picked, sorted, focusIds]);

  // Coming back from a product puts the cursor where the owner left it.
  useEffect(() => {
    if (view.name !== 'list' || returnTo.current === null) return;
    const row = listRef.current?.querySelector<HTMLElement>(`[data-product-id="${returnTo.current}"]`);
    (row ?? searchRef.current)?.focus();
    returnTo.current = null;
  }, [view]);

  if (!data) return <LoadState error={error} retry={reload} uiLang={uiLang} />;

  const openView = (next: View, from: number | 'search' = 'search') => {
    returnTo.current = from;
    setMessage('');
    setView(next);
  };
  const back = (text = '') => {
    setMessage(text);
    setView({ name: 'list' });
  };
  const saved = (text: string) => {
    void reload();
    back(text);
  };

  if (view.name === 'product') {
    const item = data.items.find((i) => i.id === view.id);
    if (item) return <ProductPanel item={item} uiLang={uiLang} onBack={() => back()} onChanged={reload} onRemoved={saved} />;
  }
  if (view.name === 'add') {
    return <AddProduct typed={view.typed} uiLang={uiLang} onBack={() => back()} onSaved={saved} />;
  }
  if (view.name === 'import') return <ImportPanel uiLang={uiLang} onBack={() => back()} onImported={reload} />;
  if (view.name === 'order') {
    const items = sorted.filter((i) => selected.has(i.id));
    return <OrderList items={items} roughAdvice={data.low_confidence} uiLang={uiLang} onBack={() => back()} />;
  }

  const narrow = (change: () => void) => {
    change();
    setShown(PAGE);
  };
  const toggle = (id: number) => {
    const next = new Set(selected);
    if (!next.delete(id)) next.add(id);
    setPicked(next);
  };
  const openSearched = () => {
    const q = query.trim().toLowerCase();
    const exact = sorted.find((i) => i.barcode?.toLowerCase() === q || i.sku.toLowerCase() === q || i.product_name.toLowerCase() === q);
    const found = exact ?? (visible.length === 1 ? visible[0] : undefined);
    if (q && found) openView({ name: 'product', id: found.id });
  };

  const orderCount = data.counts.out + data.counts.low;
  const orderable = visible.filter(needsOrder);
  const addButton = (
    <Button tone="primary" data-sarthi-id="maal.stock.add" onClick={() => openView({ name: 'add', typed: '' })}>
      {t('Naya maal jodein', 'नया माल जोड़ें', 'Add item')}
    </Button>
  );
  const importButton = (
    <Button data-sarthi-id="maal.stock.import" onClick={() => openView({ name: 'import' })}>
      {t('File se laayein', 'फ़ाइल से लाएँ', 'Import file')}
    </Button>
  );

  if (data.items.length === 0) {
    return (
      <Card>
        {message && <Notice kind="good">{message}</Notice>}
        <Empty
          action={
            isOwner && (
              <div className="flex flex-wrap justify-center gap-2">
                {addButton}
                {importButton}
              </div>
            )
          }
        >
          {isOwner
            ? t(
                'Abhi koi maal nahi hai. Pehla maal jodiye, phir bill aur stock apne aap chalega.',
                'अभी कोई माल नहीं है। पहला माल जोड़िए, फिर बिल और स्टॉक अपने आप चलेगा।',
                'No inventory items yet. Add your first item to track billing and stock automatically.'
              )
            : t(
                'Abhi koi maal nahi hai. Malik maal jodenge to yahan dikhega.',
                'अभी कोई माल नहीं है। मालिक माल जोड़ेंगे तो यहाँ दिखेगा।',
                'No inventory items yet. Items added by the owner will appear here.'
              )}
        </Empty>
      </Card>
    );
  }

  return (
    <div ref={listRef} className="space-y-4">
      {message && <Notice kind="good">{message}</Notice>}
      {Boolean(error) && <LoadState error={error} retry={reload} uiLang={uiLang} />}
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p>
            <span className="mr-2 text-3xl font-bold">{orderCount}</span>
            {orderCount
              ? t('maal mangwana hai', 'माल मँगवाना है', orderCount === 1 ? 'item needs reordering' : 'items need reordering')
              : t('maal kam hai. Sab theek chal raha hai.', 'माल कम है। सब ठीक चल रहा है।', 'items low. Everything looks good.')}
          </p>
          {isOwner && (
            <div className="flex flex-wrap gap-2">
              {addButton}
              {importButton}
            </div>
          )}
        </div>
        {data.low_confidence && (
          <p className="mt-2 text-slate-700 dark:text-slate-300">
            {data.basis_days === 0
              ? t(
                  'Abhi koi bill nahi bana. Bill banne lagenge to pata chalega maal kitne din chalega.',
                  'अभी कोई बिल नहीं बना। बिल बनने लगेंगे तो पता चलेगा माल कितने दिन चलेगा।',
                  'No bills yet. Once billing starts, you will see how many days each item will last.'
                )
              : t(
                  `Abhi sirf ${data.basis_days} din ke bill hain, isliye din ka andaza kachcha hai. 14 din ke bill hone par pakka hoga.`,
                  `अभी सिर्फ़ ${data.basis_days} दिन के बिल हैं, इसलिए दिन का अंदाज़ा कच्चा है। 14 दिन के बिल होने पर पक्का होगा।`,
                  `Only ${data.basis_days} days of bills so far, so days-left estimates are rough. Estimates improve after 14 days.`
                )}
          </p>
        )}
      </Card>
      <Card>
        <Input
          ref={searchRef}
          type="search"
          data-sarthi-id="maal.stock.search"
          label={t('Maal dhundein: naam, SKU ya barcode scan', 'माल ढूँढें: नाम, SKU या बारकोड स्कैन', 'Search inventory: name, SKU, or barcode')}
          value={query}
          onChange={(e) => narrow(() => setQuery(e.target.value))}
          onKeyDown={(e) => {
            if (e.key !== 'Enter' || !isOwner) return;
            e.preventDefault(); // or the same Enter would press the button that gets the cursor next
            openSearched();
          }}
        />
        <div role="group" aria-label={t('Stock ki haalat', 'स्टॉक की हालत', 'Stock status filter')} className="mt-3 flex flex-wrap gap-2">
          <Chip id="all" on={!chip} onClick={() => narrow(() => setChip(null))}>
            {t('Sab', 'सब', 'All')} ({data.items.length})
          </Chip>
          {CHIPS.filter((s) => data.counts[s] > 0).map((s) => (
            <Chip key={s} id={s} on={chip === s} onClick={() => narrow(() => setChip(chip === s ? null : s))}>
              {stateLabel(s, uiLang)} ({data.counts[s]})
            </Chip>
          ))}
        </div>
        {onlyIds && (
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <span>{t(`Sirf chune hue ${onlyIds.length} maal dikh rahe hain.`, `सिर्फ़ चुने हुए ${onlyIds.length} माल दिख रहे हैं।`, `Showing only ${onlyIds.length} selected items.`)}</span>
            <Button data-sarthi-id="maal.stock.show_all" onClick={() => narrow(() => setOnlyIds(null))}>
              {t('Sab dikhayein', 'सब दिखाएँ', 'Show all')}
            </Button>
          </div>
        )}
        {isOwner && orderable.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2">
            <Button data-sarthi-id="maal.stock.select_low" onClick={() => setPicked(new Set(selected.size ? [] : orderable.map((i) => i.id)))}>
              {selected.size ? t('Nishaan hatayein', 'निशान हटाएँ', 'Clear selection') : t('Sab kam maal chunein', 'सब कम माल चुनें', 'Select all low stock')}
            </Button>
            <Button data-sarthi-id="maal.stock.order_list" disabled={!selected.size} onClick={() => openView({ name: 'order' })}>
              {t('Order list', 'ऑर्डर लिस्ट', 'Order list')} ({selected.size})
            </Button>
          </div>
        )}
        {visible.length === 0 ? (
          <Empty
            action={
              isOwner &&
              query.trim() && (
                <Button data-sarthi-id="maal.stock.add_searched" onClick={() => openView({ name: 'add', typed: query.trim() })}>
                  {t(`"${query.trim()}" naya maal jodein`, `"${query.trim()}" नया माल जोड़ें`, `Add "${query.trim()}"`)}
                </Button>
              )
            }
          >
            {t('Aisa koi maal nahi mila.', 'ऐसा कोई माल नहीं मिला।', 'No matching items found.')}
          </Empty>
        ) : (
          <ul className="mt-3" data-sarthi-id="maal.stock.list">
            {visible.slice(0, shown).map((item) => (
              <StockRow
                key={item.id}
                item={item}
                uiLang={uiLang}
                roughAdvice={data.low_confidence}
                selected={selected.has(item.id)}
                onSelect={isOwner ? toggle : undefined}
                onOpen={isOwner ? (id) => openView({ name: 'product', id }, id) : undefined}
              />
            ))}
          </ul>
        )}
        {visible.length > shown && (
          <Button data-sarthi-id="maal.stock.more" className="mt-3 w-full" onClick={() => setShown(shown + PAGE)}>
            {t(`Aur dikhayein (${visible.length - shown} baaki)`, `और दिखाएँ (${visible.length - shown} बाकी)`, `Show more (${visible.length - shown} left)`)}
          </Button>
        )}
      </Card>
    </div>
  );
}

function Chip({ id, on, onClick, children }: { id: string; on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      data-sarthi-id={`maal.stock.filter.${id}`}
      aria-pressed={on}
      onClick={onClick}
      className={`min-h-[44px] rounded-full border px-4 text-base ${
        on
          ? 'border-brand-600 bg-brand-50 font-semibold text-brand-800 dark:bg-brand-900 dark:text-brand-100'
          : 'border-slate-300 bg-white text-slate-800 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100'
      }`}
    >
      {children}
    </button>
  );
}
