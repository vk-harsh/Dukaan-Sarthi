import { pick } from '../../ui/kit';
import type { UILanguage } from '../../i18n/strings';
import React, { useEffect } from 'react';
import { ApprovalRequestState, Spotlight, TakeoverEventState } from '../../hooks/useOverlay';

export interface SkydiveOverlayProps {
  uiLang: UILanguage;
  spotlights: Spotlight[];
  approvalRequest: ApprovalRequestState | null;
  takeoverEvent: TakeoverEventState | null;
  isVisible: boolean;
  onDismissSpotlight: (id: string) => void;
  onApprove: () => void;
  onCancel: () => void;
  onGuide: () => void;
}

export const SkydiveOverlay: React.FC<SkydiveOverlayProps> = ({
  uiLang, spotlights,
  approvalRequest,
  takeoverEvent,
  isVisible,
  onDismissSpotlight,
  onApprove,
  onCancel,
  onGuide,
}) => {
  const t = (a: string, b: string, c: string) => pick(uiLang, a, b, c);
  useEffect(() => {
    if (!approvalRequest) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        onApprove();
      } else if (e.key === 'Escape') {
        e.preventDefault();
        onGuide();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [approvalRequest, onApprove, onGuide]);

  if (!isVisible) return null;

  return (
    <div className="fixed inset-0 pointer-events-none z-50 overflow-hidden">
      {/* SVG Spotlight & Trajectory Layer */}
      <svg className="absolute inset-0 w-full h-full">
        

        {spotlights.map((s) => {
          const pad = 8;
          const x = Math.max(4, s.bounds.x - pad);
          const y = Math.max(4, s.bounds.y - pad);
          const w = s.bounds.w + pad * 2;
          const h = s.bounds.h + pad * 2;
          const cx = x + w / 2;
          const cy = y + h / 2;
          const r = Math.max(w, h) / 2 + 6;

          return (
            <g key={s.id}>
              {s.style === 'circle' ? (
                <circle
                  cx={cx}
                  cy={cy}
                  r={r}
                  fill="rgba(59, 130, 246, 0.1)"
                  stroke="#3b82f6"
                  strokeWidth={3}
                  strokeDasharray="8 4"
                />
              ) : (
                <rect
                  x={x}
                  y={y}
                  width={w}
                  height={h}
                  rx={12}
                  fill="rgba(59, 130, 246, 0.1)"
                  stroke="#3b82f6"
                  strokeWidth={3}
                />
              )}

              {s.style === 'arrow' && (
                <line
                  x1={Math.max(20, cx - 80)}
                  y1={Math.max(20, cy - 80)}
                  x2={cx - 12}
                  y2={cy - 12}
                  stroke="#60a5fa"
                  strokeWidth={3}
                  strokeLinecap="round"
                />
              )}
            </g>
          );
        })}
      </svg>

      {/* Spotlight Instruction Tooltips */}
      {spotlights.map((s) => {
        const top =
          s.tooltipPosition === 'top'
            ? Math.max(12, s.bounds.y - 92)
            : Math.min(window.innerHeight - 100, s.bounds.y + s.bounds.h + 14);
        const left = Math.max(16, Math.min(window.innerWidth - 300, s.bounds.x));

        return (
          <div
            key={`${s.id}-tip`}
            style={{ top, left }}
            className="pointer-events-auto fixed z-50 w-72 rounded-xl border border-brand-500/50 bg-surface-900/95 p-3 shadow-2xl text-surface-50"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-base font-bold text-brand-400">{s.stepTitle}</span>
              <button
                type="button" style={{minHeight:44}}
                onClick={() => onDismissSpotlight(s.id)}
                className="text-base text-surface-400 hover:text-surface-200"
              >
                {t('Hatayein','हटाएँ','Dismiss')}
              </button>
            </div>
            <p className="mt-1 text-base text-surface-200">{s.instruction}</p>
          </div>
        );
      })}

      {/* Takeover Kill-Switch Toast */}
      {takeoverEvent && (
        <div className="fixed top-4 left-1/2 -translate-x-1/2 z-50 rounded-full border border-red-500/60 bg-red-950/90 px-5 py-2 text-base font-semibold text-red-200 shadow-2xl">
          {t('Sarthi ruk gaya','सारथी रुक गया','Sarthi stopped')}
        </div>
      )}

      {/* Approval Gate Confirmation Bar */}
      {approvalRequest && (
        <div className="approval-bar pointer-events-auto flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <span className="badge-warning uppercase">{approvalRequest.riskLevel} risk</span>
              <span className="text-sm font-semibold text-surface-100">{t('Manzoori chahiye','मंज़ूरी चाहिए','Approval required')}</span>
            </div>
            <p className="mt-1 text-base text-surface-300">{approvalRequest.actionSummary}</p>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button" style={{minHeight:44}}
              data-agent-id="approval-approve"
              onClick={onApprove}
              className="btn-primary py-2 px-4 text-base"
            >
              {t('Haan (Enter)','हाँ (Enter)','Approve (Enter)')}
            </button>
            <button
              type="button" style={{minHeight:44}}
              data-agent-id="approval-cancel"
              onClick={onCancel}
              className="btn-danger py-2 px-4 text-base"
            >
              {t('Rokein','रोकें','Cancel')}
            </button>
            <button
              type="button" style={{minHeight:44}}
              data-agent-id="approval-guide"
              onClick={onGuide}
              className="btn-secondary py-2 px-4 text-base"
            >
              {t('Sirf dikhayein (Esc)','सिर्फ़ दिखाएँ (Esc)','Guide only (Esc)')}
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
