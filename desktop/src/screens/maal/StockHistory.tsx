import type { StockMovement } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { Card, Empty, pick } from '../../ui/kit';
import { dateTime, qty } from './format';
import { LoadState } from './LoadState';
import { useLoad } from './useLoad';

const LIMIT = 100;

function sentence(m: StockMovement, lang: UILanguage): string {
  const n = qty(Math.abs(m.change));
  switch (m.reason) {
    case 'opening':
      return pick(lang, `Shuru mein ${n} tha`, `शुरू में ${n} था`, `Opening stock: ${n}`);
    case 'sale':
      return pick(lang, `Bill ${m.source_ref} se ${n} gaye`, `बिल ${m.source_ref} से ${n} गए`, `Sold ${n} on bill ${m.source_ref}`);
    case 'sale_cancel':
      return pick(lang, `Bill ${m.source_ref} cancel hua, ${n} wapas aaye`, `बिल ${m.source_ref} कैंसिल हुआ, ${n} वापस आए`, `Bill ${m.source_ref} cancelled, restored ${n}`);
    case 'sale_return':
      return pick(lang, `Grahak ne ${n} wapas kiye (${m.source_ref})`, `ग्राहक ने ${n} वापस किए (${m.source_ref})`, `Returned ${n} by customer (${m.source_ref})`);
    case 'purchase':
      return pick(lang, `Supplier se ${n} aaye`, `सप्लायर से ${n} आए`, `Received ${n} from supplier`);
    case 'purchase_cancel':
      return pick(lang, `Kharid cancel hui, ${n} ghate`, `खरीद कैंसिल हुई, ${n} घटे`, `Purchase cancelled, deducted ${n}`);
    case 'count':
      return m.change < 0
        ? pick(lang, `Ginti mein ${n} kam nikle (${m.note})`, `गिनती में ${n} कम निकले (${m.note})`, `Stock count: ${n} less (${m.note})`)
        : pick(lang, `Ginti mein ${n} zyada nikle (${m.note})`, `गिनती में ${n} ज़्यादा निकले (${m.note})`, `Stock count: ${n} more (${m.note})`);
  }
}

export function StockHistory({ productId, uiLang }: { productId: number; uiLang: UILanguage }) {
  const { data, error, reload } = useLoad<{ movements: StockMovement[] }>(`/api/products/${productId}/movements?limit=${LIMIT}`);
  return (
    <Card title={pick(uiLang, 'Ab tak kya hua', 'अब तक क्या हुआ', 'Stock history')} data-sarthi-id="maal.history">
      {!data && <LoadState error={error} retry={reload} uiLang={uiLang} />}
      {data?.movements.length === 0 && (
        <Empty>{pick(uiLang, 'Abhi tak koi maal aaya ya gaya nahi.', 'अभी तक कोई माल आया या गया नहीं।', 'No stock movements yet.')}</Empty>
      )}
      <ul>
        {data?.movements.map((m) => (
          <li key={m.id} className="flex flex-wrap justify-between gap-x-4 border-t border-slate-200 py-2 first:border-t-0 dark:border-slate-700">
            <span className="min-w-0 break-words">{sentence(m, uiLang)}</span>
            <span className="text-sm text-slate-600 dark:text-slate-400">{dateTime(m.created_at, uiLang)}</span>
          </li>
        ))}
      </ul>
      {data?.movements.length === LIMIT && (
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
          {pick(uiLang, `Sirf aakhri ${LIMIT} dikh rahe hain.`, `सिर्फ़ आखिरी ${LIMIT} दिख रहे हैं।`, `Showing the last ${LIMIT} entries.`)}
        </p>
      )}
    </Card>
  );
}
