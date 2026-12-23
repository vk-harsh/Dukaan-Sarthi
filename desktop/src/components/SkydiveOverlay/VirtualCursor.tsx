import {pick} from '../../ui/kit';
import type {UILanguage} from '../../i18n/strings';
import React, { useEffect, useRef, useState } from 'react';
import { SarthiActionStep } from '../../registry/actionRegistry';

/** The review card and the docked chat above it share the screen height. */
export const REVIEW_HEIGHT = '50vh';

interface ReviewItem {
  product_name: string;
  quantity: number;
  unit_price: number;
  discount_pct?: number;
}

export interface VirtualCursorState {
  active: boolean;
  phase: 'idle' | 'animating' | 'guiding' | 'waiting_approval';
  mode: 'guide' | 'approve' | 'handsfree';
  downgradedFromAuto?: boolean;
  targetId: string | null;
  targetRect: { left: number; top: number; width: number; height: number } | null;
  label: string;
  hinglishLabel: string;
  step?: SarthiActionStep;
  financialReview?: boolean;
  reviewSummary?: Record<string, unknown>;
  reviewReady?: boolean;
  reviewFailed?: boolean;
}

interface VirtualCursorProps {
  uiLang: UILanguage;
  cursor: VirtualCursorState;
  onAnimationArrived: () => void;
  onConfirmApproval: () => void;
  onCancelApproval: () => void;
  onKillSwitch: (reason: 'double_esc' | 'mouse_move' | 'typing') => void;
}

