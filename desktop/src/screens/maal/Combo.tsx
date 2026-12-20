import { useId, useState, type KeyboardEvent } from 'react';
import { FIELD } from './fieldStyle';

export interface Choice {
  label: string;
  hint?: string;
}

interface Props {
  label: string;
  className?: string;
  hideLabel?: boolean; // the column heading already shows it
  hint?: string;
  value: string;
  choices: Choice[];
  newLabel?: string; // last choice: keep what was typed as a new name
  sarthiId: string;
  cell: string; // data-cell, so the form can move the cursor here
  onChange: (text: string) => void;
  onEnter: (text: string) => void;
  onTyping?: (typing: boolean) => void;
}

/** Type, see matches, press Enter. The first match is chosen unless the arrow keys move. */
export function Combo({ label, className = '', hideLabel, hint, value, choices, newLabel, sarthiId, cell, onChange, onEnter, onTyping }: Props) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [at, setAt] = useState(0);
  const options = newLabel ? [...choices, { label: newLabel }] : choices;
  const showing = open && options.length > 0;

  const choose = (index: number) => {
    const text = showing && index < choices.length ? choices[index].label : value;
    if (text !== value) onChange(text);
    setOpen(false);
    onEnter(text);
  };
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      choose(at);
    } else if (showing && e.key === 'Escape') {
      setOpen(false);
    } else if (showing && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      e.preventDefault();
      setAt((at + (e.key === 'ArrowDown' ? 1 : options.length - 1)) % options.length);
    }
  };

  return (
    <div className={`relative ${className}`}>
      <label htmlFor={id} className={hideLabel ? 'sr-only' : 'mb-1 block text-sm font-medium text-slate-700 dark:text-slate-300'}>
        {label}
      </label>
      <input
        id={id}
        role="combobox"
        autoComplete="off"
        aria-expanded={showing}
        aria-controls={`${id}-list`}
        aria-activedescendant={showing ? `${id}-${at}` : undefined}
        data-sarthi-id={sarthiId}
        data-cell={cell}
        value={value}
        onChange={(e) => {
          onChange(e.target.value);
          setAt(0);
          setOpen(true);
        }}
        onKeyDown={onKeyDown}
        onFocus={() => onTyping?.(true)}
        onBlur={() => {
          setOpen(false);
          onTyping?.(false);
        }}
        className={`${FIELD} min-h-[44px] scroll-mb-96 px-3`} // leaves room for the matches above the fixed total
      />
      {hint && !showing && <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">{hint}</p>}
      <ul
        id={`${id}-list`}
        role="listbox"
        aria-label={label}
        hidden={!showing}
        className="absolute left-0 top-full z-20 mt-1 w-full min-w-[18rem] rounded-lg border border-slate-300 bg-white py-1 shadow-lg dark:border-slate-600 dark:bg-slate-800"
      >
        {options.map((o, i) => (
          <li
            key={i}
            id={`${id}-${i}`}
            role="option"
            aria-selected={i === at}
            // mousedown comes before blur, which would close the list
            onMouseDown={(e) => {
              e.preventDefault();
              choose(i);
            }}
            className={`flex min-h-[44px] cursor-pointer items-center justify-between gap-3 px-3 py-1 text-base ${
              i === at ? 'bg-brand-600 text-white' : 'text-slate-900 dark:text-slate-100'
            }`}
          >
            <span className="min-w-0 break-words">{o.label}</span>
            {'hint' in o && <span className="shrink-0 text-sm">{o.hint}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}
