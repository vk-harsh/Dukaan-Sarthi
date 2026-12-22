import { useState } from 'react';
import { useApi } from '../../hooks/useApi';
import { settleSave } from '../../hooks/shopDrafts';
import {
  dismissPendingSave,
  type PendingSaveRecord,
  resolvePendingSave,
  sameName,
  saveId,
  usePendingSaves,
} from '../../hooks/usePendingSaves';
import type { UILanguage } from '../../i18n/strings';
import { Button, Notice, pick, rupees } from '../../ui/kit';

interface LookupResult {
  found: boolean;
  reference?: string;
  customer?: string;
  amount?: number;
  /** Cancelled or undone after it was saved. */
  cancelled?: boolean;
}

export function PendingSavesBanner({
  role,
  uiLang,
}: {
  role: 'owner' | 'staff';
  uiLang: UILanguage;
}) {
  const items = usePendingSaves(role);
  const { request } = useApi();
  const [checking, setChecking] = useState<string | null>(null);
  const t = (hl: string, hi: string, en: string) => pick(uiLang, hl, hi, en);

  if (!items.length) return null;

  const labelOf = (r: PendingSaveRecord) => {
    const kindTxt =
      r.kind === 'supplier_payment' ? t('Supplier ko diya', 'सप्लायर भुगतान', 'Supplier payment')
      : r.kind === 'purchase' ? t('Kharid', 'खरीद', 'Purchase')
      : r.kind === 'refund' ? t('Wapasi', 'वापसी', 'Return')
      : r.kind === 'bill'
        ? t('Bill', 'बिल', 'Bill')
        : r.kind === 'payment'
          ? t('Jama', 'जमा', 'Payment')
          : t('Udhaar', 'उधार', 'Credit');
    const who = r.customer ? ` · ${r.customer}` : '';
    const amt = r.amount > 0 ? ` · ${rupees(r.amount)}` : '';
    return `${kindTxt}${who}${amt}`;
  };

  const checkNow = async (r: PendingSaveRecord) => {
    const id = saveId(r);
    const checkedAt = Date.now();
    setChecking(id);
    try {
      const asked = new URLSearchParams({ kind: r.kind, key: r.key, role: r.role, scope: r.scope });
      const res = await request<LookupResult>('get', `/api/saves/lookup?${asked}`);
      if (!res.found || !res.reference) {
        resolvePendingSave(id, 'not_found', { checkedAt });
        return;
      }
      // The key was kept while the form was being changed, so what was saved can be an earlier version of it.
      const same = sameName(res.customer ?? '', r.customer) && Math.round((res.amount ?? 0) * 100) === Math.round(r.amount * 100);
      // Between tries the form was changed but name and total stayed the same: which one was saved cannot be told from here.
      if (!(same && r.mixed)) settleSave({ kind: r.kind, key: r.key, revision: r.revision, same: same && !res.cancelled });
      const saved = `${res.reference}, ${res.customer}, ${rupees(res.amount ?? 0)}`;
      if (res.cancelled) {
        resolvePendingSave(id, 'failed', { checkedAt, error: t(
          `Yeh save hua tha (${saved}), par baad mein cancel kar diya gaya.`,
          `यह सेव हुआ था (${saved}), पर बाद में रद्द कर दिया गया।`,
          `It was saved (${saved}) but cancelled later.`
        ) });
      } else if (same) {
        resolvePendingSave(id, 'saved', { reference: res.reference, checkedAt });
      } else {
        resolvePendingSave(id, 'failed', { checkedAt, error: t(
          `Pehle wala save ho chuka tha (${saved}). Badla hua save nahi hua.`,
          `पहले वाला सेव हो चुका था (${saved})। बदला हुआ सेव नहीं हुआ।`,
          `An earlier version was saved (${saved}). The changed one was not.`
        ) });
      }
    } catch (e) {
      const changed = /SHOP_CHANGED/.test((e as Error).message);
      resolvePendingSave(id, 'uncertain', { checkedAt, error: changed ? t(
        'Iske baad dukaan ka data badla gaya hai. Haal ke record khud dekhein.',
        'इसके बाद दुकान का डेटा बदला गया है। हाल के रिकॉर्ड खुद देखें।',
        'The shop data was restored after this. Look at the recent records yourself.'
      ) : undefined });
    } finally {
      setChecking(null);
    }
  };

  return (
    <div data-testid="pending-saves-banner" className="mb-3 space-y-2" aria-live="polite">
      {items.map((r) => {
        const noticeKind =
          r.status === 'saved' ? 'good' : r.status === 'failed' ? 'error' : r.status === 'saving' ? 'info' : 'warning';
        const text =
          r.status === 'saving'
            ? t(
                `Save ho raha hai (${labelOf(r)})…`,
                `सेव हो रहा है (${labelOf(r)})…`,
                `Saving (${labelOf(r)})…`,
              )
            : r.status === 'saved' && r.mixed
              ? t(
                  `Ek save mila (${r.reference}): ${labelOf(r)}. Beech mein form badla tha, record khol kar milayein.`,
                  `एक सेव मिला (${r.reference}): ${labelOf(r)}। बीच में फ़ॉर्म बदला था, रिकॉर्ड खोलकर मिलाएँ।`,
                  `One save was found (${r.reference}): ${labelOf(r)}. The form changed between tries, so open the record and compare.`,
                )
            : r.status === 'saved'
              ? t(
                  `Save ho gaya (${r.reference}): ${labelOf(r)}`,
                  `सेव हो गया (${r.reference}): ${labelOf(r)}`,
                  `Saved (${r.reference}): ${labelOf(r)}`,
                )
              : r.status === 'failed'
                ? t(
                    `Save nahi hua (${labelOf(r)})${r.error ? `: ${r.error}` : ''}`,
                    `सेव नहीं हुआ (${labelOf(r)})${r.error ? `: ${r.error}` : ''}`,
                    `Not saved (${labelOf(r)})${r.error ? `: ${r.error}` : ''}`,
                  )
                : r.status === 'not_found'
                  ? t(
                      `Records mein nahi mila (${labelOf(r)}). Dobara save karne se pehle haal ke record check karein.`,
                      `रिकॉर्ड में नहीं मिला (${labelOf(r)})। दोबारा सेव करने से पहले हाल के रिकॉर्ड जाँचें।`,
                      `Not found in records (${labelOf(r)}). Check recent records before retrying.`,
                    )
                  : t(
                      `Save ka pata nahi chala (${labelOf(r)}). Dobara save karne se pehle record check karein.`,
                      `सेव का पता नहीं चला (${labelOf(r)})। दोबारा सेव करने से पहले रिकॉर्ड जाँचें।`,
                      `Could not confirm save (${labelOf(r)}). Check recent records before retrying.`,
                    );

        return (
          <Notice key={saveId(r)} kind={noticeKind}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm font-medium">
                {text}
                {r.status === 'uncertain' && r.error ? ` ${r.error}` : ''}
              </span>
              <div className="flex items-center gap-2">
                {(r.status === 'uncertain' || r.status === 'not_found') && (
                  <Button
                    data-testid="pending-save-check-btn"
                    disabled={checking === saveId(r)}
                    onClick={() => void checkNow(r)}
                  >
                    {checking === saveId(r)
                      ? t('Jaanch rahe hain…', 'जाँच रहे हैं…', 'Checking…')
                      : t('Record check karein', 'रिकॉर्ड जाँचें', 'Check records')}
                  </Button>
                )}
                {r.status !== 'saving' && (
                  <Button
                    data-testid="pending-save-dismiss-btn"
                    onClick={() => dismissPendingSave(saveId(r))}
                  >
                    {t('Theek hai', 'ठीक है', 'Dismiss')}
                  </Button>
                )}
              </div>
            </div>
          </Notice>
        );
      })}
    </div>
  );
}
