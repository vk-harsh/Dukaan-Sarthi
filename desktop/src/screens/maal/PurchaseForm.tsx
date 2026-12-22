import { useEffect, useMemo, useRef, useState } from 'react';
import type { Product, Purchase, Supplier } from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import { SAVE_SETTLED, type SettledSave } from '../../hooks/shopDrafts';
import { isUncertainSaveError, ownerSaveBlock, trackOwnerSave } from '../../hooks/usePendingSaves';
import { isSaveConflict, saveUnknownText, type UILanguage } from '../../i18n/strings';
import { Button, Card, Input, Notice, pick, rupees, Select } from '../../ui/kit';
import { Combo } from './Combo';
import { errorText, isBarcode, nameKey, newKey, parseNumber } from './format';
import {
  checkLine,
  findProducts,
  isBlank,
  isUntouched,
  loadPurchase,
  newLine,
  newPurchase,
  purchaseItem,
  storePurchase,
  type Cell,
  type Line,
  type PurchaseDraft,
} from './purchaseDraft';
import { LINE, NAME, NUMBERS, PurchaseLine } from './PurchaseLine';

interface Props {
  products: Product[];
  suppliers: Supplier[];
  focusIds?: number[];
  uiLang: UILanguage;
  onSaved: () => void;
}

const WRONG: Record<Cell, [string, string, string]> = {
  name: ['Maal ka naam likhiye.', 'माल का नाम लिखिए।', 'Enter the item name.'],
  quantity: ['Kitna aaya, likhiye.', 'कितना आया, लिखिए।', 'Enter the quantity received.'],
  cost: ['Ek ka kharid daam likhiye.', 'एक का खरीद दाम लिखिए।', 'Enter the purchase cost per unit.'],
  gst: ['GST 0 se 100 ke beech likhiye.', 'GST 0 से 100 के बीच लिखिए।', 'Enter GST between 0 and 100.'],
  price: ['Naye maal ka bechne ka daam likhiye.', 'नए माल का बेचने का दाम लिखिए।', 'Enter the selling price for the new item.'],
};

