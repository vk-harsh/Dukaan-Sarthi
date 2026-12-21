import { useMemo } from 'react';
import type { DayTotal, SalesForecast } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { pick, rupees } from '../../ui/kit';
import { formatINRCompact } from '../../utils/formatters';
import { dateLabel, weekdayName, weekdayOf } from './conclusions';
import { EChart } from './EChart';

/** Daily sales as a solid line, then the expected sales as a dashed line inside its low-high band.
 *  While today is still running it is a dot, so a morning never looks like a crash in sales. */
export function SalesChart({
  days,
  forecast,
  title,
  uiLang,
  dark,
}: {
  days: DayTotal[];
  forecast: SalesForecast | null;
  title: string;
  uiLang: UILanguage;
  dark: boolean;
}) {
  const option = useMemo(() => {
    const line = dark ? '#3b82f6' : '#2563eb';
    const ink = dark ? '#cbd5e1' : '#475569';
    const grid = dark ? '#334155' : '#e2e8f0';
    const today = days[days.length - 1];
    const ahead = forecast?.days ?? [];
    const running = ahead.length > 0 && ahead[0].business_date <= today.business_date;
    const over = running ? days.slice(0, -1) : days;
    const dates = [...over, ...ahead].map((d) => d.business_date);
    // The dashed line starts from the last full day, so it reads as one line carried on.
    const last = over[over.length - 1]?.total ?? null;
    const after = (field: 'expected' | 'low' | 'high') =>
      ahead.length ? [...over.slice(0, -1).map(() => null), ...(over.length ? [last] : []), ...ahead.map((d) => d[field])] : [];
    const low = after('low');
    const hidden = { type: 'line', symbol: 'none', silent: true, lineStyle: { opacity: 0 }, stack: 'band' };

    return {
      animation: false,
      grid: { left: 8, right: 32, top: 16, bottom: 8, containLabel: true },
      tooltip: {
        trigger: 'axis',
        confine: true,
        backgroundColor: dark ? '#1e293b' : '#ffffff',
        borderColor: grid,
        textStyle: { color: dark ? '#f1f5f9' : '#0f172a', fontSize: 14 },
        axisPointer: { lineStyle: { color: ink, type: 'solid' } },
        formatter: (points: Array<{ dataIndex: number }>) => {
          const i = points[0].dataIndex;
          const day = `${weekdayName(uiLang, weekdayOf(dates[i]), true)}, ${dateLabel(uiLang, dates[i])}`;
          if (i < over.length) return `<b>${rupees(over[i].total)}</b><br>${day}`;
          const d = ahead[i - over.length];
          const range = `${rupees(Math.round(d.low))} – ${rupees(Math.round(d.high))}`;
          const soFar = running && i === over.length ? `${pick(uiLang, 'Ab tak', 'अब तक', 'So far')} ${rupees(today.total)}<br>` : '';
          return `${soFar}<b>${pick(uiLang, 'Andaza', 'अंदाज़ा', 'Forecast')} ${rupees(Math.round(d.expected))}</b><br>${range}<br>${day}`;
        },
      },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: dates.map((d) => dateLabel(uiLang, d)),
        axisLabel: { color: ink, fontSize: 14, hideOverlap: true },
        axisLine: { lineStyle: { color: grid } },
        axisTick: { show: false },
      },
      yAxis: {
        type: 'value',
        axisLabel: { color: ink, fontSize: 14, formatter: (v: number) => formatINRCompact(v) },
        splitNumber: 4,
        splitLine: { lineStyle: { color: grid } },
      },
      series: [
        {
          type: 'line',
          data: over.map((d) => d.total),
          symbol: 'circle',
          symbolSize: 8,
          showSymbol: days.length <= 7,
          lineStyle: { width: 2, color: line },
          itemStyle: { color: line },
        },
        { ...hidden, data: low },
        { ...hidden, data: after('high').map((h, i) => (h === null ? null : h - low[i]!)), areaStyle: { color: line, opacity: 0.16 } },
        {
          type: 'line',
          data: after('expected'),
          symbol: 'none',
          lineStyle: { width: 2, color: line, type: 'dashed' },
          itemStyle: { color: line },
        },
        {
          type: 'line',
          data: running ? [...over.map(() => null), today.total] : [],
          symbol: 'circle',
          showAllSymbol: true,
          symbolSize: 10,
          itemStyle: { color: line },
        },
      ],
    };
  }, [days, forecast, uiLang, dark]);

  return <EChart option={option} height={260} label={title} />;
}
