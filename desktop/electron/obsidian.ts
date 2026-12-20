import { createHash, randomUUID } from 'node:crypto';
import { lstat, readFile, rename, unlink, writeFile } from 'node:fs/promises';
import path from 'node:path';

export type SyncAction = 'enable' | 'disable' | 'sync';
export interface SyncStatus {
  folder: string | null;
  checked?: number;
  error?: 'conflict' | 'unavailable';
}

export interface DailySummary {
  business_date: string;
  todays_bills_count: number;
  todays_sales: number;
  cash_in_galla: number;
  pending_udhaar: number;
}

function reportTable(summary: DailySummary) {
  const { business_date: date, todays_bills_count: bills, todays_sales: sales,
    cash_in_galla: cash, pending_udhaar: due } = summary;
  if (typeof date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(date) ||
      !Number.isSafeInteger(bills) || bills < 0 || ![sales, cash, due].every(Number.isFinite)) {
    throw new Error('Invalid daily report');
  }
  const money = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });
  return [
    '| Shop summary | Value |', '| --- | ---: |',
    `| Bills today | ${bills} |`, `| Net sales today | ${money.format(sales)} |`,
    `| Expected cash in galla | ${money.format(cash)} |`,
    `| Outstanding Khata balance | ${money.format(due)} |`,
  ].join('\n');
}

function noteBody(date: string, content: string) {
  return [
    '---', 'tags: [dukaan-sarthi, daily-report]', `date: ${date}`,
    `exported: ${new Date().toISOString()}`, '---', '',
    `# Dukaan Sarthi · [[${date}]]`, '', content, '', '## Shop notes', '',
  ].join('\n');
}

export async function writeDailyNote(folder: string, summary: DailySummary) {
  const date = summary.business_date;
  const note = noteBody(date, reportTable(summary));
  for (let n = 1; n <= 999; n++) {
    const name = `Dukaan Sarthi ${date}${n === 1 ? '' : ' (' + n + ')'}.md`;
    try {
      await writeFile(path.join(folder, name), note, { flag: 'wx', mode: 0o600 });
      return name;
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== 'EEXIST') throw error;
    }
  }
  throw new Error('Too many reports for this day');
}

// Stage changes in the same folder so a failed write leaves the original intact.
async function replaceFile(file: string, text: string, original?: string) {
  const temp = path.join(path.dirname(file), `.dukaan-${randomUUID()}.tmp`);
  try {
    await writeFile(temp, text, { flag: 'wx', mode: 0o600 });
    if (original !== undefined && await readFile(file, 'utf8') !== original) {
      throw new Error('Note changed while saving');
    }
    await rename(temp, file);
  } finally {
    await unlink(temp).catch(() => undefined);
  }
}

const digest = (table: string) => createHash('sha256').update(table.replace(/\r\n/g, '\n')).digest('hex');
const start = '<!-- dukaan-sarthi:totals ';
const end = '<!-- /dukaan-sarthi:totals -->';

export class NoteConflict extends Error {}

export async function syncDailyNote(folder: string, summary: DailySummary) {
  const table = reportTable(summary);
  const date = summary.business_date;
  const name = `Dukaan Sarthi ${date} - Live.md`;
  const file = path.join(folder, name);
  const block = `${start}${digest(table)} -->\n${table}\n${end}`;
  const info = await lstat(file).catch((error: NodeJS.ErrnoException) => {
    if (error.code !== 'ENOENT') throw error;
    return null;
  });
  if (!info) {
    await writeFile(file, noteBody(date, block), { flag: 'wx', mode: 0o600 });
    return name;
  }
  if (!info.isFile() || info.size > 4 * 1024 * 1024) throw new NoteConflict();
  const bytes = await readFile(file);
  const text = bytes.toString('utf8');
  const from = text.indexOf(start);
  const to = text.indexOf(end);
  if (!Buffer.from(text).equals(bytes) || from < 0 || to < from ||
      from !== text.lastIndexOf(start) || to !== text.lastIndexOf(end)) throw new NoteConflict();
  const old = text.slice(from + start.length, to).replace(/\r\n/g, '\n').match(/^([a-f0-9]{64}) -->\n([\s\S]*)\n$/);
  if (!old || digest(old[2]) !== old[1]) throw new NoteConflict();
  if (old[1] !== digest(table)) {
    const updated = text.includes('\r\n') ? block.replace(/\n/g, '\r\n') : block;
    await replaceFile(file, text.slice(0, from) + updated + text.slice(to + end.length), text);
  }
  return name;
}

export async function syncFolder(settings: string): Promise<string | null> {
  try {
    const { folder } = JSON.parse(await readFile(settings, 'utf8'));
    if (typeof folder !== 'string' || !path.isAbsolute(folder)) throw new Error('Invalid vault folder');
    return folder;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return null;
    throw error;
  }
}

export async function saveSyncFolder(settings: string, folder: string | null) {
  if (folder) return replaceFile(settings, JSON.stringify({ folder }));
  await unlink(settings).catch((error: NodeJS.ErrnoException) => {
    if (error.code !== 'ENOENT') throw error;
  });
}
