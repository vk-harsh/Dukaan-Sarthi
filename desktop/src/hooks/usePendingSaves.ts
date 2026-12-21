import { useSyncExternalStore } from 'react';
import { shopScope } from './shopDrafts';

export type SaveKind = 'bill' | 'khata' | 'payment';
export type SaveStatus = 'saving' | 'saved' | 'failed' | 'uncertain' | 'not_found';

export interface PendingSaveRecord {
  key: string;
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
}

const STORAGE_KEY = 'dukaan.pending_saves.v1';
const listeners = new Set<() => void>();

/** Credit and payment live in different books, so one form key can stand for one save in each. */
export const saveId = (r: Pick<PendingSaveRecord, 'kind' | 'key'>) => `${r.kind}:${r.key}`;
const isOpen = (r: PendingSaveRecord) => r.status === 'saving' || r.status === 'uncertain' || r.status === 'not_found';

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

function change(next: PendingSaveRecord[]) {
  records = next;
  try {
    // In-flight and unanswered saves survive a reload (never credentials or tokens).
    if (records.length) sessionStorage.setItem(STORAGE_KEY, JSON.stringify(records));
    else sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // sessionStorage unavailable
  }
  listeners.forEach((fn) => fn());
}

export function isUncertainSaveError(err: unknown): boolean {
  const status = (err as { status?: number } | null)?.status;
  if (typeof status !== 'number') return true; // network drop, abort, timeout, lost response
  return status >= 500 || status === 408 || status === 0;
}

/** Finished ones make room for the new save. Unanswered ones stay until somebody has dealt with them. */
export function startPendingSave(item: Omit<PendingSaveRecord, 'status' | 'startedAt' | 'scope'>): string {
  const id = saveId(item);
  const kept = records.filter((r) => isOpen(r) && saveId(r) !== id);
  change([{ ...item, scope: shopScope(), status: 'saving', startedAt: Date.now() }, ...kept]);
  return id;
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

export const clearPendingSaves = () => change([]);
/** Of either role: a restore must not hide a save that nobody has checked. */
export const rolesWithOpenSaves = () => new Set(records.filter(isOpen).map((r) => r.role));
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
  return all.filter((r) => r.role === role);
}
