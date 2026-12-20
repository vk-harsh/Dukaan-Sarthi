import type { ComponentProps } from 'react';
import { Input } from '../../ui/kit';
import { decimalText } from './lines';

type Props = Omit<ComponentProps<typeof Input>, 'value' | 'onChange' | 'ref'> & {
  places: number;
  value: string;
  onValue: (text: string) => void;
};

/** A number box that ignores letters. Not type="number": there the mouse wheel changes the amount by accident. */
export function DecimalInput({ places, onValue, ...rest }: Props) {
  return (
    <Input
      {...rest}
      inputMode="decimal"
      autoComplete="off"
      onFocus={(e) => e.target.select()}
      onChange={(e) => {
        const text = decimalText(e.target.value, places);
        if (text !== null) onValue(text);
      }}
    />
  );
}
