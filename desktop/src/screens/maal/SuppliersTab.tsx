import { useRef, useState, type FormEvent } from 'react';
import type { Supplier } from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import type { UILanguage } from '../../i18n/strings';
import { Button, Card, Empty, Input, Notice, pick, rupees } from '../../ui/kit';
import { errorText } from './format';
import { LoadState } from './LoadState';
import { PaySupplier } from './PaySupplier';
import { useLoad } from './useLoad';

export function SuppliersTab({ uiLang }: { uiLang: UILanguage }) {
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const { data, error, reload } = useLoad<{ suppliers: Supplier[] }>('/api/suppliers');
  const [payingId, setPayingId] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [message, setMessage] = useState({ text: '', supplierId: 0 }); // 0 = about the whole list
  const payButton = useRef<HTMLButtonElement | null>(null);

  if (!data) return <LoadState error={error} retry={reload} uiLang={uiLang} />;

  const suppliers = [...data.suppliers].sort((a, b) => b.balance_due - a.balance_due);
  const totalDue = suppliers.reduce((sum, s) => sum + Math.max(0, s.balance_due), 0);
  const added = (text: string) => {
    setMessage({ text, supplierId: 0 });
    setAdding(false);
    void reload();
  };
  const closePay = () => {
    setPayingId(null);
    payButton.current?.focus();
  };
  const paid = (supplierId: number, text: string) => {
    setMessage({ text, supplierId });
    closePay();
    void reload();
  };
  const addButton = (
    <Button data-sarthi-id="maal.supplier.add" autoFocus={message.text !== ''} onClick={() => setAdding(true)}>
      {t('Naya supplier jodein', 'नया सप्लायर जोड़ें', 'Add supplier')}
    </Button>
  );

  return (
    <div className="space-y-4">
      {message.text && !message.supplierId && <Notice kind="good">{message.text}</Notice>}
      {Boolean(error) && <LoadState error={error} retry={reload} uiLang={uiLang} />}
      {adding && <AddSupplier uiLang={uiLang} onAdded={added} onClose={() => setAdding(false)} />}
      <Card>
        {suppliers.length === 0 ? (
          <Empty action={!adding && addButton}>
            {t(
              'Abhi koi supplier nahi hai. "Maal aaya" mein bill likhenge to supplier apne aap jud jayega.',
              'अभी कोई सप्लायर नहीं है। "माल आया" में बिल लिखेंगे तो सप्लायर अपने आप जुड़ जाएगा।',
              'No suppliers yet. Recording a purchase will add suppliers automatically.'
            )}
          </Empty>
        ) : (
          <>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
              <p>
                <span className="mr-2 text-3xl font-bold tabular-nums">{rupees(Math.round(totalDue * 100) / 100)}</span>
                {t('supplier ko dena hai', 'सप्लायर को देना है', 'due to suppliers')}
              </p>
              {!adding && addButton}
            </div>
            <ul data-sarthi-id="maal.supplier.list">
              {suppliers.map((s) => (
                <li key={s.id} className="border-t border-slate-200 py-2 dark:border-slate-700">
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                    <div className="min-w-[10rem] flex-1">
                      <span className="block break-words font-semibold">{s.name}</span>
                      <span className="text-sm text-slate-600 dark:text-slate-400">{s.mobile}</span>
                    </div>
                    <span className="font-semibold tabular-nums">
                      {s.balance_due > 0 && t(`${rupees(s.balance_due)} dena hai`, `${rupees(s.balance_due)} देना है`, `${rupees(s.balance_due)} due`)}
                      {s.balance_due < 0 && t(`${rupees(-s.balance_due)} advance diya hai`, `${rupees(-s.balance_due)} एडवांस दिया है`, `${rupees(-s.balance_due)} advance`)}
                      {s.balance_due === 0 && t('Kuch baaki nahi', 'कुछ बाकी नहीं', 'Settled')}
                    </span>
                    <Button
                      data-sarthi-id="maal.supplier.pay"
                      aria-label={t(`${s.name} ko paisa dein`, `${s.name} को पैसा दें`, `Pay ${s.name}`)}
                      aria-expanded={payingId === s.id}
                      onClick={(e) => {
                        payButton.current = e.currentTarget;
                        setPayingId(payingId === s.id ? null : s.id);
                      }}
                    >
                      {t('Paisa dein', 'पैसा दें', 'Record payment')}
                    </Button>
                  </div>
                  {payingId === s.id && <PaySupplier supplier={s} uiLang={uiLang} onPaid={(text) => paid(s.id, text)} onStale={() => void reload()} onClose={closePay} />}
                  {message.supplierId === s.id && payingId !== s.id && <Notice kind="good">{message.text}</Notice>}
                </li>
              ))}
            </ul>
          </>
        )}
      </Card>
    </div>
  );
}

interface AddProps {
  uiLang: UILanguage;
  onAdded: (message: string) => void;
  onClose: () => void;
}

function AddSupplier({ uiLang, onAdded, onClose }: AddProps) {
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const { request } = useApi();
  const [form, setForm] = useState({ name: '', mobile: '', gstin: '', address: '' });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!form.name.trim()) return setError(t('Supplier ka naam likhiye.', 'सप्लायर का नाम लिखिए।', 'Enter the supplier name.'));
    setSaving(true);
    setError('');
    try {
      await request('post', '/api/suppliers', form);
      onAdded(t(`${form.name.trim()} jud gaya.`, `${form.name.trim()} जुड़ गया।`, `Added ${form.name.trim()}.`));
    } catch (err) {
      setError(errorText(err, uiLang));
      setSaving(false);
    }
  };
  const field = (key: keyof typeof form, label: string) => (
    <Input
      label={label}
      autoFocus={key === 'name'}
      data-sarthi-id={`maal.supplier.${key}`}
      value={form[key]}
      onChange={(e) => setForm({ ...form, [key]: e.target.value })}
    />
  );

  return (
    <Card title={t('Naya supplier', 'नया सप्लायर', 'New supplier')}>
      <form onSubmit={save} noValidate className="space-y-4">
        <div className="grid grid-cols-2 gap-x-4 gap-y-3">
          {field('name', t('Naam', 'नाम', 'Name'))}
          {field('mobile', t('Mobile (agar hai)', 'मोबाइल (अगर है)', 'Mobile (optional)'))}
          {field('gstin', t('GST number (agar hai)', 'GST नंबर (अगर है)', 'GST number (optional)'))}
          {field('address', t('Pata (agar hai)', 'पता (अगर है)', 'Address (optional)'))}
        </div>
        {error && <Notice kind="error">{error}</Notice>}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" tone="primary" disabled={saving} data-sarthi-id="maal.supplier.save">
            {t('Supplier save karein', 'सप्लायर सेव करें', 'Save supplier')}
          </Button>
          <Button data-sarthi-id="maal.supplier.close" onClick={onClose}>
            {t('Rehne dein', 'रहने दें', 'Cancel')}
          </Button>
        </div>
      </form>
    </Card>
  );
}
