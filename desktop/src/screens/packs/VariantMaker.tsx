import { FormEvent, useState } from 'react';
import type { Product } from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import type { UILanguage } from '../../i18n/strings';
import { Button, Card, Input, Notice, pick } from '../../ui/kit';
import { makeVariants, SIZE_SETS } from './variants';

interface Result {
  created: string[];
  existing: string[];
  failed: string[];
}

const EMPTY = { name: '', sizes: '', colours: '', price: '', stock: '' };

/** One product per size and colour, so a kurta in 5 sizes and 4 colours is one form instead of twenty. */
export function VariantMaker({ uiLang, onDone }: { uiLang: UILanguage; onDone: () => void }) {
  const { request } = useApi();
  const [form, setForm] = useState(EMPTY);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [result, setResult] = useState<Result | null>(null);

  const variants = makeVariants(form.name, form.sizes, form.colours);
  const set = (patch: Partial<typeof EMPTY>) => setForm((prev) => ({ ...prev, ...patch }));

  const create = async (e: FormEvent) => {
    e.preventDefault();
    if (variants.length === 0 || !(Number(form.price) > 0)) {
      setError(
        pick(uiLang, 'Naam, rate aur kam se kam ek size ya colour bharein.', 'नाम, रेट और कम से कम एक साइज़ या रंग भरें।', 'Enter a name, price, and at least one size or colour.')
      );
      return;
    }
    setError('');
    setProgress(0);
    const out: Result = { created: [], existing: [], failed: [] };
    try {
      const { products } = await request<{ products: Product[] }>('get', '/api/products?limit=20000');
      const have = new Set(products.map((p) => p.product_name.toLowerCase()));
      for (const [i, variant] of variants.entries()) {
        setProgress(i + 1);
        if (have.has(variant.product_name.toLowerCase())) {
          out.existing.push(variant.product_name);
          continue;
        }
        try {
          await request('post', '/api/products', {
            ...variant,
            unit_price: Number(form.price),
            opening_stock: Number(form.stock) || 0,
          });
          out.created.push(variant.product_name);
        } catch (err) {
          out.failed.push(`${variant.product_name}: ${(err as Error).message}`);
        }
      }
      setResult(out);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setProgress(null);
    }
  };

  const title = pick(uiLang, 'Size/colour ek saath banao', 'साइज़/रंग एक साथ बनाओ', 'Add sizes & colours together');

  if (result) {
    return (
      <Card title={title} className="space-y-3" data-sarthi-id="packs.variants">
        {result.created.length > 0 && (
          <Notice kind="good">
            {pick(uiLang, `${result.created.length} maal ban gaye: `, `${result.created.length} माल बन गए: `, `Created ${result.created.length} items: `)}
            {result.created.join(', ')}
          </Notice>
        )}
        {result.existing.length > 0 && (
          <Notice kind="info">
            {pick(
              uiLang,
              `${result.existing.length} pehle se the, unhe badla nahi: `,
              `${result.existing.length} पहले से थे, उन्हें बदला नहीं: `,
              `Skipped ${result.existing.length} existing items: `
            )}
            {result.existing.join(', ')}
          </Notice>
        )}
        {result.failed.length > 0 && (
          <Notice kind="error">
            {pick(uiLang, `${result.failed.length} nahi bane: `, `${result.failed.length} नहीं बने: `, `Failed to create ${result.failed.length}: `)}
            {result.failed.join(', ')}
          </Notice>
        )}
        <div className="flex flex-wrap gap-2">
          <Button tone="primary" autoFocus data-sarthi-id="packs.variants.done" onClick={onDone}>
            {pick(uiLang, 'Ho gaya', 'हो गया', 'Done')}
          </Button>
          <Button
            data-sarthi-id="packs.variants.more"
            onClick={() => {
              setForm(EMPTY);
              setResult(null);
            }}
          >
            {pick(uiLang, 'Ek aur maal banayein', 'एक और माल बनाएँ', 'Add another item')}
          </Button>
        </div>
      </Card>
    );
  }

  return (
    <Card title={title} data-sarthi-id="packs.variants">
      <form onSubmit={(e) => void create(e)} className="space-y-4">
        <Input
          label={pick(uiLang, 'Maal ka naam', 'माल का नाम', 'Item name')}
          hint={pick(uiLang, 'Jaise: Cotton Kurta', 'जैसे: Cotton Kurta', 'Example: Cotton Kurta')}
          data-sarthi-id="packs.variants.name"
          value={form.name}
          onChange={(e) => set({ name: e.target.value })}
        />
        <div>
          <Input
            label={pick(uiLang, 'Size (comma lagakar)', 'साइज़ (कॉमा लगाकर)', 'Sizes (comma-separated)')}
            data-sarthi-id="packs.variants.sizes"
            value={form.sizes}
            onChange={(e) => set({ sizes: e.target.value })}
          />
          <div className="mt-2 flex flex-wrap gap-2">
            {SIZE_SETS.map((sizes) => (
              <Button key={sizes} onClick={() => set({ sizes })}>
                {sizes}
              </Button>
            ))}
          </div>
        </div>
        <Input
          label={pick(uiLang, 'Colour (comma lagakar)', 'रंग (कॉमा लगाकर)', 'Colours (comma-separated)')}
          hint={pick(uiLang, 'Jaise: Blue, Red, White', 'जैसे: Blue, Red, White', 'Example: Blue, Red, White')}
          data-sarthi-id="packs.variants.colours"
          value={form.colours}
          onChange={(e) => set({ colours: e.target.value })}
        />
        <div className="grid grid-cols-2 gap-3">
          <Input
            label={pick(uiLang, 'Bechne ka rate ₹', 'बेचने का रेट ₹', 'Selling price (₹)')}
            data-sarthi-id="packs.variants.price"
            type="number"
            min="0"
            step="0.01"
            value={form.price}
            onChange={(e) => set({ price: e.target.value })}
          />
          <Input
            label={pick(uiLang, 'Har ek ka stock abhi', 'हर एक का स्टॉक अभी', 'Opening stock each')}
            data-sarthi-id="packs.variants.stock"
            type="number"
            min="0"
            step="any"
            value={form.stock}
            onChange={(e) => set({ stock: e.target.value })}
          />
        </div>
        {variants.length > 0 && (
          <p role="status">
            {pick(uiLang, `${variants.length} maal banenge: `, `${variants.length} माल बनेंगे: `, `Will create ${variants.length} items: `)}
            {variants.slice(0, 4).map((v) => v.product_name).join(', ')}
            {variants.length > 4 && ' ...'}
          </p>
        )}
        {error && <Notice kind="error">{error}</Notice>}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" tone="primary" disabled={progress !== null} data-sarthi-id="packs.variants.create">
            {progress === null
              ? pick(uiLang, 'Sab banayein', 'सब बनाएँ', 'Create all')
              : pick(uiLang, `Ban raha hai ${progress}/${variants.length}`, `बन रहा है ${progress}/${variants.length}`, `Creating ${progress}/${variants.length}`)}
          </Button>
          <Button disabled={progress !== null} data-sarthi-id="packs.variants.cancel" onClick={onDone}>
            {pick(uiLang, 'Rehne dein', 'रहने दें', 'Cancel')}
          </Button>
        </div>
      </form>
    </Card>
  );
}
