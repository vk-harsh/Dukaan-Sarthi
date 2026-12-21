/**
 * Half-finished work kept on this computer, and which shop records it was started on.
 *
 * The server names the open records with a scope that changes with every restore. A draft holds product ids and an
 * idempotency key of its own records, so with other records it must not be opened again.
 */

export const BILL_DRAFT = 'dukaan.bill.v2';
export const KHATA_DRAFT = 'dukaan.khata.v1';
export const PURCHASE_DRAFT = 'maal.purchase.v1';

let scope = '';
export const shopScope = () => scope;
export const setShopScope = (next: string) => {
  scope = next;
};

export function readDraft<T extends object>(store: string): T | null {
  try {
    const draft = JSON.parse(window.localStorage.getItem(store) || 'null') as (T & { scope?: string }) | null;
    if (!draft || typeof draft !== 'object') return null;
    return draft.scope && scope && draft.scope !== scope ? null : draft;
  } catch {
    return null; // storage blocked or damaged
  }
}

export function writeDraft(store: string, draft: object | null) {
  try {
    if (draft) window.localStorage.setItem(store, JSON.stringify({ ...draft, scope }));
    else window.localStorage.removeItem(store);
  } catch {
    // Without storage, or with a full disk, the form still works; it is only not remembered.
  }
}

/** The server refused this window's work, because the records were restored after it was opened. */
export const SHOP_CHANGED = 'dukaan:shop-changed';

export type UnsavedWork = 'bill' | 'khata' | 'purchase';
export function unsavedWork(): UnsavedWork[] {
  const bill = readDraft<{ lines?: unknown[] }>(BILL_DRAFT);
  const khata = readDraft<{ amount?: string }>(KHATA_DRAFT);
  const found: UnsavedWork[] = [];
  if (bill?.lines?.length) found.push('bill');
  if (khata?.amount) found.push('khata');
  if (readDraft(PURCHASE_DRAFT)) found.push('purchase');
  return found;
}

export function clearDrafts() {
  [BILL_DRAFT, KHATA_DRAFT, PURCHASE_DRAFT].forEach((store) => writeDraft(store, null));
}

/** What became of one save, once the server has said so. A form still showing that save listens for it. */
export const SAVE_SETTLED = 'dukaan:save-settled';
export interface SettledSave {
  kind: 'bill' | 'khata' | 'payment';
  key: string;
  /** false: what was saved is an earlier version of what the form shows now. */
  same: boolean;
}

/** The saved form is done with; a form changed since then needs a key of its own, or it could never be saved. */
export function settleSave(settled: SettledSave) {
  const store = settled.kind === 'bill' ? BILL_DRAFT : KHATA_DRAFT;
  const draft = readDraft<{ key?: string }>(store);
  if (draft?.key === settled.key) writeDraft(store, settled.same ? null : { ...draft, key: crypto.randomUUID() });
  window.dispatchEvent(new CustomEvent<SettledSave>(SAVE_SETTLED, { detail: settled }));
}
