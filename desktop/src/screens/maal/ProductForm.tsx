import { useId, useState, type FormEvent, type ReactNode } from 'react';
import type { PackList } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { Button, Input, Notice, pick } from '../../ui/kit';
import { PackFields } from '../packs/PackFields';
import { errorText } from './format';
import { problemIn, type DraftProblem, type NumberField, type ProductDraft } from './productDraft';
import { useLoad } from './useLoad';

interface Props {
  start: ProductDraft;
  isNew: boolean;
  saveLabel: string;
  uiLang: UILanguage;
  onSave: (draft: ProductDraft) => Promise<void>;
  extra?: ReactNode;
}

const PROBLEMS: Record<DraftProblem, [string, string, string]> = {
  name: ['Maal ka naam likhiye.', 'माल का नाम लिखिए।', 'Enter the item name.'],
  price: ['Bechne ka daam likhiye.', 'बेचने का दाम लिखिए।', 'Enter the selling price.'],
  number: ['Daam aur ginti mein sirf number likhiye.', 'दाम और गिनती में सिर्फ़ नंबर लिखिए।', 'Use numbers only for prices and quantities.'],
  mrp: ['Bechne ka daam MRP se zyada nahi ho sakta.', 'बेचने का दाम MRP से ज़्यादा नहीं हो सकता।', 'Selling price cannot exceed MRP.'],
};

const GRID = 'grid grid-cols-2 gap-x-4 gap-y-3 lg:grid-cols-3';

export function ProductForm({ start, isNew, saveLabel, uiLang, onSave, extra }: Props) {
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  // A shop without a chosen business type simply has no extra fields.
  const { data: packs } = useLoad<PackList>('/api/packs');
  const pack = packs?.packs.find((p) => p.id === packs.active);
  const [draft, setDraft] = useState(start);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const listId = useId();
  const set = (change: Partial<ProductDraft>) => setDraft((d) => ({ ...d, ...change }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const problem = problemIn(draft);
    if (problem) return setError(t(...PROBLEMS[problem]));
    setSaving(true);
    setError('');
    try {
      await onSave(draft);
    } catch (err) {
      setError(errorText(err, uiLang));
    } finally {
      setSaving(false);
    }
  };

  const field = (key: NumberField | 'sku' | 'hsn' | 'category' | 'unit', label: string, numeric: boolean, options: string[] = []) => (
    <div>
      <Input
        label={label}
        inputMode={numeric ? 'decimal' : undefined}
        data-sarthi-id={`maal.product.${key}`}
        list={options.length ? `${listId}-${key}` : undefined}
        value={draft[key]}
        onChange={(e) => set({ [key]: e.target.value })}
      />
      {options.length > 0 && (
        <datalist id={`${listId}-${key}`}>
          {options.map((o) => (
            <option key={o} value={o} />
          ))}
        </datalist>
      )}
    </div>
  );

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <div className={GRID}>
        <Input
          label={t('Maal ka naam', 'माल का नाम', 'Item name')}
          className="col-span-2"
          autoFocus={isNew}
          data-sarthi-id="maal.product.name"
          value={draft.product_name}
          onChange={(e) => set({ product_name: e.target.value })}
        />
        <Input
          label={t('Barcode (scan karein)', 'बारकोड (स्कैन करें)', 'Barcode (scan)')}
          data-sarthi-id="maal.product.barcode"
          value={draft.barcode}
          onChange={(e) => set({ barcode: e.target.value })}
          // A scanner ends with Enter; that must not save a half-filled form.
          onKeyDown={(e) => e.key === 'Enter' && e.preventDefault()}
        />
        {field('unit_price', t('Bechne ka daam (₹)', 'बेचने का दाम (₹)', 'Selling price (₹)'), true)}
        {field('cost_price', t('Kharid ka daam (₹)', 'खरीद का दाम (₹)', 'Purchase cost (₹)'), true)}
        {field('mrp', 'MRP (₹)', true)}
        {isNew && draft.track_stock && field('opening_stock', t('Abhi kitna maal hai', 'अभी कितना माल है', 'Opening stock'), true)}
        {field('unit', t('Unit (pcs, kg...)', 'यूनिट (pcs, kg...)', 'Unit (pcs, kg…)'), false, pack?.units)}
        {field('category', t('Category', 'कैटेगरी', 'Category'), false, pack?.categories)}
        {pack && <PackFields fields={pack.fields} value={draft.attributes} onChange={(attributes) => set({ attributes })} uiLang={uiLang} />}
      </div>
      <details>
        <summary className="min-h-[44px] cursor-pointer py-2 font-semibold" data-sarthi-id="maal.product.more">
          {t('Aur details: GST, SKU, kam maal ki chetavni', 'और जानकारी: GST, SKU, कम माल की चेतावनी', 'More details: GST, SKU, low-stock alert')}
        </summary>
        <div className={`mt-2 ${GRID}`}>
          {field('gst_rate', 'GST %', true)}
          {field('reorder_level', t('Kitna bache to "kam" maanein', 'कितना बचे तो "कम" मानें', 'Low-stock alert at'), true)}
          {field('sku', 'SKU', false)}
          {field('hsn', 'HSN', false)}
          <label className="col-span-2 flex min-h-[44px] items-center gap-3 self-end">
            <input
              type="checkbox"
              className="h-6 w-6"
              data-sarthi-id="maal.product.track_stock"
              checked={draft.track_stock}
              onChange={(e) => set({ track_stock: e.target.checked })}
            />
            {t('Is maal ki ginti rakhein', 'इस माल की गिनती रखें', 'Track stock for this item')}
          </label>
        </div>
      </details>
      {error && <Notice kind="error">{error}</Notice>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" tone="primary" disabled={saving} data-sarthi-id="maal.product.save">
          {saving ? t('Save ho raha hai...', 'सेव हो रहा है...', 'Saving…') : saveLabel}
        </Button>
        {extra}
      </div>
    </form>
  );
}
