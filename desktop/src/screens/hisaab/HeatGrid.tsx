import type { HourTotal } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { pick, rupees } from '../../ui/kit';
import { hourSpan, weekdayName } from './conclusions';

// One hue, pale = little, strong = a lot. Dark mode runs the other way so "little" always fades into the card.
const STEPS = [
  'bg-[#cce3fd] text-slate-900 dark:bg-[#0e3d7e] dark:text-white',
  'bg-[#9dc8f7] text-slate-900 dark:bg-[#1757ac] dark:text-white',
  'bg-[#519ced] text-slate-900 dark:bg-[#257de0] dark:text-white',
  'bg-[#1b64be] text-white dark:bg-[#6aabf1] dark:text-slate-900',
  'bg-[#0e3d7e] text-white dark:bg-[#b6d5f8] dark:text-slate-900',
];

/** "850", "1.2k", "14k": fits a narrow cell. */
const short = (n: number) => (n < 1000 ? String(Math.round(n)) : `${(n / 1000).toFixed(n < 9950 ? 1 : 0)}k`);

/** Weekday by hour. A real table, so it can be read without seeing the colours. */
export function HeatGrid({ cells, numbers, uiLang }: { cells: HourTotal[]; numbers: boolean; uiLang: UILanguage }) {
  const hours = cells.map((c) => c.hour);
  const first = Math.min(...hours);
  const span = Array.from({ length: Math.max(...hours) - first + 1 }, (_, i) => first + i);
  const top = Math.max(...cells.map((c) => c.total));
  const value = new Map(cells.map((c) => [`${c.weekday}-${c.hour}`, c.total]));
  const clock = (h: number) => h % 12 || 12;

  return (
    <div>
      <table className="w-full table-fixed border-separate border-spacing-0.5 text-center text-sm">
        <thead>
          <tr className="text-slate-600 dark:text-slate-400">
            <th scope="col" className="w-16">
              <span className="sr-only">{pick(uiLang, 'Din', 'दिन', 'Day')}</span>
            </th>
            {span.map((h) => (
              <th key={h} scope="col" className="font-normal">
                <span className="sr-only">{hourSpan(uiLang, h, h + 1)}</span>
                <span aria-hidden="true">{clock(h)}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {[0, 1, 2, 3, 4, 5, 6].map((day) => (
            <tr key={day}>
              <th scope="row" className="text-left font-normal text-slate-700 dark:text-slate-300">
                {weekdayName(uiLang, day, true)}
              </th>
              {span.map((h) => {
                const total = value.get(`${day}-${h}`) ?? 0;
                const step = Math.min(STEPS.length - 1, Math.floor((STEPS.length * total) / top));
                return (
                  <td
                    key={h}
                    title={`${weekdayName(uiLang, day)}, ${hourSpan(uiLang, h, h + 1)}: ${rupees(total)}`}
                    className={`h-8 rounded ${total ? STEPS[step] : 'bg-slate-100 dark:bg-slate-800'}`}
                  >
                    <span className={numbers ? '' : 'sr-only'}>{short(total)}</span>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-sm text-slate-600 dark:text-slate-400">
        <span>{pick(uiLang, 'Kam bikri', 'कम बिक्री', 'Lower sales')}</span>
        {STEPS.map((s) => (
          <span key={s} aria-hidden="true" className={`h-4 w-6 rounded ${s}`} />
        ))}
        <span>{pick(uiLang, 'Zyada bikri', 'ज़्यादा बिक्री', 'Higher sales')}</span>
        <span className="ml-auto">
          {pick(uiLang, 'Har khaana us din, us ghante ki ausat bikri hai', 'हर खाना उस दिन, उस घंटे की औसत बिक्री है', 'Each cell shows average sales for that day and hour')}
        </span>
      </div>
    </div>
  );
}
