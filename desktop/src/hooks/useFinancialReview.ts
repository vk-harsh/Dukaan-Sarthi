import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react';
import { getWindowSessionId, useApi } from './useApi';

export interface Approval {
  operation_id: string;
  draft_id: string;
  draft_revision: number;
  session_id: string;
  input_source: 'manual';
}

interface Form {
  kind: 'billing' | 'payment' | 'khata';
  body: object;
  summary: Record<string, unknown>;
  save: (approval: Approval) => Promise<string | undefined>;
}

// One mounted financial form per renderer. Its promise belongs only to the
// exact submitter, unlike a window-wide notification from any manual save.
let current: Form | null = null;
const listeners = new Set<() => void>();
function subscribe(fn: () => void) {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}
const getForm = () => current;
/** Someone is in the middle of a bill or khata entry. */
export const hasOpenForm = () => current !== null;
let sequence = Date.now();

export function useFinancialForm(form: Form | null) {
  const latest = useRef(form);
  const signature = JSON.stringify(form);
  useLayoutEffect(() => { latest.current = form; });
  useLayoutEffect(() => {
    if (!form) return;
    current = { ...form, save: approval => latest.current!.save(approval) };
    listeners.forEach(fn => fn());
    return () => {
      current = null;
      listeners.forEach(fn => fn());
    };
  }, [signature]);
}

export function useFinancialReview(target: string | null, operation?: string) {
  const form = useSyncExternalStore(subscribe, getForm);
  const { request } = useApi();
  const [bound, setBound] = useState<{ form: Form; approval: Approval }>();
  const [failed, setFailed] = useState(false);
  const applies = target === 'form.khata_add' ? form && form.kind !== 'billing'
    : (target === 'billing.pos' || target === 'billing.save') && form?.kind === 'billing';
  const op = applies ? operation : undefined;
  const synced = useRef<Form | null>(null);
  // Once the form is saved, emptied or left, "make it 5" must not find it any more.
  useEffect(() => {
    if (form) return;
    const timer = window.setTimeout(() => {
      const last = synced.current;
      if (!last || current) return;
      synced.current = null;
      void request('post', '/api/assistant/draft', {
        kind: 'close', session_id: getWindowSessionId(), draft_id: (last.body as { idempotency_key: string }).idempotency_key,
      }).catch(() => {});
    }, 100);
    return () => window.clearTimeout(timer);
  }, [form, request]);
  useEffect(() => {
    setBound(undefined);
    setFailed(false);
    // Closing the review while a commit is in flight must not advance its revision.
    if (!form || (!op && synced.current === form)) return;
    synced.current = form;
    let live = true;
    const session_id = getWindowSessionId();
    const { kind, summary, body } = form;
    void request<{ accepted: boolean; draft_id: string; revision: number }>('post', '/api/assistant/draft', {
      kind: kind === 'billing' ? 'billing' : 'khata',
      data: summary, client_seq: ++sequence, session_id,
      draft_id: (body as { idempotency_key: string }).idempotency_key,
      ...(op ? { operation_id: op, review: { kind, body } } : {}),
    }).then(r => {
      if (!live || !op) return;
      if (!r.accepted || !r.draft_id || !r.revision) { setFailed(true); return; }
      setBound({ form, approval: { session_id, operation_id: op, draft_id: r.draft_id,
        draft_revision: r.revision, input_source: 'manual' } });
    }).catch(() => { if (live && op) setFailed(true); });
    return () => { live = false; };
  }, [form, op, request]);
  const ready = bound && !bound.form.summary.problem && bound.form === form && bound.approval.operation_id === op;
  return {
    summary: applies ? form?.summary : undefined, failed,
    submit: ready ? () => current === bound.form ? bound.form.save(bound.approval) : Promise.resolve(undefined) : undefined,
  };
}
