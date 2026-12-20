import { useState } from 'react';
import { useApi } from '../../hooks/useApi';
import type { UILanguage } from '../../i18n/strings';
import { Card, pick } from '../../ui/kit';
import { BackButton } from './BackButton';
import { isBarcode, parseNumber } from './format';
import { ProductForm } from './ProductForm';
import { bodyOf, emptyDraft, type ProductDraft } from './productDraft';

interface Props {
  typed: string; // what was searched for and not found
  uiLang: UILanguage;
  onBack: () => void;
  onSaved: (message: string) => void;
}

export function AddProduct({ typed, uiLang, onBack, onSaved }: Props) {
  const { request } = useApi();
  const [start] = useState<ProductDraft>(() => ({ ...emptyDraft(), [isBarcode(typed) ? 'barcode' : 'product_name']: typed }));

  const save = async (draft: ProductDraft) => {
    const opening_stock = draft.track_stock ? (parseNumber(draft.opening_stock) ?? 0) : 0;
    await request('post', '/api/products', { ...bodyOf(draft), opening_stock });
    const name = draft.product_name.trim();
    onSaved(pick(uiLang, `${name} jud gaya.`, `${name} जुड़ गया।`));
  };

  return (
    <Card title={pick(uiLang, 'Naya maal', 'नया माल')} action={<BackButton uiLang={uiLang} onClick={onBack} />}>
      <ProductForm start={start} isNew saveLabel={pick(uiLang, 'Maal save karein', 'माल सेव करें')} uiLang={uiLang} onSave={save} />
    </Card>
  );
}
