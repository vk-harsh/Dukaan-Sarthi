import { useSyncExternalStore } from 'react';
import { isSaveConflict, sanitizeUiError, saveUnknownText, type UILanguage } from '../i18n/strings';
import { pick } from '../ui/kit';
import { shopScope } from './shopDrafts';

type OwnerSave = 'purchase' | 'supplier_payment' | 'refund';
export type SaveKind = 'bill' | 'khata' | 'payment' | OwnerSave;
export type SaveStatus = 'saving' | 'saved' | 'failed' | 'uncertain' | 'not_found';

export interface PendingSaveRecord {
  key: string;
  revision: string;
  kind: SaveKind;
  customer: string;
  amount: number;
  role: 'owner' | 'staff';
  /** The shop records the save was meant for. Another shop's "not found" says nothing about it. */
  scope: string;
  status: SaveStatus;
  reference?: string;
  error?: string;
  startedAt: number;
  checkedAt?: number;
  /** The form was changed between unanswered tries under this key, so any one of them may be what was saved. */
  mixed?: boolean;
  /** The try before this one, while nobody knows what became of it. */
  before?: Attempt;
}
type Attempt = Pick<PendingSaveRecord, 'customer' | 'amount' | 'revision' | 'mixed'>;

const STORAGE_KEY = 'dukaan.pending_saves.v1';
const PREFIX = 'dukaan.unresolved.v2.';
const listeners = new Set<() => void>();

/** Credit and payment live in different books, so one form key can stand for one save in each. */
export const saveId = (r: Pick<PendingSaveRecord, 'kind' | 'key'>) => `${r.kind}:${r.key}`;
const isOpen = (r: PendingSaveRecord) => r.status === 'saving' || r.status === 'uncertain' || r.status === 'not_found';

function loadSaved(): PendingSaveRecord[] {
  try {
    const raw: PendingSaveRecord[] = [];
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (!key?.startsWith(PREFIX)) continue;
      try { raw.push(JSON.parse(localStorage.getItem(key) || 'null')); } catch { /* skip one damaged record */ }
    }
    return raw
      .filter(
        (r): r is PendingSaveRecord =>
          Boolean(r) &&
          typeof r.key === 'string' &&
          ['bill', 'khata', 'payment', 'purchase', 'supplier_payment', 'refund'].includes(r.kind) &&
          ['owner', 'staff'].includes(r.role) &&
          ['saving', 'saved', 'failed', 'uncertain', 'not_found'].includes(r.status),
      )
      .map((r) => (r.status === 'saving' ? { ...r, status: 'uncertain' } : r));
  } catch {
    return [];
  }
}

let records: PendingSaveRecord[] = loadSaved();

function change(next: PendingSaveRecord[]) {
  // One entry per unresolved operation. A separate window must not overwrite the entire queue.
  try {
    for (const r of records) {
      if (isOpen(r) && !next.some(n => isOpen(n) && saveId(n) === saveId(r)))
        localStorage.removeItem(PREFIX + saveId(r));
    }
    for (const r of next) {
      if (isOpen(r) && !records.includes(r)) localStorage.setItem(PREFIX + saveId(r), JSON.stringify(r));
    }
    sessionStorage.removeItem(STORAGE_KEY);
  } catch { /* The live window can still reconcile when storage is unavailable. */ }
  records = next;
  listeners.forEach((fn) => fn());
}

window.addEventListener('storage', event => {
  if (!event.key?.startsWith(PREFIX)) return;
  const id = event.key.slice(PREFIX.length);
  const updated = loadSaved().filter(r => saveId(r) === id);
  records = [...updated, ...records.filter(r => saveId(r) !== id)];
  listeners.forEach(fn => fn());
});

export function hasChangedPending(kind: SaveKind, key: string, revision: string) {
  return records.some(r => r.scope === shopScope() && r.kind === kind && r.key === key &&
    (r.status === 'saving' || (r.status === 'uncertain' && r.revision !== revision)));
}

export function isUncertainSaveError(err: unknown): boolean {
  const status = (err as { status?: number } | null)?.status;
  if (typeof status !== 'number') return true; // network drop, abort, timeout, lost response
  return status >= 500 || status === 408 || status === 0;
}

/** For a form that keeps its key: without an answer, sending the same form again is safe and settles it. */
export const saveErrorText = (err: unknown, lang: UILanguage): string =>
  isUncertainSaveError(err) ? saveUnknownText(lang) : sanitizeUiError(err, lang);

