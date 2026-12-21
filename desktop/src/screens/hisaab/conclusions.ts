// Chart titles. Each one is worked out from the numbers on screen, and says less when the numbers do not support more.
import type { DayTotal, Hisaab, HourTotal, NamedTotal, ProductTotal } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { pick, rupees } from '../../ui/kit';

const WEEKDAYS: Record<UILanguage, string[]> = {
  hinglish: ['Somvaar', 'Mangalvaar', 'Budhvaar', 'Guruvaar', 'Shukravaar', 'Shanivaar', 'Ravivaar'],
  hi: ['सोमवार', 'मंगलवार', 'बुधवार', 'गुरुवार', 'शुक्रवार', 'शनिवार', 'रविवार'],
  en: ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'],
};
const WEEKDAYS_SHORT: Record<UILanguage, string[]> = {
  hinglish: ['Som', 'Mangal', 'Budh', 'Guru', 'Shukr', 'Shani', 'Ravi'],
  hi: ['सोम', 'मंगल', 'बुध', 'गुरु', 'शुक्र', 'शनि', 'रवि'],
  en: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'],
};
/** Below this many bills, "the busiest hour" is luck. */
const ENOUGH_BILLS = 10;

/** 0 = Monday, like the server. */
export const weekdayName = (lang: UILanguage, weekday: number, short = false) =>
  (short ? WEEKDAYS_SHORT : WEEKDAYS)[lang][weekday];

const parse = (businessDate: string) => new Date(`${businessDate}T00:00`);
export const weekdayOf = (businessDate: string) => (parse(businessDate).getDay() + 6) % 7;
export const dateLabel = (lang: UILanguage, businessDate: string) =>
  parse(businessDate).toLocaleDateString(lang === 'hi' ? 'hi-IN' : 'en-IN', { day: 'numeric', month: 'short' });

/** "Shaam 6 se 8 baje" */
export function hourSpan(lang: UILanguage, from: number, to: number): string {
  const part =
    from >= 4 && from < 12
      ? pick(lang, 'Subah', 'सुबह', 'Morning')
      : from >= 12 && from < 16
        ? pick(lang, 'Dopahar', 'दोपहर', 'Afternoon')
        : from >= 16 && from < 20
          ? pick(lang, 'Shaam', 'शाम', 'Evening')
          : pick(lang, 'Raat', 'रात', 'Night');
  const clock = (h: number) => h % 12 || 12;
  return pick(lang, `${part} ${clock(from)} se ${clock(to)} baje`, `${part} ${clock(from)} से ${clock(to)} बजे`, `${part} ${clock(from)}–${clock(to)}`);
}

/** Whole percent that never rounds a part up to "all" or down to "nothing". */
export function share(part: number, whole: number): string {
  const pct = Math.round((100 * part) / whole);
  if (pct === 0 && part > 0) return '<1%';
  return `${pct === 100 && part < whole ? 99 : pct}%`;
}

export function bestDayTitle(lang: UILanguage, days: DayTotal[]): string {
  const sold = days.filter((d) => d.total > 0).sort((a, b) => b.total - a.total);
  if (sold.length === 0) return pick(lang, 'Is dauraan koi bikri nahi hui', 'इस दौरान कोई बिक्री नहीं हुई', 'No sales in this period');
  const day = `${weekdayName(lang, weekdayOf(sold[0].business_date))}, ${dateLabel(lang, sold[0].business_date)}`;
  if (sold.length === 1) return pick(lang, `Sirf ek din bikri hui: ${day}`, `सिर्फ़ एक दिन बिक्री हुई: ${day}`, `Sales on 1 day only: ${day}`);
  if (sold[0].total === sold[1].total) {
    const total = rupees(sold.reduce((sum, d) => sum + d.total, 0));
    return pick(lang, `${sold.length} din bikri hui, kul ${total}`, `${sold.length} दिन बिक्री हुई, कुल ${total}`, `${sold.length} ${sold.length === 1 ? 'day' : 'days'} with sales, total ${total}`);
  }
  return pick(lang, `Sabse zyada bikri ${day} ko hui`, `सबसे ज़्यादा बिक्री ${day} को हुई`, `Highest sales on ${day}`);
}

/** A shop that opened during the period starts at its first bill, not at weeks of zero sales. */
export function daysSinceOpening({ by_day, previous_total }: Hisaab): DayTotal[] {
  const first = by_day.findIndex((d) => d.total > 0);
  return previous_total === null && first > 0 ? by_day.slice(first) : by_day;
}

