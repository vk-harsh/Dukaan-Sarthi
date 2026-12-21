import { useState } from 'react';
import { useApi } from '../../hooks/useApi';
import {
  dismissPendingSave,
  type PendingSaveRecord,
  resolvePendingSave,
  usePendingSaves,
} from '../../hooks/usePendingSaves';
import type { UILanguage } from '../../i18n/strings';
import { Button, Notice, pick, rupees } from '../../ui/kit';

interface LookupResult {
  found: boolean;
  reference?: string;
  customer?: string;
  amount?: number;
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
      r.kind === 'bill'
        ? t('Bill', 'बिल', 'Bill')
        : r.kind === 'payment'
          ? t('Jama', 'जमा', 'Payment')
          : t('Udhaar', 'उधार', 'Credit');
    const who = r.customer ? ` · ${r.customer}` : '';
    const amt = r.amount > 0 ? ` · ${rupees(r.amount)}` : '';
    return `${kindTxt}${who}${amt}`;
  };

  const checkNow = async (r: PendingSaveRecord) => {
    setChecking(r.key);
    try {
      const res = await request<LookupResult>(
        'get',
        `/api/saves/lookup?kind=${encodeURIComponent(r.kind)}&key=${encodeURIComponent(r.key)}`,
      );
      if (res.found && res.reference) {
        resolvePendingSave(r.key, 'saved', { reference: res.reference, checkedAt: Date.now() });
        // Clear any matching durable local draft now that server confirmed commit
        if (r.kind === 'bill') {
          try {
            const d = JSON.parse(localStorage.getItem('dukaan.bill.v2') || 'null');
            if (d?.key === r.key) localStorage.removeItem('dukaan.bill.v2');
          } catch { /* ignore */ }
        } else {
          try {
            const d = JSON.parse(localStorage.getItem('dukaan.khata.v1') || 'null');
            if (d?.key === r.key) localStorage.removeItem('dukaan.khata.v1');
          } catch { /* ignore */ }
        }
      } else {
        resolvePendingSave(r.key, 'not_found', { checkedAt: Date.now() });
      }
    } catch {
      resolvePendingSave(r.key, 'uncertain', { checkedAt: Date.now() });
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
          <Notice key={r.key} kind={noticeKind}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm font-medium">{text}</span>
              <div className="flex items-center gap-2">
                {(r.status === 'uncertain' || r.status === 'not_found') && (
                  <Button
                    data-testid="pending-save-check-btn"
                    disabled={checking === r.key}
                    onClick={() => void checkNow(r)}
                  >
                    {checking === r.key
                      ? t('Jaanch rahe hain…', 'जाँच रहे हैं…', 'Checking…')
                      : t('Record check karein', 'रिकॉर्ड जाँचें', 'Check records')}
                  </Button>
                )}
                {r.status !== 'saving' && (
                  <Button
                    data-testid="pending-save-dismiss-btn"
                    onClick={() => dismissPendingSave(r.key)}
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