/** Finished ones make room for the new save. Unanswered ones stay until somebody has dealt with them. */
export function startPendingSave(item: Omit<PendingSaveRecord, 'status' | 'startedAt' | 'scope'>): string {
  const id = saveId(item);
  const kept = records.filter((r) => isOpen(r) && saveId(r) !== id);
  const last = records.find((r) => saveId(r) === id && r.scope === shopScope() && (r.status === 'uncertain' || r.status === 'saving'));
  const before = last && { customer: last.customer, amount: last.amount, revision: last.revision, mixed: last.mixed };
  const mixed = Boolean(last && (last.mixed || last.revision !== item.revision));
  change([{ ...item, mixed, before, scope: shopScope(), status: 'saving', startedAt: Date.now() }, ...kept]);
  return id;
}

/**
 * The server refused this try. That settles this try only: if an earlier one under the same key was never answered, it
 * may still be in the books, so it stays on the list. A conflict is an answer about the key itself.
 */
export function refusePendingSave(id: string, err: unknown, error: string) {
  const before = isSaveConflict(err) ? undefined : records.find((r) => saveId(r) === id)?.before;
  if (before) change(records.map((r) => (saveId(r) === id ? { ...r, ...before, before: undefined, status: 'uncertain', error: undefined } : r)));
  else resolvePendingSave(id, 'failed', { error });
}

export function resolvePendingSave(
  id: string,
  status: Exclude<SaveStatus, 'saving'>,
  patch?: { reference?: string; error?: string; checkedAt?: number },
) {
  if (records.some((r) => saveId(r) === id)) {
    change(records.map((r) => (saveId(r) === id ? { ...r, status, error: undefined, ...patch } : r)));
  }
}

export function dismissPendingSave(id: string) {
  change(records.filter((r) => saveId(r) !== id));
}

/** Another save of this kind for this name is not settled yet: what to do about it, or null when the way is clear. */
export function ownerSaveBlock(kind: OwnerSave, key: string, customer: string, lang: UILanguage): string | null {
  const other = records.find(r => r.role === 'owner' && r.scope === shopScope() && r.kind === kind &&
    r.key !== key && sameName(r.customer, customer) && isOpen(r));
  if (!other) return null;
  return other.status === 'not_found'
    ? pick(lang,
        'Pichhla save record mein nahi mila. Haal ke record dekhein, upar "Theek hai" dabayein, phir save karein.',
        'पिछला सेव रिकॉर्ड में नहीं मिला। हाल के रिकॉर्ड देखें, ऊपर "ठीक है" दबाएँ, फिर सेव करें।',
        'The previous save was not found. Look at the recent records, press Dismiss above, then save.')
    : pick(lang, 'Pehle pichhle save ka record check karein.', 'पहले पिछले सेव का रिकॉर्ड जाँचें।', 'Check the previous save in the banner first.');
}

/** Only unresolved owner writes need a banner. The forms show confirmed results. */
export function trackOwnerSave(kind: OwnerSave, key: string, customer: string, amount: number, revision: string) {
  const id = startPendingSave({ kind, key, customer, amount, role: 'owner', revision });
  return (err?: unknown) => {
    if (err === undefined) return dismissPendingSave(id);
    if (isUncertainSaveError(err)) return resolvePendingSave(id, 'uncertain');
    refusePendingSave(id, err, '');
    if (records.some((r) => saveId(r) === id && r.status === 'failed')) dismissPendingSave(id);
  };
}

export const clearPendingSaves = () => change([]);
/** Of either role: a restore must not hide a save that nobody has checked. */
export const rolesWithOpenSaves = () => new Set(records.filter(r => isOpen(r) && r.scope === shopScope()).map((r) => r.role));
/** The server tidies spaces in a name, so names are compared without minding them. */
export const sameName = (a: string, b: string) =>
  a.trim().replace(/\s+/g, ' ').toLowerCase() === b.trim().replace(/\s+/g, ' ').toLowerCase();

function subscribe(fn: () => void) {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

export function usePendingSaves(role: 'owner' | 'staff'): PendingSaveRecord[] {
  const all = useSyncExternalStore(subscribe, () => records);
  // Strict role isolation: never leak another role's save outcomes after switching Owner <-> Staff.
  return all.filter((r) => r.role === role && r.scope === shopScope());
}
