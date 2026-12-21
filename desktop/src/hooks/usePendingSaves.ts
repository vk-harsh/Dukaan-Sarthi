import { useSyncExternalStore } from 'react';

export type SaveKind = 'bill' | 'khata' | 'payment';
export type SaveStatus = 'saving' | 'saved' | 'failed' | 'uncertain' | 'not_found';

export interface PendingSaveRecord {
  key: string;
  kind: SaveKind;
  customer: string;
  amount: number;
  role: 'owner' | 'staff';
  status: SaveStatus;
  reference?: string;
  error?: string;
  startedAt: number;
  checkedAt?: number;
}

const STORAGE_KEY = 'dukaan.pending_saves.v1';
const listeners = new Set<() => void>();

function loadSaved(): PendingSaveRecord[] {
  try {
    const raw = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || '[]');
    if (!Array.isArray(raw)) return [];
    return raw
      .filter(
        (r): r is PendingSaveRecord =>
          Boolean(r) &&
          typeof r.key === 'string' &&
          ['bill', 'khata', 'payment'].includes(r.kind) &&
          ['owner', 'staff'].includes(r.role) &&
          ['saving', 'saved', 'failed', 'uncertain', 'not_found'].includes(r.status),
      )
      .map((r) => (r.status === 'saving' ? { ...r, status: 'uncertain' } : r));
  } catch {
    return [];
  }
}

let records: PendingSaveRecord[] = loadSaved();

function persist() {
  try {
    // Keep in-flight, uncertain, and un-dismissed records across reloads (never credentials/tokens).
    const kept = records.slice(0, 5);
    if (kept.length) sessionStorage.setItem(STORAGE_KEY, JSON.stringify(kept));
    else sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // sessionStorage unavailable
  }
}

function emit() {
  persist();
  listeners.forEach((fn) => fn());
}

export function isUncertainSaveError(err: unknown): boolean {
  const status = (err as { status?: number } | null)?.status;
  if (typeof status !== 'number') return true; // network drop, abort, timeout, lost response
  return status >= 500 || status === 408 || status === 0;
}

export function startPendingSave(item: Omit<PendingSaveRecord, 'status' | 'startedAt'>) {
  const next: PendingSaveRecord = { ...item, status: 'saving', startedAt: Date.now() };
  records = [next, ...records.filter((r) => r.key !== item.key)].slice(0, 5);
  emit();
}

export function resolvePendingSave(
  key: string,
  status: Exclude<SaveStatus, 'saving'>,
  patch?: { reference?: string; error?: string; checkedAt?: number },
) {
  let changed = false;
  records = records.map((r) => {
    if (r.key !== key) return r;
    changed = true;
    return { ...r, status, ...patch };
  });
  if (changed) emit();
}

export function dismissPendingSave(key: string) {
  const next = records.filter((r) => r.key !== key);
  if (next.length !== records.length) {
    records = next;
    emit();
  }
}

export function clearPendingSaves() {
  if (!records.length) return;
  records = [];
  emit();
}

function subscribe(fn: () => void) {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

export function usePendingSaves(role: 'owner' | 'staff'): PendingSaveRecord[] {
  const all = useSyncExternalStore(subscribe, () => records);
  // Strict role isolation: never leak another role's save outcomes after switching Owner <-> Staff.
  return all.filter((r) => r.role === role);
}
