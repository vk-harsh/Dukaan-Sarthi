import { useState } from 'react';
import type { Product, Supplier } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { LoadState } from './LoadState';
import { PastPurchases } from './PastPurchases';
import { PurchaseForm } from './PurchaseForm';
import { useLoad } from './useLoad';

export function PurchaseTab({ uiLang, focusIds }: { uiLang: UILanguage; focusIds?: number[] }) {
  const products = useLoad<{ products: Product[] }>('/api/products?limit=20000');
  const suppliers = useLoad<{ suppliers: Supplier[] }>('/api/suppliers');
  const [pastTurn, setPastTurn] = useState(0);

  const reload = () => {
    void products.reload();
    void suppliers.reload();
  };
  const error = products.error ?? suppliers.error;
  // The form needs both lists: without them every known product would look new.
  if (!products.data || !suppliers.data) return <LoadState error={error} retry={reload} uiLang={uiLang} />;

  return (
    <div className="space-y-4">
      {Boolean(error) && <LoadState error={error} retry={reload} uiLang={uiLang} />}
      <PurchaseForm
        products={products.data.products}
        suppliers={suppliers.data.suppliers}
        focusIds={focusIds}
        uiLang={uiLang}
        onSaved={() => {
          reload();
          setPastTurn((n) => n + 1);
        }}
      />
      <PastPurchases key={pastTurn} uiLang={uiLang} onCancelled={reload} />
    </div>
  );
}
