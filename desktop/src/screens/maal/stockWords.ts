import type { StockItem, StockState } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { pick, plural } from '../../ui/kit';
import { qty } from './format';

export const needsOrder = (item: StockItem): boolean => item.status === 'out' || item.status === 'low';

const RANK: Record<StockState, number> = { out: 0, low: 1, slow: 2, ok: 2, untracked: 2 };

/** Out first (best sellers on top), then low (least days on top), then the rest in the server's name order. */
export function byAttention(a: StockItem, b: StockItem): number {
  if (RANK[a.status] !== RANK[b.status]) return RANK[a.status] - RANK[b.status];
  if (a.status === 'out') return b.avg_daily_sales - a.avg_daily_sales;
  if (a.status === 'low') return (a.days_left ?? Infinity) === (b.days_left ?? Infinity) ? 0 : (a.days_left ?? Infinity) - (b.days_left ?? Infinity);
  return 0;
}

export function stateLabel(state: StockState, lang: UILanguage): string {
  const words: Record<StockState, [string, string, string]> = {
    out: ['Khatam', 'खत्म', 'Out of stock'],
    low: ['Kam hai', 'कम है', 'Low'],
    slow: ['Nahi bik raha', 'नहीं बिक रहा', 'Slow-moving'],
    ok: ['Theek hai', 'ठीक है', 'In stock'],
    untracked: ['Ginti band', 'गिनती बंद', 'Untracked'],
  };
  return pick(lang, ...words[state]);
}

export function daysText(item: StockItem, lang: UILanguage): string {
  if (item.stock !== null && item.stock < 0) return pick(lang, 'Ginti karke sahi karein', 'गिनकर सही करें', 'Count and correct');
  if (item.status === 'out') {
    const perDay = Math.round(item.avg_daily_sales);
    return perDay > 0 ? pick(lang, `Roz lagbhag ${perDay} bikta hai`, `रोज़ लगभग ${perDay} बिकता है`, `Sells ~${perDay}/day`) : '';
  }
  if (item.last_sold_at === null) return pick(lang, 'Abhi tak bika nahi', 'अभी तक बिका नहीं', 'Not sold yet');
  if (item.days_left === null) {
    const idleDays = Math.floor(Date.now() / 86400000 - item.last_sold_at / 86400);
    // Sold lately but all of it came back: there is no rate to count days with.
    return idleDays < 30
      ? pick(lang, 'Din ka andaza nahi', 'दिन का अंदाज़ा नहीं', 'No days estimate')
      : pick(lang, `${idleDays} din se nahi bika`, `${idleDays} दिन से नहीं बिका`, `No sales for ${plural(idleDays, 'day')}`);
  }
  if (item.days_left < 1) return pick(lang, '1 din se kam ka maal', '1 दिन से कम का माल', 'Less than 1 day left');
  if (item.days_left > 90) return pick(lang, '3 mahine se zyada ka maal', '3 महीने से ज़्यादा का माल', 'More than 3 months left');
  const days = Math.floor(item.days_left);
  return pick(lang, `${days} din ka maal`, `${days} दिन का माल`, `${plural(days, 'day')} left`);
}

export const stockCount = (item: { stock: number | null; unit: string }): string =>
  item.stock === null ? '—' : `${qty(item.stock)} ${item.unit}`;
