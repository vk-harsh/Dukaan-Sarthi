import { useState } from 'react';
import type { StockItem } from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import type { UILanguage } from '../../i18n/strings';
import { Button, Card, Notice, pick } from '../../ui/kit';
import { BackButton } from './BackButton';
import { errorText } from './format';
import { ProductForm } from './ProductForm';
import { changesIn, draftOf, type ProductDraft } from './productDraft';
import { StockCount } from './StockCount';
import { StockHistory } from './StockHistory';
import { daysText, stateLabel, stockCount } from './stockWords';

interface Props {
  item: StockItem;
  uiLang: UILanguage;
  onBack: () => void;
  onChanged: () => Promise<void>;
  onRemoved: (message: string) => void;
}

export function ProductPanel({ item, uiLang, onBack, onChanged, onRemoved }: Props) {
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const { request, client } = useApi();
  const [start, setStart] = useState(() => draftOf(item));
  const [message, setMessage] = useState('');
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState('');
  const [historyTurn, setHistoryTurn] = useState(0);

  const save = async (draft: ProductDraft) => {
    const changes = changesIn(start, draft);
    if (Object.keys(changes).length === 0) return setMessage(t('Kuch badla nahi tha.', 'कुछ बदला नहीं था।', 'Nothing changed.'));
    await client.patch(`/api/products/${item.id}`, changes);
    setStart(draft);
    setMessage(t('Badlav save ho gaya.', 'बदलाव सेव हो गया।', 'Changes saved.'));
    await onChanged();
  };
  const remove = async () => {
    try {
      await request('delete', `/api/products/${item.id}`);
      onRemoved(t(`${item.product_name} list se hat gaya.`, `${item.product_name} लिस्ट से हट गया।`, `Removed ${item.product_name} from inventory.`));
    } catch (e) {
      setError(errorText(e, uiLang));
    }
  };
  const counted = () => {
    setHistoryTurn((n) => n + 1);
    void onChanged();
  };

  return (
    <div className="space-y-4" data-sarthi-id="maal.product">
      <Card title={item.product_name} action={<BackButton uiLang={uiLang} onClick={onBack} autoFocus />}>
        <p>
          <span className="mr-3 text-3xl font-bold">{stockCount(item)}</span>
          {stateLabel(item.status, uiLang)}
          {item.days_left !== null && item.status !== 'out' && ` · ${daysText(item, uiLang)}`}
        </p>
      </Card>
      {item.stock !== null && <StockCount item={item} recorded={item.stock} uiLang={uiLang} onCounted={counted} />}
      <Card title={t('Maal ki jaankari', 'माल की जानकारी', 'Item details')}>
        {/* A new edit makes the last "saved" message untrue. */}
        <div className="space-y-3" onChange={() => setMessage('')}>
          <ProductForm
            start={start}
            isNew={false}
            saveLabel={t('Badlav save karein', 'बदलाव सेव करें', 'Save changes')}
            uiLang={uiLang}
            onSave={save}
            extra={
              <Button tone="danger" data-sarthi-id="maal.product.remove" onClick={() => setAsking(true)}>
                {t('List se hatayein', 'लिस्ट से हटाएँ', 'Remove item')}
              </Button>
            }
          />
          {message && <Notice kind="good">{message}</Notice>}
        </div>
        {asking && (
          <div className="mt-3 space-y-3">
            <Notice kind="warning">
              {t(
                `${item.product_name} list aur billing se hat jayega. Purane bill waise hi rahenge.`,
                `${item.product_name} लिस्ट और बिलिंग से हट जाएगा। पुराने बिल वैसे ही रहेंगे।`,
                `${item.product_name} will be removed from inventory and billing. Past bills remain unchanged.`
              )}
            </Notice>
            <div className="flex flex-wrap gap-2">
              <Button tone="danger" data-sarthi-id="maal.product.remove_yes" onClick={remove}>
                {t('Haan, hatayein', 'हाँ, हटाएँ', 'Yes, remove')}
              </Button>
              <Button autoFocus data-sarthi-id="maal.product.remove_no" onClick={() => setAsking(false)}>
                {t('Nahi, rehne dein', 'नहीं, रहने दें', 'Keep item')}
              </Button>
            </div>
            {error && <Notice kind="error">{error}</Notice>}
          </div>
        )}
      </Card>
      <StockHistory key={historyTurn} productId={item.id} uiLang={uiLang} />
    </div>
  );
}
