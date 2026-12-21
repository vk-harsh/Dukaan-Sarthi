import { useState } from 'react';
import type { PackList } from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import type { UILanguage } from '../../i18n/strings';
import { Button, Card, pick } from '../../ui/kit';
import { VariantMaker } from '../packs/VariantMaker';
import { BackButton } from './BackButton';
import { isBarcode, parseNumber } from './format';
import { ProductForm } from './ProductForm';
import { bodyOf, emptyDraft, type ProductDraft } from './productDraft';
import { useLoad } from './useLoad';

interface Props {
  typed: string; // what was searched for and not found
  uiLang: UILanguage;
  onBack: () => void;
  onSaved: (message: string) => void;
}

export function AddProduct({ typed, uiLang, onBack, onSaved }: Props) {
  const { request } = useApi();
  const { data: packs } = useLoad<PackList>('/api/packs');
  const [start] = useState<ProductDraft>(() => ({ ...emptyDraft(), [isBarcode(typed) ? 'barcode' : 'product_name']: typed }));
  const [manySizes, setManySizes] = useState(false);

  const hasSizes = packs?.packs.find((p) => p.id === packs.active)?.fields.some((f) => f.key === 'size');

  const save = async (draft: ProductDraft) => {
    const opening_stock = draft.track_stock ? (parseNumber(draft.opening_stock) ?? 0) : 0;
    await request('post', '/api/products', { ...bodyOf(draft), opening_stock });
    const name = draft.product_name.trim();
    onSaved(pick(uiLang, `${name} jud gaya.`, `${name} जुड़ गया।`, `Added ${name}.`));
  };

  if (manySizes) return <VariantMaker uiLang={uiLang} onDone={() => onSaved('')} />;
  return (
    <Card title={pick(uiLang, 'Naya maal', 'नया माल', 'New item')} action={<BackButton uiLang={uiLang} onClick={onBack} />}>
      {hasSizes && (
        <Button className="mb-4" data-sarthi-id="maal.product.many_sizes" onClick={() => setManySizes(true)}>
          {pick(uiLang, 'Kai size/colour ek saath jodein', 'कई साइज़/रंग एक साथ जोड़ें', 'Add multiple sizes/colours')}
        </Button>
      )}
      <ProductForm start={start} isNew saveLabel={pick(uiLang, 'Maal save karein', 'माल सेव करें', 'Save item')} uiLang={uiLang} onSave={save} />
    </Card>
  );
}