export function salesTitle(lang: UILanguage, { total, previous_total: before, by_day }: Hisaab): string {
  if (!before || total === 0) return bestDayTitle(lang, by_day);
  const n = by_day.length;
  if (n === 1) return bestDayTitle(lang, by_day);
  const change = Math.round((100 * (total - before)) / before);
  if (change === 0) return pick(lang, `Bikri usse pehle ke ${n} din jitni hi hai`, `बिक्री उससे पहले के ${n} दिन जितनी ही है`, `Sales match the previous ${n} days`);
  if (change >= 200) {
    const times = Math.round(total / before);
    return pick(lang, `Bikri usse pehle ke ${n} din ki lagbhag ${times} guna hai`, `बिक्री उससे पहले के ${n} दिन की लगभग ${times} गुना है`, `Sales are about ${times}× the previous ${n} days`);
  }
  return change > 0
    ? pick(lang, `Bikri usse pehle ke ${n} din se ${change}% zyada hai`, `बिक्री उससे पहले के ${n} दिन से ${change}% ज़्यादा है`, `Sales are ${change}% higher than the previous ${n} days`)
    : pick(lang, `Bikri usse pehle ke ${n} din se ${-change}% kam hai`, `बिक्री उससे पहले के ${n} दिन से ${-change}% कम है`, `Sales are ${-change}% lower than the previous ${n} days`);
}

export function hourTitle(lang: UILanguage, cells: HourTotal[], bills: number): string {
  const perHour = new Map<number, number>();
  cells.forEach((c) => perHour.set(c.hour, (perHour.get(c.hour) ?? 0) + c.total));
  const [first, second, third] = [...perHour].sort((a, b) => b[1] - a[1]);
  if (!first || bills < ENOUGH_BILLS || second?.[1] === first[1]) {
    return pick(lang, 'Kis din, kis samay kitni bikri hoti hai', 'किस दिन, किस समय कितनी बिक्री होती है', 'When sales happen by day and hour');
  }
  // Two neighbouring hours are the busiest pair only when nothing else comes close to the second one.
  const pair = second && Math.abs(first[0] - second[0]) === 1 && second[1] > (third?.[1] ?? 0);
  const from = pair ? Math.min(first[0], second[0]) : first[0];
  const span = hourSpan(lang, from, from + (pair ? 2 : 1));
  return pick(lang, `${span} sabse zyada bikri`, `${span} सबसे ज़्यादा बिक्री`, `Busiest time: ${span}`);
}

export function productTitle(lang: UILanguage, rows: ProductTotal[], total: number): string {
  const [a, b] = rows;
  if (!b) return pick(lang, `Sirf ${a.product_name} bika`, `सिर्फ़ ${a.product_name} बिका`, `Only ${a.product_name} sold`);
  if (a.total === b.total) {
    return pick(lang, `${a.product_name} aur ${b.product_name} barabar aage hain`, `${a.product_name} और ${b.product_name} बराबर आगे हैं`, `${a.product_name} and ${b.product_name} are tied at the top`);
  }
  const part = share(a.total, total);
  return pick(lang, `Sabse zyada bikri ${a.product_name} se (${part})`, `सबसे ज़्यादा बिक्री ${a.product_name} से (${part})`, `Top item: ${a.product_name} (${part})`);
}

/** The server files products without a category under "Other". */
export const categoryName = (lang: UILanguage, name: string) =>
  name === 'Other' ? pick(lang, 'Bina category ka maal', 'बिना कैटेगरी का माल', 'Uncategorized') : name;

export function categoryTitle(lang: UILanguage, rows: NamedTotal[], total: number): string {
  const [a, b] = rows.map((r) => ({ ...r, name: categoryName(lang, r.name) }));
  if (!b) return pick(lang, `Saari bikri ek hi jagah se: ${a.name}`, `सारी बिक्री एक ही जगह से: ${a.name}`, `All sales from one category: ${a.name}`);
  if (a.total === b.total) return pick(lang, `${a.name} aur ${b.name} barabar hain`, `${a.name} और ${b.name} बराबर हैं`, `${a.name} and ${b.name} are tied`);
  return pick(lang, `${a.name} sabse aage, ${share(a.total, total)} bikri`, `${a.name} सबसे आगे, ${share(a.total, total)} बिक्री`, `${a.name} leads with ${share(a.total, total)} of sales`);
}

export function paymentName(lang: UILanguage, mode: string): string {
  const names: Record<string, string> = {
    cash: pick(lang, 'Cash', 'नकद', 'Cash'),
    upi: 'UPI',
    bank: pick(lang, 'Bank', 'बैंक', 'Bank'),
    udhaar: pick(lang, 'Udhaar', 'उधार', 'Credit'),
  };
  return names[mode] ?? mode;
}

export function paymentTitle(lang: UILanguage, rows: NamedTotal[], total: number): string {
  const [a, b] = rows;
  const name = paymentName(lang, a.name);
  if (a.total === b?.total) {
    return pick(lang, `${name} aur ${paymentName(lang, b.name)} barabar hain`, `${name} और ${paymentName(lang, b.name)} बराबर हैं`, `${name} and ${paymentName(lang, b.name)} are tied`);
  }
  const part = b ? share(a.total, total) : pick(lang, 'Saari', 'सारी', 'All');
  return a.name === 'udhaar'
    ? pick(lang, `${part} bikri udhaar par gayi`, `${part} बिक्री उधार पर गई`, `${part} of sales were on credit`)
    : pick(lang, `${part} bikri ka paisa ${name} mein aaya`, `${part} बिक्री का पैसा ${name} में आया`, `${part} of sales were paid via ${name}`);
}
