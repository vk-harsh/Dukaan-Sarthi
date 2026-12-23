import { useMemo } from 'react';
import type { DayTotal, SalesForecast } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { pick, rupees } from '../../ui/kit';
import { formatINRCompact } from '../../utils/formatters';
import { dateLabel, weekdayName, weekdayOf } from './conclusions';
import { EChart } from './EChart';

/** Daily sales as a solid line, then the expected sales as a dashed line inside its low-high band.
 *  When only 0 or 1 day has sales, renders a calm summary box instead of a giant isolated dot chart. */
export function SalesChart({
  days,
  forecast,
  title,
  uiLang,
  dark,
  height = 260,
}: {
  days: DayTotal[];
  forecast: SalesForecast | null;
  title: string;
  uiLang: UILanguage;
  dark: boolean;
  height?: number;
}) {
  const activeDays = useMemo(() => days.filter((d) => d.total !== 0), [days]);

  const option = useMemo(() => {
    if (days.length === 0) return null;
    const line = dark ? '#3b82f6' : '#2563eb';
    const areaFill = dark ? 'rgba(59,130,246,0.14)' : 'rgba(37,99,235,0.10)';
    const forecastColor = dark ? '#60a5fa' : '#1d4ed8';
    const ink = dark ? '#94a3b8' : '#475569';
    const grid = dark ? '#253046' : '#e2e8f0';
    const today = days[days.length - 1];
    const ahead = forecast?.days ?? [];
    const running = ahead.length > 0 && ahead[0].business_date <= today.business_date;
    const over = running ? days.slice(0, -1) : days;
    const dates = [...over, ...ahead].map((d) => d.business_date);
    // The dashed line starts from the last full day, so it reads as one continuous series.
    const last = over[over.length - 1]?.total ?? null;
    const after = (field: 'expected' | 'low' | 'high') =>
      ahead.length ? [...over.slice(0, -1).map(() => null), ...(over.length ? [last] : []), ...ahead.map((d) => d[field])] : [];
    const low = after('low');
    const hidden = { type: 'line', symbol: 'none', silent: true, lineStyle: { opacity: 0 }, stack: 'band' };

    return {
      animation: false,
      grid: { left: 8, right: 24, top: 18, bottom: 8, containLabel: true },
      tooltip: {
        trigger: 'axis',
        confine: true,
        backgroundColor: dark ? '#0f172a' : '#ffffff',
        borderColor: grid,
        textStyle: { color: dark ? '#f1f5f9' : '#0f172a', fontSize: 13 },
        axisPointer: { lineStyle: { color: ink, type: 'dashed' } },
        formatter: (points: Array<{ dataIndex: number }>) => {
          const i = points[0].dataIndex;
          const day = `${weekdayName(uiLang, weekdayOf(dates[i]), true)}, ${dateLabel(uiLang, dates[i])}`;
          if (i < over.length) {
            return `<b>${rupees(over[i].total)}</b><br>${pick(uiLang, 'Asli bikri', 'असली बिक्री', 'Actual sales')} · ${day}`;
          }
          const d = ahead[i - over.length];
          // With little history there is no range yet, and "2,800 – 2,800" would look certain.
          const range = d.interval_available === false ? '' :
            `<br>${pick(uiLang, 'Sambhavit range', 'संभावित रेंज', 'Expected range')}: ${rupees(Math.round(d.low))} – ${rupees(Math.round(d.high))}`;
          const soFar = running && i === over.length ? `${pick(uiLang, 'Ab tak', 'अब तक', 'So far')} ${rupees(today.total)}<br>` : '';
          return `${soFar}<b>${pick(uiLang, 'Andaza', 'अंदाज़ा', 'Forecast')} ${rupees(Math.round(d.expected))}</b>${range}<br>${day}`;
        },
      },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: dates.map((d) => dateLabel(uiLang, d)),
        axisLabel: { color: ink, fontSize: 12, hideOverlap: true },
        axisLine: { lineStyle: { color: grid } },
        axisTick: { show: false },
      },
      yAxis: {
        type: 'value',
        axisLabel: { color: ink, fontSize: 12, formatter: (v: number) => formatINRCompact(v) },
        splitNumber: 4,
        splitLine: { lineStyle: { color: grid, type: 'dashed' } },
      },
      series: [
        {
          type: 'line',
          data: over.map((d) => d.total),
          symbol: 'circle',
          symbolSize: 7,
          showSymbol: days.length <= 14,
          smooth: false,
          lineStyle: { width: 2.5, color: line },
          itemStyle: { color: line },
          areaStyle: { color: areaFill },
        },
        { ...hidden, data: low },
        { ...hidden, data: after('high').map((h, i) => (h === null ? null : h - low[i]!)), areaStyle: { color: forecastColor, opacity: 0.14 } },
        {
          type: 'line',
          data: after('expected'),
          symbol: 'none',
          lineStyle: { width: 2, color: forecastColor, type: 'dashed' },
          itemStyle: { color: forecastColor },
        },
        {
          type: 'line',
          data: running ? [...over.map(() => null), today.total] : [],
          symbol: 'circle',
          showAllSymbol: true,
          symbolSize: 10,
          itemStyle: { color: line, borderColor: dark ? '#0f172a' : '#ffffff', borderWidth: 2 },
        },
      ],
    };
  }, [days, forecast, uiLang, dark]);

  if (activeDays.length === 0) {
    return (
      <div
        data-testid="sales-chart-empty"
        className="flex min-h-[120px] flex-col items-center justify-center rounded-lg border border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center dark:border-slate-700 dark:bg-slate-800/40"
      >
        <p className="text-base font-medium text-slate-800 dark:text-slate-100">
          {pick(uiLang, 'Is dauraan koi bikri nahi hui.', 'इस दौरान कोई बिक्री नहीं हुई।', 'No sales recorded in this period.')}
        </p>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
          {pick(
            uiLang,
            'Bill bante hi roz ki bikri ka trend yahan dikhega.',
            'बिल बनते ही रोज़ की बिक्री का ट्रेंड यहाँ दिखेगा।',
            'Your daily sales trend will appear here as soon as bills are saved.'
          )}
        </p>
      </div>
    );
  }

  if (activeDays.length === 1 && !(forecast?.enough_data && forecast.days.length > 0)) {
    const only = activeDays[0];
    return (
      <div
        data-testid="sales-chart-single-day"
        className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-slate-200 bg-slate-50 px-5 py-5 dark:border-slate-700 dark:bg-slate-800/50"
      >
        <div>
          <p className="text-sm font-medium text-slate-600 dark:text-slate-400">
            {weekdayName(uiLang, weekdayOf(only.business_date))}, {dateLabel(uiLang, only.business_date)}
          </p>
          <p className="mt-1 text-3xl font-bold tabular-nums text-slate-900 dark:text-slate-50">{rupees(only.total)}</p>
        </div>
        <p className="max-w-sm text-sm text-slate-600 dark:text-slate-400">
          {pick(
            uiLang,
            'Abhi sirf 1 din ki bikri hai. Aur dinon ke bill aane par yahan trend line aur tulna dikhegi.',
            'अभी सिर्फ़ 1 दिन की बिक्री है। और दिनों के बिल आने पर यहाँ ट्रेंड लाइन और तुलना दिखेगी।',
            'Only 1 day of sales recorded so far. Daily trend lines and comparisons will appear as more days of bills are added.'
          )}
        </p>
      </div>
    );
  }

  return option ? <EChart option={option} height={height} label={title} /> : null;
}
