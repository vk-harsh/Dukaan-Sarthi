import type { Pack, PackField } from '../api/contract';
import { pick, type UILanguage } from './strings';

const PACK_NAMES_EN: Record<string, string> = {
  general: 'Any kind of shop',
  kirana: 'Grocery / General store',
  clothing: 'Clothing shop',
  mobile: 'Mobile / Electronics',
};

const FIELD_LABELS_EN: Record<string, string> = {
  expiry_date: 'Expiry date',
  size: 'Size',
  colour: 'Colour',
  brand: 'Brand',
  fabric: 'Fabric (cotton, silk...)',
  model: 'Model',
  ram_storage: 'RAM / Storage',
  warranty_months: 'Warranty (months)',
  imei: 'IMEI / Serial no.',
};

export function packDisplayName(pack: Pick<Pack, 'id' | 'name' | 'name_hi'>, uiLang: UILanguage): string {
  return pick(uiLang, pack.name, pack.name_hi, PACK_NAMES_EN[pack.id] ?? pack.name);
}

export function packFieldDisplayLabel(field: Pick<PackField, 'key' | 'label' | 'label_hi'>, uiLang: UILanguage): string {
  return pick(uiLang, field.label, field.label_hi, FIELD_LABELS_EN[field.key] ?? field.label);
}
