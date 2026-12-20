// Shared building blocks for every v2 screen. Plain solid surfaces, 16px text, large targets, one language at a time.
// No glass, blur, gradients or hover movement: they cost frames on weak PCs.
import React, { useId } from 'react';
import type { UILanguage } from '../i18n/strings';

/** Pick one language. Never show both. */
export const pick = (lang: UILanguage, hinglish: string, hi: string): string => (lang === 'hi' ? hi : hinglish);

/** ₹1,23,456 or ₹1,23,456.50. Unknown values show a dash, never a made-up zero. */
export function rupees(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  const digits = Number.isInteger(value) ? 0 : 2;
  const text = Math.abs(value).toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return `${value < 0 ? '-' : ''}₹${text}`;
}

type Tone = 'primary' | 'secondary' | 'danger';
const TONES: Record<Tone, string> = {
  primary: 'bg-brand-600 text-white border-brand-600 hover:bg-brand-700',
  secondary:
    'bg-white text-slate-800 border-slate-300 hover:bg-slate-50 dark:bg-slate-800 dark:text-slate-100 dark:border-slate-600 dark:hover:bg-slate-700',
  danger: 'bg-white text-red-700 border-red-300 hover:bg-red-50 dark:bg-slate-800 dark:text-red-300 dark:border-red-700',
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
      className={`inline-flex min-h-[44px] items-center justify-center gap-2 rounded-lg border px-4 text-base font-semibold focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 disabled:cursor-not-allowed disabled:opacity-50 ${TONES[tone]} ${className}`}
    />
  );
}

export function Card({
  title,
  action,
  children,
  className = '',
  ...rest
}: Omit<React.HTMLAttributes<HTMLElement>, 'title'> & { title?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <section
      {...rest}
      className={`rounded-xl border border-slate-200 bg-white p-4 text-base text-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100 ${className}`}
    >
      {(title || action) && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">{title}</h2>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

const INPUT =
  'min-h-[44px] w-full rounded-lg border border-slate-300 bg-white px-3 text-base text-slate-900 focus:outline focus:outline-2 focus:outline-brand-600 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100';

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
  good: 'border-green-300 bg-green-50 text-green-900 dark:border-green-800 dark:bg-green-950 dark:text-green-200',
  info: 'border-blue-300 bg-blue-50 text-blue-900 dark:border-blue-800 dark:bg-blue-950 dark:text-blue-200',
  warning: 'border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200',
  error: 'border-red-300 bg-red-50 text-red-900 dark:border-red-800 dark:bg-red-950 dark:text-red-200',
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
export function Empty({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 py-8 text-center text-base text-slate-600 dark:text-slate-400">
      <p>{children}</p>
      {action}
    </div>
  );
}