export const VirtualCursor: React.FC<VirtualCursorProps> = ({
  uiLang, cursor,
  onAnimationArrived,
  onConfirmApproval,
  onCancelApproval,
  onKillSwitch,
}) => {
  const t = (a: string, b: string, c: string) => pick(uiLang, a, b, c);
  const [pos, setPos] = useState<{ x: number; y: number }>({ x: 320, y: 240 });
  const posRef = useRef<{ x: number; y: number }>({ x: 320, y: 240 });
  const rafRef = useRef<number | null>(null);
  const lastEscTimeRef = useRef<number>(0);
  const lastMouseRef = useRef<{ x: number; y: number } | null>(null);

  const arrivedCbRef = useRef(onAnimationArrived);
  arrivedCbRef.current = onAnimationArrived;
  const confirmCbRef = useRef(onConfirmApproval);
  confirmCbRef.current = onConfirmApproval;
  const cancelCbRef = useRef(onCancelApproval);
  cancelCbRef.current = onCancelApproval;
  const killCbRef = useRef(onKillSwitch);
  killCbRef.current = onKillSwitch;

  // Quadratic Bezier glide along (1-t)^2 P0 + 2(1-t)t P1 + t^2 P2
  useEffect(() => {
    if (!cursor.active || !cursor.targetRect || cursor.phase !== 'animating') {
      return;
    }
    const start = { ...posRef.current };
    const end = {
      x: cursor.targetRect.left + cursor.targetRect.width / 2,
      y: cursor.targetRect.top + cursor.targetRect.height / 2,
    };
    const midX = (start.x + end.x) / 2;
    const midY = Math.min(start.y, end.y) - Math.min(90, Math.abs(end.x - start.x) * 0.25 + 24);
    const durationMs = 340;
    const startedAt = performance.now();

    const tick = (now: number) => {
      const rawT = Math.min(1, (now - startedAt) / durationMs);
      // Smooth ease-out cubic
      const t = 1 - Math.pow(1 - rawT, 3);
      const omt = 1 - t;
      const x = omt * omt * start.x + 2 * omt * t * midX + t * t * end.x;
      const y = omt * omt * start.y + 2 * omt * t * midY + t * t * end.y;
      posRef.current = { x, y };
      setPos({ x, y });
      if (rawT < 1) {
        rafRef.current = requestAnimationFrame(tick);
      } else {
        arrivedCbRef.current();
      }
    };

    rafRef.current = requestAnimationFrame(tick);
    return () => {
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
    };
  }, [cursor.active, cursor.phase, cursor.targetRect]);

  // Keyboard & Kill-switch handlers:
  // - Double Esc (<650ms) aborts at any active stage.
  // - Single Esc cancels pending Approve pill.
  // - Enter confirms pending Approve pill.
  // - Physical mouse move (>8px) during active animation aborts.
  // - Typing in another input aborts active cursor animation/guide.
  useEffect(() => {
    if (!cursor.active) {
      lastMouseRef.current = null;
      return;
    }

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        const now = Date.now();
        if (now - lastEscTimeRef.current <= 650) {
          e.preventDefault();
          lastEscTimeRef.current = 0;
          killCbRef.current('double_esc');
          return;
        }
        lastEscTimeRef.current = now;
        if (cursor.phase === 'waiting_approval' || cursor.phase === 'guiding') {
          e.preventDefault();
          cancelCbRef.current();
        }
        return;
      }

      const activeEl = document.activeElement as HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement | null;
      const isReviewApproveBtn = Boolean(
        activeEl && activeEl.getAttribute && activeEl.getAttribute('data-testid') === 'sarthi-confirm-btn'
      );
      const isWriteConfirm = cursor.step?.risk === 'write_confirm';
      // Night 5C safety invariant: financial writes require clicking Approve or pressing Enter
      // WHILE the Approve button itself has focus. Chat Enter, scanner Enter, and unfocused Enter NEVER authorize.
      // Never swallow Enter on unrelated navigation buttons (e.g. "Talk to Sarthi").
      if (e.key === 'Enter' && cursor.phase === 'waiting_approval' && isWriteConfirm) {
        if (!isReviewApproveBtn) {
          return;
        }
        return;
      }
      const activeTag = (activeEl?.tagName || '').toLowerCase();
      const hasPendingInput =
        (activeTag === 'input' || activeTag === 'textarea') && Boolean(activeEl && 'value' in activeEl && activeEl.value.trim().length > 0);
      const isSelect = activeTag === 'select';
      if (e.key === 'Enter' && cursor.phase === 'waiting_approval' && !hasPendingInput && !isSelect) {
        e.preventDefault();
        confirmCbRef.current();
        return;
      }

      // Abort if user starts typing manually during cursor animation
      if (cursor.phase === 'animating' && e.key.length === 1 && !e.ctrlKey && !e.metaKey) {
        killCbRef.current('typing');
      }
    };

    const onMouseMove = (e: MouseEvent) => {
      if (cursor.phase !== 'animating') {
        return;
      }
      if (!lastMouseRef.current) {
        lastMouseRef.current = { x: e.clientX, y: e.clientY };
        return;
      }
      const dx = Math.abs(e.clientX - lastMouseRef.current.x);
      const dy = Math.abs(e.clientY - lastMouseRef.current.y);
      if (dx > 8 || dy > 8) {
        killCbRef.current('mouse_move');
      }
    };

    window.addEventListener('keydown', onKeyDown, true);
    window.addEventListener('mousemove', onMouseMove, true);
    return () => {
      window.removeEventListener('keydown', onKeyDown, true);
      window.removeEventListener('mousemove', onMouseMove, true);
    };
  }, [cursor.active, cursor.phase]);

  if (!cursor.active || !cursor.targetRect) {
    return null;
  }

  const rect = cursor.targetRect;
  const summary = cursor.financialReview ? cursor.reviewSummary : cursor.step?.payload;
  const items: ReviewItem[] = Array.isArray(summary?.items) ? summary.items : [];
  const rs = (value: unknown) => `₹${Number(value).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
  const tooltipTop = Math.min(window.innerHeight - 110, Math.max(12, rect.top + rect.height + 10));
  const tooltipLeft = Math.min(window.innerWidth - 340, Math.max(12, rect.left));

  return (
    <div
      data-testid="sarthi-virtual-cursor-layer"
      data-phase={cursor.phase}
      data-target={cursor.targetId || ''}
      className="fixed inset-0 z-50 pointer-events-none select-none"
    >
      {!cursor.financialReview && <>
      {/* Pulsing Target Highlight */}
      <div
        data-testid="sarthi-cursor-highlight"
        style={{
          left: rect.left - 4,
          top: rect.top - 4,
          width: rect.width + 8,
          height: rect.height + 8,
        }}
        className={`fixed rounded-xl border-2 transition-all duration-200 ${
          cursor.phase === 'waiting_approval'
            ? 'border-amber-500 bg-amber-400/10 ring-4 ring-amber-400/30'
            : 'border-blue-500 bg-blue-500/10 ring-4 ring-blue-400/30 animate-pulse'
        }`}
      />

      {/* Animated SVG Virtual Cursor */}
      <svg
        data-testid="sarthi-virtual-cursor"
        width="28"
        height="28"
        viewBox="0 0 28 28"
        style={{
          transform: `translate3d(${Math.round(pos.x - 4)}px, ${Math.round(pos.y - 3)}px, 0)`,
        }}
        className="fixed top-0 left-0 drop-shadow-md transition-none"
      >
        <path
          d="M4 3 L22 13 L14 16 L11 24 Z"
          fill={cursor.phase === 'waiting_approval' ? '#f59e0b' : '#2563eb'}
          stroke="#ffffff"
          strokeWidth="2"
          strokeLinejoin="round"
        />
      </svg>
      </>}

      {/* Guide Tooltip OR Compact Approve Confirmation Pill */}
      <div
        data-testid="sarthi-cursor-pill"
        style={cursor.financialReview
          ? { bottom: 8, right: 10, width: 340, maxWidth: 'calc(100vw - 20px)', maxHeight: REVIEW_HEIGHT, display: 'flex', flexDirection: 'column', overflowWrap: 'anywhere' }
          : { top: tooltipTop, left: tooltipLeft }}
        className="fixed max-w-xs rounded-2xl border border-blue-200 bg-white/95 px-3.5 py-2.5 text-base shadow-xl dark:border-blue-700 dark:bg-slate-900/95 pointer-events-auto"
      >
        <div className="flex items-center justify-between gap-2 font-semibold text-slate-900 dark:text-slate-100">
          <span>{cursor.financialReview ? t('Jaanch karein', 'जाँच करें', 'Review transaction') :
            uiLang === 'en' ? (cursor.label || cursor.hinglishLabel) : (cursor.hinglishLabel || cursor.label)}</span>
          {cursor.downgradedFromAuto && (
            <span
              data-testid="sarthi-auto-downgraded-badge"
              className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-800 dark:bg-amber-900/50 dark:text-amber-200"
            >
              Auto -&gt; Approve
            </span>
          )}
        </div>

        {cursor.phase === 'guiding' && (
          <div className="mt-1 flex items-center justify-between gap-2 text-[11px] text-blue-700 dark:text-blue-300">
            <span>{t('Yahan khud click karein','यहाँ खुद क्लिक करें','Click here yourself')}</span>
            <button
              type="button" style={{ minHeight: 44 }}
              onClick={onCancelApproval}
              className="rounded px-1.5 py-0.5 text-[10px] font-medium hover:bg-blue-50 dark:hover:bg-slate-800"
            >
              {t('Hatayein [Esc]','हटाएँ [Esc]','Dismiss [Esc]')}
            </button>
          </div>
        )}

        {cursor.phase === 'waiting_approval' && (
          <div className="mt-2 flex min-h-0 flex-col gap-2" data-testid="sarthi-review-box">
            {cursor.step?.risk === 'write_confirm' && summary && (
              <div className="rounded-lg border border-amber-200 bg-amber-50/80 min-h-0 overflow-y-auto px-2.5 py-1.5 text-sm text-amber-950 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-100">
                {Boolean(summary.customer) && (
                  <div><strong>{t('Grahak', 'ग्राहक', 'Customer')}:</strong> {String(summary.customer)}</div>
                )}
                {summary.amount != null && Number(summary.amount) > 0 && (
                  <div><strong>{summary.total ? t('Kul', 'कुल', 'Total') : t('Raashi', 'राशि', 'Amount')}:</strong> {rs(summary.amount)}</div>
                )}
                {Boolean(summary.entry_type) && (
                  <div><strong>{t('Prakaar', 'प्रकार', 'Entry')}:</strong> {summary.entry_type === 'credit' ? t('Jama (payment)', 'जमा (भुगतान)', 'Payment received') : t('Udhaar (credit)', 'उधार (क्रेडिट)', 'Credit given')}</div>
                )}
                {Boolean(summary.payment_mode) && (
                  <div><strong>{t('Mode', 'माध्यम', 'Payment')}:</strong> {summary.payment_mode === 'cash' ? t('Cash', 'कैश', 'Cash') : summary.payment_mode === 'udhaar' ? t('Udhaar', 'उधार', 'Credit') : String(summary.payment_mode).toUpperCase()}</div>
                )}
                {summary.paid != null && <div><strong>{t('Mila', 'मिला', 'Paid')}:</strong> {rs(summary.paid)}</div>}
                {summary.due != null && <div><strong>{t('Udhaar', 'उधार', 'On credit')}:</strong> {rs(summary.due)}</div>}
                {items.map((line, i) => (
                  <div key={i} className="border-t border-amber-200 py-0.5 dark:border-amber-800">
                    {line.product_name}
                    <div className="tabular-nums">
                      {line.quantity || '?'} × {line.unit_price > 0 ? rs(line.unit_price) : t('rate nahi hai', 'रेट नहीं है', 'no price')}
                      {Boolean(line.discount_pct) && ` − ${line.discount_pct}% ${t('chhoot', 'छूट', 'discount')}`}
                    </div>
                  </div>
                ))}
                {Boolean(summary.note) && <div>{String(summary.note)}</div>}
              </div>
            )}
            {cursor.financialReview && !cursor.reviewReady && <p role="status" className="text-sm">
              {summary?.problem ? String(summary.problem) : cursor.reviewFailed ? t('Dobara shuru karein.', 'फिर से शुरू करें।', 'Review expired. Start again.')
                : t('Form jaanch rahe hain…', 'फ़ॉर्म की जाँच जारी है…', 'Checking the draft…')}
            </p>}
            <div className="flex items-center gap-2">
              <button
                type="button" style={{ minHeight: 44 }}
                key={cursor.reviewReady ? 'ready' : 'pending'}
                disabled={cursor.financialReview && !cursor.reviewReady}
                autoFocus={cursor.step?.risk === 'write_confirm' && !cursor.financialReview}
                data-testid="sarthi-confirm-btn"
                onClick={event => { if (event.isTrusted) onConfirmApproval(); }}
                className="rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-50 hover:bg-blue-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400"
              >
                {cursor.step?.risk === 'write_confirm'
                  ? t('Haan, Save karein', 'हाँ, सेव करें', 'Approve & Save')
                  : t('Haan, karein', 'हाँ, करें', 'Yes, do it')}
              </button>
              <button
                type="button" style={{ minHeight: 44 }}
                data-testid="sarthi-cancel-btn"
                onClick={onCancelApproval}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
              >
                {t('Rokein [Esc]', 'रोकें [Esc]', 'Cancel [Esc]')}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
