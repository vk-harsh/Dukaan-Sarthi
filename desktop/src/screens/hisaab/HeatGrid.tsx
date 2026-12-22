import type { HourTotal } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { pick, rupees } from '../../ui/kit';
import { hourSpan, weekdayName } from './conclusions';

// One hue, pale = little, strong = a lot. Dark mode runs the other way so "little" always fades into the card.
const STEPS = [
  'bg-[#dbeafe] text-slate-900 dark:bg-[#172554] dark:text-slate-100',
  'bg-[#93c5fd] text-slate-900 dark:bg-[#1e40af] dark:text-white',
  'bg-[#3b82f6] text-white dark:bg-[#2563eb] dark:text-white',
  'bg-[#1d4ed8] text-white dark:bg-[#60a5fa] dark:text-slate-950',
  'bg-[#1e3a8a] text-white dark:bg-[#bfdbfe] dark:text-slate-950',
];

/** "850", "1.2k", "14k": fits a narrow cell. */
const short = (n: number) => (n < 1000 ? String(Math.round(n)) : `${(n / 1000).toFixed(n < 9950 ? 1 : 0)}k`);

/** Human-readable compact 12-hour tick ("9a", "12p", "6p"). */
const hourTick = (h: number) => {
  const hr = h % 12 || 12;
  return `${hr}${h < 12 ? 'a' : 'p'}`;
};

/** Weekday by hour. A real table, so it can be read without seeing the colours. */
export function HeatGrid({ cells, numbers, uiLang }: { cells: HourTotal[]; numbers: boolean; uiLang: UILanguage }) {
  if (cells.length === 0) {
    return (
      <p className="py-4 text-sm text-slate-600 dark:text-slate-400">
        {pick(
          uiLang,
          'Abhi samay ke hisaab se bikri ka data kaafi nahi hai.',
          'अभी समय के हिसाब से बिक्री का डेटा काफ़ी नहीं है।',
          'Not enough sales history yet to show hourly activity.'
        )}
      </p>
    );
  }
  const hours = cells.map((c) => c.hour);
  const first = Math.min(...hours);
  const span = Array.from({ length: Math.max(...hours) - first + 1 }, (_, i) => first + i);
  const top = Math.max(1, ...cells.map((c) => c.total));
  const value = new Map(cells.map((c) => [`${c.weekday}-${c.hour}`, c.total]));

  // relative: the hidden labels inside must scroll with the table, not widen the page
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full min-w-[420px] table-fixed border-separate border-spacing-0.5 text-center text-xs sm:text-sm">
        <thead>
          <tr className="text-slate-600 dark:text-slate-400">
            <th scope="col" className="w-14 text-left">
              <span className="sr-only">{pick(uiLang, 'Din', 'दिन', 'Day')}</span>
            </th>
            {span.map((h) => (
              <th key={h} scope="col" className="pb-1 font-medium tabular-nums">
                <span className="sr-only">{hourSpan(uiLang, h, h + 1)}</span>
                <span aria-hidden="true">{hourTick(h)}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {[0, 1, 2, 3, 4, 5, 6].map((day) => (
            <tr key={day}>
              <th scope="row" className="pr-1 text-left font-medium text-slate-700 dark:text-slate-300">
                {weekdayName(uiLang, day, true)}
              </th>
              {span.map((h) => {
                const total = value.get(`${day}-${h}`) ?? 0;
                const step = Math.min(STEPS.length - 1, Math.floor((STEPS.length * total) / top));
                return (
                  <td
                    key={h}
                    title={`${weekdayName(uiLang, day)}, ${hourSpan(uiLang, h, h + 1)}: ${rupees(total)}`}
                    className={`h-8 rounded transition-colors ${total ? STEPS[step] : 'bg-slate-100 dark:bg-slate-800/70'}`}
                  >
                    <span className={numbers ? 'text-[11px] font-medium tabular-nums' : 'sr-only'}>{short(total)}</span>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-600 dark:text-slate-400">
        <span>{pick(uiLang, 'Kam bikri', 'कम बिक्री', 'Lower sales')}</span>
        {STEPS.map((s) => (
          <span key={s} aria-hidden="true" className={`h-3.5 w-5 rounded ${s}`} />
        ))}
        <span>{pick(uiLang, 'Zyada bikri', 'ज़्यादा बिक्री', 'Higher sales')}</span>
        <span className="ml-auto">
          {pick(
            uiLang,
            'Har khaana us din, us ghante ki ausat bikri hai',
            'हर खाना उस दिन, उस घंटे की औसत बिक्री है',
            'Each cell shows average sales for that day and hour'
          )}
        </span>
      </div>
    </div>
  );
}