export function PurchaseForm({ products, suppliers, focusIds, uiLang, onSaved }: Props) {
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const { request } = useApi();
  const [unfinished] = useState(loadPurchase);
  const [draft, setDraft] = useState(
    () => unfinished ?? newPurchase(products.filter((p) => focusIds?.includes(p.id)).map((p) => p.product_name)),
  );
  const [cursor, setCursor] = useState({ cell: 'supplier' });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState(unfinished ? t('Aapka adhoora bill wapas khula hai.', 'आपका अधूरा बिल वापस खुला है।', 'Restored your unfinished purchase.') : '');
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => storePurchase(draft), [draft]);
  useEffect(() => box.current?.querySelector<HTMLElement>(`[data-cell="${cursor.cell}"]`)?.focus(), [cursor]);

  const byName = useMemo(() => new Map(products.map((p) => [nameKey(p.product_name), p])), [products]);
  const lines = draft.lines.map((line) => checkLine(line, byName, draft.gstIncluded));
  const total = lines.reduce((sum, l) => sum + l.totalPaise, 0) / 100;
  const part = draft.pay === 'part' ? parseNumber(draft.paid) : null;
  const paid = draft.pay === 'full' ? total : (part ?? 0);
  const supplier = suppliers.find((s) => nameKey(s.name) === nameKey(draft.supplier));
  const typedSupplier = nameKey(draft.supplier);

  const set = (change: Partial<PurchaseDraft>) => {
    setDraft((d) => ({ ...d, ...change }));
    setMessage('');
  };
  const setLine = (id: string, change: Partial<Line>) => {
    setDraft((d) => ({ ...d, lines: d.lines.map((l) => (l.id === id ? { ...l, ...change } : l)) }));
    setMessage('');
  };
  const go = (cell: string) => setCursor({ cell });

  const nextLine = (index: number) => {
    const next = draft.lines[index + 1] ?? newLine();
    if (!draft.lines[index + 1]) setDraft((d) => ({ ...d, lines: [...d.lines, next] }));
    go(`${next.id}.name`);
  };
  const enter = (index: number, from: Cell, text: string) => {
    const { line, product } = lines[index];
    if (from === 'name') {
      if (!text.trim()) return go('pay');
      if (isBarcode(text.trim()) && findProducts(products, text, 1).length === 0) {
        return setLine(line.id, { name: '', barcode: text.trim() });
      }
      return go(`${line.id}.quantity`);
    }
    if (from === 'quantity') return go(`${line.id}.cost`);
    if (from === 'cost' && !product && line.name.trim()) return go(`${line.id}.price`);
    nextLine(index);
  };
  const removeLine = (index: number) => {
    const left = draft.lines.filter((_, i) => i !== index);
    const next = left.length ? left : [newLine()];
    set({ lines: next });
    go(`${next[Math.min(index, next.length - 1)].id}.name`);
  };
  const startOver = () => {
    setDraft(newPurchase());
    setError('');
    go('supplier');
  };

  const filled = lines.filter((l) => !isBlank(l.line));
  const body = {
    supplier_name: draft.supplier.trim(),
    bill_no: draft.billNo.trim(),
    items: filled.map(purchaseItem),
    paid_amount: paid,
    payment_mode: draft.mode,
    cost_includes_gst: draft.gstIncluded,
  };
  const revision = JSON.stringify(body);

  // "Check records" found exactly what this form still shows. Anything else is left for the server to judge by the key.
  useEffect(() => {
    const settled = (e: Event) => {
      const saved = (e as CustomEvent<SettledSave>).detail;
      if (saved.kind !== 'purchase' || saved.key !== draft.key) return;
      if (saved.same && saved.revision === revision) startOver();
      onSaved();
    };
    window.addEventListener(SAVE_SETTLED, settled);
    return () => window.removeEventListener(SAVE_SETTLED, settled);
  });

  const save = async () => {
    const stop = (text: string, cell: string) => {
      setError(text);
      go(cell);
    };
    if (!draft.supplier.trim()) return stop(t('Supplier ka naam likhiye.', 'सप्लायर का नाम लिखिए।', 'Enter the supplier name.'), 'supplier');
    if (!filled.length) return stop(t('Kam se kam ek maal likhiye.', 'कम से कम एक माल लिखिए।', 'Add at least one item.'), `${draft.lines[0].id}.name`);
    const bad = filled.find((l) => l.wrong);
    if (bad?.wrong) return stop(`${bad.line.name.trim() || t('Khali line', 'खाली लाइन', 'Empty line')}: ${t(...WRONG[bad.wrong])}`, `${bad.line.id}.${bad.wrong}`);
    if (draft.pay === 'part' && !(part !== null && part >= 0 && part <= total)) {
      return stop(t(`Diya hua paisa 0 se ${rupees(total)} ke beech likhiye.`, `दिया हुआ पैसा 0 से ${rupees(total)} के बीच लिखिए।`, `Enter an amount paid between 0 and ${rupees(total)}.`), 'paid');
    }
    const blocked = ownerSaveBlock('purchase', draft.key, draft.supplier, uiLang);
    if (blocked) return setError(blocked);
    setSaving(true);
    setError('');
    const finish = trackOwnerSave('purchase', draft.key, draft.supplier.trim(), total, revision);
    try {
      const { purchase } = await request<{ purchase: Purchase & { idempotent_replay: boolean } }>('post', '/api/purchases', {
        ...body,
        confirmed: true,
        idempotency_key: draft.key,
      });
      finish();
      const due = rupees(Math.round((purchase.total - purchase.paid) * 100) / 100);
      setMessage(
        purchase.idempotent_replay
          ? t(
              `Yeh bill pehle hi save ho chuka tha: ${purchase.supplier_name}, ${rupees(purchase.total)}. Dobara nahi juda.`,
              `यह बिल पहले ही सेव हो चुका था: ${purchase.supplier_name}, ${rupees(purchase.total)}। दोबारा नहीं जुड़ा।`,
              `This purchase was already saved: ${purchase.supplier_name}, ${rupees(purchase.total)}. Not added again.`
            )
          : t(
              `Maal stock mein jud gaya. ${purchase.supplier_name} ka bill ${rupees(purchase.total)}, baaki ${due}.`,
              `माल स्टॉक में जुड़ गया। ${purchase.supplier_name} का बिल ${rupees(purchase.total)}, बाकी ${due}।`,
              `Stock updated. Purchase from ${purchase.supplier_name}: ${rupees(purchase.total)}, due ${due}.`
            ),
      );
      startOver();
      onSaved();
    } catch (e) {
      finish(e);
      if (isSaveConflict(e)) {
        setDraft((d) => ({ ...d, key: newKey('purchase') }));
        onSaved(); // the earlier version belongs in the lists on this screen
      }
      setError(isUncertainSaveError(e) ? saveUnknownText(uiLang) : errorText(e, uiLang));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card
      title={t('Maal aaya', 'माल आया', 'Record Purchase')}
      action={
        !isUntouched(draft) && (
          <Button data-sarthi-id="maal.purchase.clear" onClick={startOver}>
            {t('Form khali karein', 'फ़ॉर्म खाली करें', 'Clear form')}
          </Button>
        )
      }
    >
      <div ref={box} className="space-y-4">
        {message && <Notice kind="good">{message}</Notice>}
        <div className="grid grid-cols-2 gap-4">
          <Combo
            label={t('Supplier (kisse aaya)', 'सप्लायर (किससे आया)', 'Supplier')}
            hint={draft.supplier.trim() && !supplier ? t('Naya supplier jud jayega', 'नया सप्लायर जुड़ जाएगा', 'New supplier will be added') : undefined}
            value={draft.supplier}
            choices={suppliers
              .filter((s) => typedSupplier && nameKey(s.name).includes(typedSupplier))
              .slice(0, 6)
              .map((s) => ({ label: s.name, hint: s.balance_due > 0 ? t(`baaki ${rupees(s.balance_due)}`, `बाकी ${rupees(s.balance_due)}`, `due ${rupees(s.balance_due)}`) : undefined }))}
            newLabel={typedSupplier && !supplier ? t(`+ "${draft.supplier.trim()}" naya supplier`, `+ "${draft.supplier.trim()}" नया सप्लायर`, `+ Add "${draft.supplier.trim()}"`) : undefined}
            sarthiId="maal.purchase.supplier"
            cell="supplier"
            onChange={(text) => set({ supplier: text })}
            onEnter={(text) => text.trim() && go('bill_no')}
          />
          <Input
            label={t('Bill number (agar hai)', 'बिल नंबर (अगर है)', 'Bill number (optional)')}
            data-sarthi-id="maal.purchase.bill_no"
            data-cell="bill_no"
            value={draft.billNo}
            onChange={(e) => set({ billNo: e.target.value })}
            onKeyDown={(e) => e.key === 'Enter' && go(`${draft.lines[0].id}.name`)}
          />
        </div>

        <div>
          <div aria-hidden="true" className={`${LINE} mb-1 text-sm font-medium text-slate-700 dark:text-slate-300`}>
            <span className={NAME}>{t('Maal (naam ya barcode)', 'माल (नाम या बारकोड)', 'Item (name or barcode)')}</span>
            <div className={NUMBERS}>
              <span className="text-right">{t('Kitna', 'कितना', 'Qty')}</span>
              <span className="text-right">{t('Ek ka daam', 'एक का दाम', 'Unit cost')}</span>
              <span className="text-right">GST %</span>
              <span className="text-right">{t('Total', 'टोटल', 'Total')}</span>
              </div>
          </div>
          <ul>
            {lines.map((checked, index) => (
              <PurchaseLine
                key={checked.line.id}
                checked={checked}
                products={products}
                showWrong={error !== '' && !isBlank(checked.line)}
                uiLang={uiLang}
                onChange={(change) => setLine(checked.line.id, change)}
                onEnter={(from, text) => enter(index, from, text)}
                onRemove={() => removeLine(index)}
              />
            ))}
          </ul>
          <div className="mt-2 flex flex-wrap items-center gap-x-6 gap-y-2">
            <Button data-sarthi-id="maal.purchase.add_line" onClick={() => nextLine(draft.lines.length - 1)}>
              {t('+ Aur maal', '+ और माल', '+ Add item')}
            </Button>
            <label className="flex min-h-[44px] items-center gap-3">
              <input
                type="checkbox"
                className="h-6 w-6"
                data-sarthi-id="maal.purchase.gst_included"
                checked={draft.gstIncluded}
                onChange={(e) => set({ gstIncluded: e.target.checked })}
              />
              {t('GST daam mein shamil hai', 'GST दाम में शामिल है', 'GST included in cost')}
            </label>
          </div>
        </div>

        <div className="sticky bottom-0 z-10 space-y-3 border-t border-slate-200 bg-white py-3 dark:border-slate-700 dark:bg-slate-900">
          {error && <Notice kind="error">{error}</Notice>}
          <div className="flex flex-wrap items-end gap-4">
            <Select
              label={t('Abhi kitna diya', 'अभी कितना दिया', 'Paid now')}
              className="w-52"
              data-sarthi-id="maal.purchase.pay"
              data-cell="pay"
              value={draft.pay}
              onChange={(e) => set({ pay: e.target.value as PurchaseDraft['pay'] })}
            >
              <option value="none">{t('Abhi kuch nahi', 'अभी कुछ नहीं', 'Nothing paid')}</option>
              <option value="part">{t('Thoda diya', 'थोड़ा दिया', 'Partially paid')}</option>
              <option value="full">{t('Poora diya', 'पूरा दिया', 'Paid in full')}</option>
            </Select>
            {draft.pay === 'part' && (
              <Input
                label={t('Diya (₹)', 'दिया (₹)', 'Amount paid (₹)')}
                className="w-32"
                inputMode="decimal"
                data-sarthi-id="maal.purchase.paid"
                data-cell="paid"
                value={draft.paid}
                onChange={(e) => set({ paid: e.target.value })}
              />
            )}
            {draft.pay !== 'none' && (
              <Select
                label={t('Kaise diya', 'कैसे दिया', 'Payment method')}
                className="w-32"
                data-sarthi-id="maal.purchase.mode"
                value={draft.mode}
                onChange={(e) => set({ mode: e.target.value as PurchaseDraft['mode'] })}
              >
                <option value="cash">Cash</option>
                <option value="upi">UPI</option>
                <option value="bank">Bank</option>
              </Select>
            )}
            <div className="ml-auto text-right" aria-live="polite">
              <p>
                {t('Bill ka total', 'बिल का टोटल', 'Bill total')} <span className="ml-2 text-3xl font-bold tabular-nums">{rupees(total)}</span>
              </p>
              <p>
                {t('Baaki rahega', 'बाकी रहेगा', 'Balance due')} <strong className="ml-1 tabular-nums">{rupees(Math.max(0, Math.round((total - paid) * 100) / 100))}</strong>
              </p>
            </div>
            <Button tone="primary" disabled={saving} data-sarthi-id="maal.purchase.save" onClick={save}>
              {saving ? t('Save ho raha hai...', 'सेव हो रहा है...', 'Saving…') : t('Maal save karein', 'माल सेव करें', 'Save purchase')}
            </Button>
          </div>
        </div>
      </div>
    </Card>
  );
}
