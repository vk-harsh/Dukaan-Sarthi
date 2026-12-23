// Shared building blocks for every screen. Plain solid surfaces, crisp borders, 16px text, 44px+ targets, one language at a time.
// No glass, blur, gradients or hover movement: they cost frames on weak PCs.
import React, { useId } from 'react';
import { pick } from '../i18n/strings';

export { pick };

/** English singular/plural helper: plural(1, 'day') -> '1 day', plural(2, 'day') -> '2 days'. */
export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${Math.abs(count) === 1 ? one : many}`;
}

/** Half away from zero, on the decimal the person sees: 1.005 is 1.01, 1.8599999999999994 is 1.86, and never -0. */
function roundTo(value: number, digits: number): number {
  const size = 10 ** digits;
  const whole = Math.round(Number((Math.abs(value) * size).toPrecision(15)));
  return value < 0 && whole > 0 ? -whole / size : whole / size;
}

const PERCENT_WORDS = /pct|percent|margin(?!_?(?:amount|rs|rupees))/i;
const MONEY_WORDS = /sales?(?:_|$)|amount|revenue|price|profit|cost|income|(?:^|_)(?:gst|cgst|sgst|igst|tax|taxable|value|due|dues|balance|outstanding|credit|debit|mrp|cash|upi|udhaar|spend|spent|gross|total)(?:_|$)/i;
const ENDS_AS_MONEY = /(?:amount|value|price|revenue|profit|cost)$/i; // "stock_value" is money, "stock" is not
const NOT_MONEY = /qty|quantity|units|count|stock|reorder|bills|orders|invoices|days|months|(?:^|_)(?:id|no|num|rank|rate|score|share)(?:_|$)/i;

/** One value of a report row as a person reads it: money in rupees and paise, shares in %, quantities to three places. */
export function showValue(column: string, value: unknown): string {
  if (value === null || value === undefined || value === '') return '—';
  // Some totals arrive as text ("1.8599999999999994"); codes, dates and phone numbers are left as they are.
  const n = typeof value === 'number' ? value : typeof value === 'string' && /^-?\d+\.\d+$/.test(value) ? Number(value) : null;
  if (n === null) return Array.isArray(value) ? value.map((v) => showValue(column, v)).join(' – ') : String(value);
  if (!Number.isFinite(n)) return '—';
  if (PERCENT_WORDS.test(column) || /(?:^|_)gst_rate$/i.test(column)) return `${roundTo(n, 2).toLocaleString('en-IN')}%`;
  if (MONEY_WORDS.test(column) && (ENDS_AS_MONEY.test(column) || !NOT_MONEY.test(column))) return rupees(n);
  return Number.isInteger(n) ? String(n) : roundTo(n, 3).toLocaleString('en-IN', { maximumFractionDigits: 3 });
}

/** ₹1,23,456 or ₹1,23,456.50. Unknown values show a dash, never a made-up zero. */
export function rupees(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  const amount = roundTo(value, 2);
  const digits = Number.isInteger(amount) ? 0 : 2;
  const text = Math.abs(amount).toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return `${amount < 0 ? '-' : ''}₹${text}`;
}

type Tone = 'primary' | 'secondary' | 'danger' | 'ghost';
const TONES: Record<Tone, string> = {
  primary: 'bg-brand-600 text-white border-brand-600 hover:bg-brand-700 shadow-sm',
  secondary:
    'bg-white text-slate-800 border-slate-300 hover:bg-slate-50 hover:border-slate-400 dark:bg-slate-800 dark:text-slate-100 dark:border-slate-600 dark:hover:bg-slate-700',
  danger:
    'bg-white text-red-700 border-red-300 hover:bg-red-50 dark:bg-slate-800 dark:text-red-300 dark:border-red-700 dark:hover:bg-red-950/60',
  ghost:
    'bg-transparent text-slate-700 border-transparent hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800',
};

export function Button({
  tone = 'secondary',
  className = '',
  ...rest
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { tone?: Tone }) {
  return (
    <button
      type="button"
      {...rest}
      className={`inline-flex min-h-[44px] items-center justify-center gap-2 rounded-lg border px-4 text-base font-semibold transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 disabled:cursor-not-allowed disabled:opacity-50 ${TONES[tone]} ${className}`}
    />
  );
}

export function Card({
  title,
  subtitle,
  action,
  children,
  className = '',
  ...rest
}: Omit<React.HTMLAttributes<HTMLElement>, 'title'> & {
  title?: React.ReactNode;
  subtitle?: React.ReactNode;
  action?: React.ReactNode;
}) {
  return (
    <section
      {...rest}
      className={`rounded-xl border border-slate-200/90 bg-white p-4 text-base text-slate-900 shadow-sm dark:border-slate-700/80 dark:bg-slate-900 dark:text-slate-100 sm:p-5 ${className}`}
    >
      {(title || subtitle || action) && (
        <div className="mb-3.5 flex flex-wrap items-start justify-between gap-2.5">
          <div className="min-w-0">
            {title && <h2 className="text-lg font-semibold leading-snug text-slate-900 dark:text-slate-50">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-sm text-slate-600 dark:text-slate-400">{subtitle}</p>}
          </div>
          {action && <div className="shrink-0">{action}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

/** Lightweight page header shared across redesigned screens. */
export function PageHeader({
  title,
  subtitle,
  actions,
  badge,
}: {
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
  badge?: React.ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-3 pb-1">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="min-w-0 text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-50">{title}</h1>
          {badge}
        </div>
        {subtitle && <p className="mt-0.5 text-sm text-slate-600 dark:text-slate-400">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export type BadgeTone = 'neutral' | 'info' | 'good' | 'warning' | 'danger';
const BADGE_TONES: Record<BadgeTone, string> = {
  neutral: 'border-slate-200 bg-slate-100 text-slate-700 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200',
  info: 'border-blue-200 bg-blue-50 text-blue-800 dark:border-blue-800 dark:bg-blue-950/70 dark:text-blue-200',
  good: 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950/70 dark:text-emerald-200',
  warning: 'border-amber-200 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950/70 dark:text-amber-200',
  danger: 'border-red-200 bg-red-50 text-red-800 dark:border-red-800 dark:bg-red-950/70 dark:text-red-200',
};

export function Badge({
  tone = 'neutral',
  className = '',
  children,
}: {
  tone?: BadgeTone;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold leading-tight whitespace-nowrap ${BADGE_TONES[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

/** Commercial KPI metric card: clear label, prominent tabular value, optional icon, comparison text and hint. */
export function KpiCard({
  label,
  value,
  hint,
  delta,
  deltaTone = 'neutral',
  icon,
  onClick,
  id,
  testId,
  wrapperTestId,
  accent,
}: {
  label: React.ReactNode;
  value: React.ReactNode;
  hint?: React.ReactNode;
  delta?: React.ReactNode;
  deltaTone?: BadgeTone;
  icon?: React.ReactNode;
  onClick?: () => void;
  id?: string;
  testId?: string;
  wrapperTestId?: string;
  accent?: 'blue' | 'emerald' | 'amber' | 'red';
}) {
  const accentRing =
    accent === 'emerald'
      ? 'border-l-4 border-l-emerald-500'
      : accent === 'amber'
        ? 'border-l-4 border-l-amber-500'
        : accent === 'red'
          ? 'border-l-4 border-l-red-500'
          : accent === 'blue'
            ? 'border-l-4 border-l-brand-600'
            : '';

  // A figure split over two lines ("₹1,15,9 / 99") can be read as another amount, so a long one is set smaller instead.
  const figure = typeof value === 'string' && !value.includes(' ');
  const content = (
    <>
      <div className="flex items-start justify-between gap-2">
        <p className="min-w-0 text-sm font-medium text-slate-600 dark:text-slate-400">{label}</p>
        {icon && (
          <span
            aria-hidden="true"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
          >
            {icon}
          </span>
        )}
      </div>
      <div className="mt-2 w-full" style={{ containerType: 'inline-size' }}>
        <p
          className={`${figure ? 'whitespace-nowrap' : 'break-words'} text-2xl font-bold leading-tight tabular-nums text-slate-900 dark:text-slate-50 sm:text-3xl`}
          style={figure ? { fontSize: `min(1.875rem, ${Math.round(160 / value.length)}cqi)`, lineHeight: 1.25 } : undefined}
          data-testid={testId}
        >
          {value}
        </p>
      </div>
      {(delta || hint) && (
        <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1">
          {delta && <Badge tone={deltaTone}>{delta}</Badge>}
          {hint && <span className="min-w-0 text-xs text-slate-600 dark:text-slate-400">{hint}</span>}
        </div>
      )}
    </>
  );

  if (onClick) {
    return (
      <button
        type="button"
        data-sarthi-id={id}
        data-testid={wrapperTestId}
        onClick={onClick}
        className={`flex min-h-[112px] w-full min-w-0 flex-col justify-between rounded-xl border border-slate-200/90 bg-white p-4 text-left shadow-sm transition-colors hover:border-brand-400 hover:bg-slate-50/70 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 dark:border-slate-700/80 dark:bg-slate-900 dark:hover:border-brand-500 dark:hover:bg-slate-800/70 ${accentRing}`}
      >
        {content}
      </button>
    );
  }
  return (
    <div
      data-sarthi-id={id}
      data-testid={wrapperTestId}
      className={`flex min-h-[112px] min-w-0 flex-col justify-between rounded-xl border border-slate-200/90 bg-white p-4 shadow-sm dark:border-slate-700/80 dark:bg-slate-900 ${accentRing}`}
    >
      {content}
    </div>
  );
}

export function Skeleton({ className = '' }: { className?: string }) {
  return <div aria-hidden="true" className={`animate-pulse rounded-lg bg-slate-200/80 dark:bg-slate-800 ${className}`} />;
}

const INPUT =
  'min-h-[44px] w-full rounded-lg border border-slate-300 bg-white px-3 text-base text-slate-900 placeholder:text-slate-400 focus:border-brand-500 focus:outline focus:outline-2 focus:outline-brand-600 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100 dark:placeholder:text-slate-500';

export const Input = React.forwardRef<
  HTMLInputElement,
  React.InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string }
>(function Input({ label, hint, className = '', id, ...rest }, ref) {
  const auto = useId();
  return (
    <div className={className}>
      <label htmlFor={id ?? auto} className="mb-1 block text-sm font-medium text-slate-700 dark:text-slate-300">
        {label}
      </label>
      <input ref={ref} id={id ?? auto} {...rest} className={INPUT} />
      {hint && <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">{hint}</p>}
    </div>
  );
});

export function Select({
  label,
  className = '',
  children,
  id,
  ...rest
}: React.SelectHTMLAttributes<HTMLSelectElement> & { label: string }) {
  const auto = useId();
  return (
    <div className={className}>
      <label htmlFor={id ?? auto} className="mb-1 block text-sm font-medium text-slate-700 dark:text-slate-300">
        {label}
      </label>
      <select id={id ?? auto} {...rest} className={INPUT}>
        {children}
      </select>
    </div>
  );
}

const NOTICES = {
  good: 'border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/80 dark:text-emerald-200',
  info: 'border-blue-300 bg-blue-50 text-blue-900 dark:border-blue-800 dark:bg-blue-950/80 dark:text-blue-200',
  warning: 'border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950/80 dark:text-amber-200',
  error: 'border-red-300 bg-red-50 text-red-900 dark:border-red-800 dark:bg-red-950/80 dark:text-red-200',
};

/** Save results, warnings and errors. Screen readers announce errors at once. */
export function Notice({ kind, children }: { kind: keyof typeof NOTICES; children: React.ReactNode }) {
  return (
    <div role={kind === 'error' ? 'alert' : 'status'} className={`rounded-lg border px-4 py-3 text-base ${NOTICES[kind]}`}>
      {children}
    </div>
  );
}

/** Nothing here yet: say why, and offer the one next step. */
export function Empty({
  title,
  icon,
  children,
  action,
}: {
  title?: React.ReactNode;
  icon?: React.ReactNode;
  children: React.ReactNode;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center gap-2.5 px-4 py-8 text-center text-base text-slate-600 dark:text-slate-400">
      {icon && (
        <span
          aria-hidden="true"
          className="flex h-12 w-12 items-center justify-center rounded-full bg-slate-100 text-2xl text-slate-500 dark:bg-slate-800 dark:text-slate-400"
        >
          {icon}
        </span>
      )}
      {title && <h3 className="text-lg font-semibold text-slate-800 dark:text-slate-100">{title}</h3>}
      <p className="max-w-md text-sm sm:text-base">{children}</p>
      {action && <div className="mt-1">{action}</div>}
    </div>
  );
}
