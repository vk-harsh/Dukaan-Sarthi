// Extra product details for the shop's business type (size, colour, IMEI...). Used by the product form and by billing.
import type { PackField } from '../../api/contract';
import type { UILanguage } from '../../i18n/strings';
import { packFieldDisplayLabel } from '../../i18n/packLabels';
import { Input, Select } from '../../ui/kit';

export function PackFields({
  fields,
  value,
  onChange,
  uiLang,
}: {
  fields: PackField[];
  value: Record<string, unknown>;
  onChange: (next: Record<string, unknown>) => void;
  uiLang: UILanguage;
}) {
  return (
    <>
      {fields.map((f) => {
        const label = packFieldDisplayLabel(f, uiLang);
        const current = String(value[f.key] ?? '');
        const set = (text: string) => onChange({ ...value, [f.key]: text });
        return f.type === 'choice' ? (
          <Select
            key={f.key}
            label={label}
            data-sarthi-id={`packs.field.${f.key}`}
            value={current}
            onChange={(e) => set(e.target.value)}
          >
            <option value="">—</option>
            {/* A value saved earlier stays visible even if the pack no longer offers it. */}
            {[...new Set([...f.options, current])].filter(Boolean).map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </Select>
        ) : (
          <Input
            key={f.key}
            label={label}
            type={f.type}
            data-sarthi-id={`packs.field.${f.key}`}
            value={current}
            onChange={(e) => set(e.target.value)}
          />
        );
      })}
    </>
  );
}
