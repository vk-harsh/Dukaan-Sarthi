import { useMemo } from 'react';
import type { NamedTotal } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { pick, rupees } from '../../ui/kit';
import { paymentName, share } from './conclusions';
import { EChart } from './EChart';

const MODE_COLORS: Record<string, string> = {
  cash: '#059669', // emerald-600
  upi: '#2563eb',  // brand-600
  bank: '#475569', // slate-600
  udhaar: '#d97706', // amber-600
};

const MODE_DOTS: Record<string, string> = {
  cash: 'bg-emerald-600',
  upi: 'bg-brand-600',
  bank: 'bg-slate-600 dark:bg-slate-400',
  udhaar: 'bg-amber-600',
};

/** Payment method mix with an accessible stacked/legend list and optional compact ECharts bar. */
export function PaymentBreakdown({
  rows,
  total,
  uiLang,
  dark,
  compact = false,
}: {
  rows: NamedTotal[];
  total: number;
  uiLang: UILanguage;
  dark: boolean;
  compact?: boolean;
}) {
  const safeTotal = total > 0 ? total : rows.reduce((s, r) => s + Math.max(0, r.total), 0);
  const option = useMemo(() => {
    const names = rows.map((r) => paymentName(uiLang, r.name));
    return {
      animation: false,
      grid: { left: 8, right: 16, top: 8, bottom: 8, containLabel: true },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        confine: true,
        backgroundColor: dark ? '#1e293b' : '#ffffff',
        borderColor: dark ? '#334155' : '#e2e8f0',
        textStyle: { color: dark ? '#f1f5f9' : '#0f172a', fontSize: 13 },
        formatter: (params: Array<{ dataIndex: number }>) => {
          const r = rows[params[0].dataIndex];
          const pct = safeTotal > 0 ? share(r.total, safeTotal) : '0%';
          return `<b>${paymentName(uiLang, r.name)}</b><br>${rupees(r.total)} (${pct})`;
        },
      },
      xAxis: {
        type: 'value',
        show: false,
      },
      yAxis: {
        type: 'category',
        inverse: true,
        data: names,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: dark ? '#cbd5e1' : '#334155', fontSize: 13, fontWeight: 600 },
      },
      series: [
        {
          type: 'bar',
          barMaxWidth: 22,
          data: rows.map((r) => ({
            value: Math.max(0, r.total),
            itemStyle: { color: MODE_COLORS[r.name] ?? '#64748b', borderRadius: [0, 5, 5, 0] },
          })),
        },
      ],
    };
  }, [rows, safeTotal, uiLang, dark]);

  if (rows.length === 0 || safeTotal <= 0) {
    return (
      <p className="py-4 text-sm text-slate-600 dark:text-slate-400">
        {pick(uiLang, 'Is dauraan koi payment nahi mila.', 'इस दौरान कोई भुगतान नहीं मिला।', 'No payments recorded in this period.')}
      </p>
    );
  }

  return (
    <div className="space-y-3">
      {/* Proportional stacked bar (visual quick read, accessible via table/list below) */}
      <div className="flex h-3 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800" aria-hidden="true">
        {rows.map((r) => {
          const pct = safeTotal > 0 ? (Math.max(0, r.total) * 100) / safeTotal : 0;
          if (pct <= 0) return null;
          return (
            <div
              key={r.name}
              style={{ width: `${pct}%`, backgroundColor: MODE_COLORS[r.name] ?? '#64748b' }}
              title={`${paymentName(uiLang, r.name)}: ${rupees(r.total)} (${share(r.total, safeTotal)})`}
            />
          );
        })}
      </div>

      {!compact && rows.length >= 2 && (
        <EChart
          option={option}
          height={Math.max(110, rows.length * 40)}
          label={pick(uiLang, 'Payment tareeke ka hisaab', 'भुगतान के तरीकों का हिसाब', 'Payment method breakdown')}
        />
      )}

      <ul className="divide-y divide-slate-100 dark:divide-slate-800">
        {rows.map((r) => {
          const pct = safeTotal > 0 ? share(r.total, safeTotal) : '0%';
          return (
            <li key={r.name} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <span className="flex min-w-0 items-center gap-2 font-medium text-slate-800 dark:text-slate-100">
                <span aria-hidden="true" className={`h-2.5 w-2.5 shrink-0 rounded-full ${MODE_DOTS[r.name] ?? 'bg-slate-500'}`} />
                <span className="truncate">{paymentName(uiLang, r.name)}</span>
              </span>
              <span className="flex items-center gap-3 tabular-nums">
                <span className="text-slate-500 dark:text-slate-400">{pct}</span>
                <span className="font-semibold text-slate-900 dark:text-slate-50">{rupees(r.total)}</span>
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
