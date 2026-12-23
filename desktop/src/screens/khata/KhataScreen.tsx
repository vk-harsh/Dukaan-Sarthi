import { useState, useEffect, useRef } from 'react';
import type { Customer, Daybook, KhataBalance, KhataAccount } from '../../api/contract';
import { isSaveConflict, localeFor, saveConflictText, saveUnknownText, type UILanguage } from '../../i18n/strings';
import { Badge, Button, Input, Select, Card, Empty, Notice, PageHeader, pick, plural, rupees } from '../../ui/kit';
import { type Approval, useFinancialForm } from '../../hooks/useFinancialReview';
import { hasChangedPending, isUncertainSaveError, refusePendingSave, resolvePendingSave, startPendingSave } from '../../hooks/usePendingSaves';
import { KHATA_DRAFT, readDraft, SAVE_SETTLED, settleSave, useDraftRevision, type SettledSave } from '../../hooks/shopDrafts';
import { useApi } from '../../hooks/useApi';
import { CloseDay } from '../hisaab/CloseDay';

type Tab = 'khata' | 'customers' | 'daybook';

interface SavedEntry {
  id?: number;
  customer?: string;
  party_name?: string;
  amount?: number;
}
const sameEntry = (saved: SavedEntry, customer: string, amount: number) =>
  (saved.customer ?? saved.party_name ?? '').trim().toLowerCase() === customer.trim().toLowerCase() &&
  Math.round((saved.amount ?? 0) * 100) === Math.round(amount * 100);

const PAY_MODES = ['cash', 'upi', 'bank'];
interface KhataDraft { key: string; customer: string; amount: string; note: string; mode: string; credit: boolean }
function loadKhataDraft(): KhataDraft | null {
  const d = readDraft<KhataDraft>(KHATA_DRAFT);
  if (!d || ![d.key, d.customer, d.amount].every((v) => typeof v === 'string')) return null;
  return {
    key: d.key,
    customer: d.customer,
    amount: d.amount,
    note: typeof d.note === 'string' ? d.note : '',
    mode: PAY_MODES.includes(d.mode) ? d.mode : 'cash',
    credit: Boolean(d.credit),
  };
}

export function KhataScreen({ uiLang, owner, billing }: { uiLang: UILanguage; owner: boolean; billing: () => void }) {
  const { request } = useApi();
  const t = (a: string, b: string, c: string) => pick(uiLang, a, b, c);
  const tabs = {
    khata: t('Khata / Udhaar', 'खाता / उधार', 'Customer Credit'),
    customers: t('Grahak', 'ग्राहक', 'Customers'),
    daybook: t('Roznamcha', 'रोज़नामचा', 'Daybook'),
  };
  const [savedDraft] = useState(loadKhataDraft);
  const [tab, setTab] = useState<Tab>('khata');
  const [rows, setRows] = useState<KhataBalance[]>([]);
  const [people, setPeople] = useState<Customer[]>([]);
  const [book, setBook] = useState<Daybook>();
  const [account, setAccount] = useState<KhataAccount>();
  const [customer, name] = useState(savedDraft?.customer ?? '');
  const [amount, sum] = useState(savedDraft?.amount ?? '');
  const [note, describe] = useState<string>(savedDraft?.note ?? '');
  const [mode, setMode] = useState<string>(savedDraft?.mode ?? 'cash');
  const [credit, paid] = useState<boolean>(savedDraft?.credit ?? false);
  const [person, setPerson] = useState('');
  const [mobile, setMobile] = useState('');
  const [cash, setCash] = useState('');
  const [memo, setMemo] = useState('');

  const [direction, setDirection] = useState('out');
  const [message, say] = useState('');
  const [error, fail] = useState('');
  const [version, refresh] = useState(0);
  const [largest, sort] = useState(false);
  const [searchDue, setSearchDue] = useState('');
  const [busy, setBusy] = useState(false);
  const key = useRef(savedDraft?.key ?? crypto.randomUUID());
  // The daybook and customer forms have their own key: the khata entry may still be waiting to hear whether it was saved.
  const otherKey = useRef(crypto.randomUUID());
  // Sarthi started this entry, so its review can say what is still missing.
  const [asked, setAsked] = useState(false);

  const revision = useDraftRevision(KHATA_DRAFT, customer.trim() || amount.trim() || note.trim()
    ? { key: key.current, customer, amount, note, mode, credit } : null);

  // "Check records" found what became of the save this form is still showing.
  useEffect(() => {
    const settled = (e: Event) => {
      const save = (e as CustomEvent<SettledSave>).detail;
      if (save.key !== key.current || save.kind !== (credit ? 'payment' : 'khata')) return;
      key.current = crypto.randomUUID();
      fail('');
      if (save.same && save.revision === revision.current) {
        sum('');
        describe('');
        setAsked(false);
      }
      refresh((v) => v + 1);
    };
    window.addEventListener(SAVE_SETTLED, settled);
    return () => window.removeEventListener(SAVE_SETTLED, settled);
  }, [credit]);

  const showError = (e: unknown) => fail(isSaveConflict(e) ? saveConflictText(uiLang) : e instanceof Error ? e.message : t('Dobara koshish karein', 'फिर कोशिश करें', 'Please try again'));

  useEffect(() => {
    let live = true;
    Promise.all([
      request<{ balances: KhataBalance[] }>('get', '/api/khata/balances'),
      request<{ customers: Customer[] }>('get', '/api/customers'),
      request<Daybook>('get', '/api/daybook/summary'),
    ])
      .then(([a, b, c]) => {
        if (live) {
          setRows(a.balances);
          setPeople(b.customers);
          setBook(c);
        }
      })
      .catch(showError);
    return () => {
      live = false;
    };
  }, [version, request]);

  useEffect(() => {
    setAccount(undefined);
    if (!customer.trim()) return;
    let live = true;
    const timer = setTimeout(
      () =>
        request<KhataAccount>('get', '/api/khata/account?customer=' + encodeURIComponent(customer.trim()))
          .then((a) => {
            if (live) setAccount(a);
          })
          .catch((e) => {
            if (live) showError(e);
          }),
      150,
    );
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [customer, version, request]);

  useEffect(() => {
    function select(next: string) {
      if (next === 'billing') billing();
      if (next === 'khata' || next === 'customers' || next === 'daybook') setTab(next);
    }
    const shortcut = (e: KeyboardEvent) => {
      if (e.altKey) select(['', 'billing', 'customers', 'daybook', 'khata'][Number(e.key)]);
    };
    const handle = (e: Event) => {
      const d = (e as CustomEvent).detail || {};
      if (e.type === 'sarthi:shop-tab') {
        if (['billing', 'khata', 'customers', 'daybook'].includes(d.tab)) e.preventDefault();
        select(d.tab);
        if (d.tab === 'customers') {
          setPerson(d.customer || '');
          setMobile(d.mobile || '');
        }
        if (d.tab === 'daybook') {
          setDirection(d.direction === 'in' ? 'in' : 'out');
          setCash(String(d.amount || ''));
          setMemo(d.note || '');
        }
        return;
      }
      setTab('khata');

      const fresh = e.type === 'sarthi:khata-prefill';
      if (fresh || PAY_MODES.includes(d.payment_mode)) setMode(PAY_MODES.includes(d.payment_mode) ? d.payment_mode : 'cash');
      if (fresh) setAsked(true);
      if (fresh || d.customer) name(d.customer || '');
      if (fresh || d.amount != null) sum(String(d.amount ?? ''));
      if (fresh || d.note != null) describe(d.note || '');
      if (fresh || d.entry_type) paid(['credit', 'payment_credit', 'udhaar_credit'].includes(d.entry_type));
      if (d.replace_from && d.replace_to) {
        const from = String(d.replace_from).toLowerCase();
        if (customer.toLowerCase().includes(from)) name(d.replace_to);
        else describe((v) => v.replace(d.replace_from, d.replace_to));
      }
    };
    const events = ['sarthi:shop-tab', 'sarthi:khata-prefill', 'sarthi:khata-patch'];
    events.forEach((id) => window.addEventListener(id, handle));
    window.addEventListener('keydown', shortcut);
    return () => {
      events.forEach((id) => window.removeEventListener(id, handle));
      window.removeEventListener('keydown', shortcut);
    };
  }, [billing, customer, tab]);

  const base = { confirmed: true, idempotency_key: key.current };
  const transaction = credit
    ? { ...base, party_name: customer.trim(), category: 'udhaar_received', direction: 'in', amount: Number(amount), mode, note }
    : { ...base, customer: customer.trim(), item: note.trim() || 'Udhaar', action: 'udhaar_debit', amount: Number(amount), quantity: 1, unit: 'unit' };
  useFinancialForm(tab !== 'khata' || !(customer.trim() && amount.trim()) && !asked ? null : {
    kind: credit ? 'payment' : 'khata', body: transaction, save,
    summary: { problem: !customer.trim() ? t('Naam likhein', 'नाम लिखें', 'Enter a customer name')
      : !(Number(amount) > 0) ? t('Rakam likhein', 'रकम लिखें', 'Enter the amount') : null, customer: customer.trim(), amount: Number(amount), entry_type: credit ? 'credit' : 'debit',
      payment_mode: credit ? mode : undefined, note },
  });

  async function save(approval?: Approval) {
    if (busy) return;
    let reference: string | undefined;
    setBusy(true);
    fail('');
    say('');
    try {

      if (tab === 'khata') {
        if (!customer.trim()) throw new Error(t('Naam likhein', 'नाम लिखें', 'Enter a customer name'));
        const submitted = { key: key.current, revision: revision.current, kind: credit ? 'payment' as const : 'khata' as const };
        if (hasChangedPending(submitted.kind, submitted.key, submitted.revision)) {
          throw new Error(t('Pehle pichhla save jaanchein.', 'पहले पिछला सेव जाँचें।', 'Check the previous save before saving changes.'));
        }
        const saveKey = startPendingSave({
          ...submitted,
          customer: customer.trim(),
          amount: Number(amount),
          role: owner ? 'owner' : 'staff',
        });
        const body = { ...transaction, ...(approval ? { assistant_approval: approval } : {}) };
        let res: { idempotent_replay?: boolean; entry?: SavedEntry } & SavedEntry;
        try {
          res = await request<{ idempotent_replay?: boolean; entry?: SavedEntry } & SavedEntry>(
            'post', credit ? '/api/daybook/entry' : '/api/khata/commit', body);
        } catch (e) {
          if (isSaveConflict(e)) settleSave({ ...submitted, same: false });
          if (isUncertainSaveError(e)) {
            resolvePendingSave(saveKey, 'uncertain');
            fail(t(
              'Save ka pata nahi chala. Dobara save karne se pehle khata record check karein.',
              'सेव का पता नहीं चला। दोबारा सेव करने से पहले खाता रिकॉर्ड जाँचें।',
              'Could not confirm save. Check recent records before retrying.'
            ));
          } else {
            refusePendingSave(saveKey, e, isSaveConflict(e) ? saveConflictText(uiLang) : (e as Error).message);
            showError(e);
          }
          if (approval) throw e;
          return;
        }
        if (res.idempotent_replay && !sameEntry(res.entry ?? res, customer, Number(amount))) {
          // An earlier try did save, before the form was changed. What is on screen now has not been saved.
          key.current = crypto.randomUUID();
          refresh((v) => v + 1);
          const was = res.entry ?? res;
          const text = `${was.customer ?? was.party_name}, ${rupees(was.amount ?? 0)}`;
          const msg = t(
            `Pehle wali entry save ho chuki thi: ${text}. Abhi wali save nahi hui. Khata dekhkar hi dobara save karein.`,
            `पहले वाली एंट्री सेव हो चुकी थी: ${text}। अभी वाली सेव नहीं हुई। खाता देखकर ही दोबारा सेव करें।`,
            `An earlier entry was already saved: ${text}. This one is not saved. Check the account before saving again.`
          );
          resolvePendingSave(saveKey, 'failed', { error: msg });
          throw new Error(msg);
        }
        const id = res.entry?.id ?? res.id;
        reference = id ? (credit ? 'DB-' : 'KH-') + id : '';
        if (!reference) {
          resolvePendingSave(saveKey, 'uncertain');
          return;
        }
        resolvePendingSave(saveKey, 'saved', { reference });
        settleSave({ ...submitted, same: true });
        say(t('Khata likh diya', 'खाता लिख दिया', 'Credit entry saved'));
      } else if (tab === 'customers') {
        await request('post', '/api/customers', { confirmed: true, name: person, mobile });
        setPerson('');
        setMobile('');
        say(t('Grahak jod diya', 'ग्राहक जोड़ दिया', 'Customer added'));
      } else {
        await request('post', '/api/daybook/entry', {
          confirmed: true,
          idempotency_key: otherKey.current,
          direction,
          amount: Number(cash),
          note: memo,
          mode: 'cash',
          category: direction === 'out' ? 'expense' : 'other',
        });
        setCash('');
        setMemo('');
        say(t('Roznamcha likh diya', 'रोज़नामचा लिख दिया', 'Daybook entry saved'));
      }
      if (tab !== 'khata') otherKey.current = crypto.randomUUID();
      refresh((v) => v + 1);
      return reference;
    } catch (e) {
      if (tab !== 'khata' && isSaveConflict(e)) {
        otherKey.current = crypto.randomUUID();
        refresh((v) => v + 1);
      }
      if (tab === 'daybook' && isUncertainSaveError(e)) fail(saveUnknownText(uiLang));
      else showError(e);
      if (approval) throw e;
    } finally {
      setBusy(false);
    }
  }
  const total = rows.reduce((s, r) => s + Math.max(0, Math.round(r.balance * 100)), 0);
  const dueQuery = searchDue.trim().toLowerCase();
  const ordered = [...rows]
    .filter((r) => !dueQuery || r.customer.toLowerCase().includes(dueQuery) || (r.mobile ?? '').includes(dueQuery))
    .sort((a, b) => (largest ? b.balance - a.balance : b.oldest_due_days - a.oldest_due_days) || b.balance - a.balance);
  const debit = t('Udhaar likho', 'उधार लिखें', 'Record Credit'),
    payment = t('Paisa mila', 'पैसा मिला', 'Payment Received');
  const money = { required: true, type: 'number', min: '0.01', step: '0.01', label: t('Rakam ₹', 'रकम ₹', 'Amount (₹)') };
  const choose = (v: string) => {
    name(v);
    sum('');
    describe('');
    paid(true);
    setTab('khata');
    say('');
    fail('');
  };
  return (
    <div className="space-y-4">
      <PageHeader
        title={t('Khata aur udhaar', 'खाता और उधार', 'Customer Credit')}
        subtitle={
          <span className="inline-flex flex-wrap items-center gap-2">
            <span>
              {t('Kul udhaar', 'कुल उधार', 'Outstanding dues')}{' '}
              <strong className="tabular-nums text-slate-900 dark:text-slate-100">{rupees(total / 100)}</strong>
            </span>
            <Badge tone={rows.length > 0 ? 'warning' : 'good'}>
              {t(`${rows.length} grahak`, `${rows.length} ग्राहक`, plural(rows.length, 'customer'))}
            </Badge>
          </span>
        }
        actions={
          <>
            {(Object.keys(tabs) as Tab[]).map((k) => (
              <Button
                key={k}
                tone={tab === k ? 'primary' : 'secondary'}
                onClick={() => {
                  setTab(k);
                  say('');
                  fail('');
                }}
              >
                {tabs[k]}
              </Button>
            ))}
          </>
        }
      />
      {error && <Notice kind="error">{error}</Notice>}
      {message && <Notice kind="good">{message}</Notice>}
      <form

        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <fieldset disabled={busy}>
          {tab === 'khata' ? (
            <div className="khata-grid flex flex-wrap items-start gap-4">
              <Card className="min-w-0 grow basis-[19rem]" title={t('Baaki hisaab', 'बाकी हिसाब', 'Open balances')}>
                <div className="space-y-2">
                  <Input
                    label={t('Grahak khojein', 'ग्राहक खोजें', 'Search customer')}
                    placeholder={t('Naam ya mobile', 'नाम या मोबाइल', 'Name or mobile')}
                    value={searchDue}
                    onChange={(e) => setSearchDue(e.target.value)}
                  />
                  <Select
                    label={t('Pehle dikhayein', 'पहले दिखाएँ', 'Sort by')}
                    value={String(largest)}
                    onChange={(e) => sort(e.target.value === 'true')}
                  >
                    <option value="false">{t('Sabse purana', 'सबसे पुराना', 'Oldest first')}</option>
                    <option value="true">{t('Sabse bada', 'सबसे बड़ा', 'Largest first')}</option>
                  </Select>
                </div>
                <div className="mt-3 max-h-96 overflow-auto">
                  {rows.length === 0 ? (
                    <Empty title={t('Sabhi payment chukta hain.', 'सभी भुगतान चुकता हैं।', 'All payments are settled.')}>
                      {t(
                        'Abhi kisi grahak par udhaar baaki nahi hai. Nayi udhaar entry yahan se likh sakte hain.',
                        'अभी किसी ग्राहक पर उधार बाकी नहीं है। नई उधार एंट्री दाईं ओर से लिख सकते हैं।',
                        'No customers have pending balances right now. Use the form to record credit when needed.'
                      )}
                    </Empty>
                  ) : ordered.length === 0 ? (
                    <Empty>
                      {t('Koi matching grahak nahi mila.', 'कोई मिलता ग्राहक नहीं मिला।', 'No matching customer found.')}
                    </Empty>
                  ) : (
                    ordered.map((r) => (
                      <Button key={r.customer} data-testid="khata-due" className="mt-2 w-full flex-wrap justify-between py-2" onClick={() => choose(r.customer)}>
                        {/* The whole name, on as many lines as it needs; the amount moves under it when there is no room beside it. */}
                        <span className="min-w-0 grow basis-40 break-words text-left">
                          <span className="block font-semibold">{r.customer}</span>
                          <span className="block text-xs font-normal text-slate-600 dark:text-slate-400">
                            {t(`${r.oldest_due_days} din`, `${r.oldest_due_days} दिन`, plural(r.oldest_due_days, 'day'))}
                          </span>
                        </span>
                        <span className="shrink-0 tabular-nums text-amber-800 dark:text-amber-300">{rupees(r.balance)}</span>
                      </Button>
                    ))
                  )}
                </div>
              </Card>
              <div className="khata-editor min-w-0 grow-[2] basis-[18.5rem] space-y-3">
                <Card
                  data-sarthi-id="form.khata_add"
                  title={<span className="break-words">{customer || t('Nayi entry', 'नई एंट्री', 'New entry')}</span>}
                  action={
                    <Badge tone={credit ? 'good' : 'warning'}>
                      {credit ? payment : debit}
                    </Badge>
                  }
                >
                  <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,10rem),1fr))] items-end gap-3">
                    <Input
                      label={t('Grahak', 'ग्राहक', 'Customer')}
                      data-testid="khata-customer-input"
                      required
                      list="names"
                      value={customer}
                      onChange={(e) => name(e.target.value)}
                    />
                    <datalist id="names">
                      {people.map((p) => (
                        <option key={p.id} value={p.name} />
                      ))}
                    </datalist>
                    <Input
                      {...money}
                      data-testid="khata-amount-input"
                      value={amount}
                      onChange={(e) => sum(e.target.value)}
                    />
                    <Select
                      label={t('Kya hua?', 'क्या हुआ?', 'Entry type')}
                      data-testid="khata-action-select"
                      value={credit ? 'payment_credit' : 'udhaar_debit'}
                      onChange={(e) => paid(e.target.value === 'payment_credit')}
                    >
                      <option value="udhaar_debit">{debit}</option>
                      <option value="payment_credit">{payment}</option>
                    </Select>
                    <Input
                      label={t('Vivaran', 'विवरण', 'Note')}
                      data-testid="khata-note-input"
                      value={note}
                      onChange={(e) => describe(e.target.value)}
                    />
                    {credit && (
                      <Select
                        label={t('Kaise mila?', 'कैसे मिला?', 'Payment method')}
                        value={mode}
                        onChange={(e) => setMode(e.target.value)}
                      >
                        <option value="cash">{t('Nakad', 'नकद', 'Cash')}</option>
                        <option value="upi">UPI</option>
                        <option value="bank">{t('Bank', 'बैंक', 'Bank')}</option>
                      </Select>
                    )}
                    <Button
                      tone="primary"
                      type="submit"
                      data-testid="khata-submit-btn"
                      className={credit ? 'border-emerald-600 bg-emerald-600 hover:bg-emerald-700' : ''}
                    >
                      {credit ? payment : debit} {amount && rupees(Number(amount))}
                    </Button>
                  </div>
                </Card>
                {account && (
                  <Card
                    title={t('Baaki', 'बाकी', 'Due') + ' ' + rupees(account.balance)}
                    action={
                      account.balance > 0 && (
                        <Button
                          onClick={() =>
                            void navigator.clipboard
                              .writeText(
                                account.customer +
                                  t(' ji, aapka baaki hai ', ' जी, आपका बाकी है ', ', your pending balance is ') +
                                  rupees(account.balance),
                              )
                              .then(() => say(t('Sandesh copy hua', 'संदेश कॉपी हुआ', 'Reminder copied')))
                              .catch(showError)
                          }
                        >
                          {t('Yaad dilane ka sandesh copy karein', 'याद दिलाने का संदेश कॉपी करें', 'Copy payment reminder')}
                        </Button>
                      )
                    }
                  >
                    {account.entries
                      .slice()
                      .reverse()
                      .map((e) => (
                        <div key={e.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 py-2 text-sm dark:border-slate-800">
                          <span className="min-w-0">
                            {new Date(e.created_at * 1000).toLocaleDateString(localeFor(uiLang))} · {e.invoice_no || e.item}
                          </span>
                          <span className={`font-semibold tabular-nums ${e.action === 'payment_credit' ? 'text-emerald-700 dark:text-emerald-300' : 'text-amber-800 dark:text-amber-300'}`}>
                            {e.action === 'payment_credit' ? '−' : '+'}
                            {rupees(e.amount)}
                          </span>
                          <strong className="tabular-nums">
                            {t('Baaki', 'बाकी', 'Balance')} {rupees(e.balance)}
                          </strong>
                        </div>
                      ))}
                  </Card>
                )}
              </div>
            </div>
          ) : tab === 'customers' ? (
            <Card title={t('Naya grahak', 'नया ग्राहक', 'New customer')}>
              <div className="flex flex-wrap gap-2 items-end">
                <Input
                  label={t('Naam', 'नाम', 'Name')}
                  required
                  placeholder={t('Customer Name', 'नाम', 'Customer name')}
                  value={person}
                  onChange={(e) => setPerson(e.target.value)}
                />
                <Input label={t('Mobile', 'मोबाइल', 'Mobile')} value={mobile} onChange={(e) => setMobile(e.target.value)} />
                <Button type="submit" tone="primary">
                  {t('Jodein', 'जोड़ें', 'Add')}
                </Button>
              </div>
              {people.map((p) => (
                <Button className="mt-3 mr-2" key={p.id} onClick={() => choose(p.name)}>
                  {p.name} {p.mobile}
                </Button>
              ))}
            </Card>
          ) : (
            <Card title={t('Galle mein', 'गल्ले में', 'Cash in drawer') + ' ' + rupees(book?.expected_cash)}>
              <div className="flex flex-wrap items-end gap-2">
                <Select label={t('Nakad', 'नकद', 'Cash flow')} value={direction} onChange={(e) => setDirection(e.target.value)}>
                  <option value="out">{t('Gaya', 'गया', 'Out')}</option>
                  <option value="in">{t('Aaya', 'आया', 'In')}</option>
                </Select>
                <Input {...money} data-testid="cash-amount" value={cash} onChange={(e) => setCash(e.target.value)} />
                <Input
                  label={t('Note', 'विवरण', 'Note')}
                  placeholder={t('Note', 'विवरण', 'Note')}
                  value={memo}
                  onChange={(e) => setMemo(e.target.value)}
                />
                <Button type="submit" tone="primary" disabled={book?.is_closed}>
                  {t('Likhein', 'लिखें', 'Save')}
                </Button>
              </div>
              {book && book.entries.length === 0 ? (
                <div className="mt-4">
                  <Empty>{t('Aaj roznamche mein koi entry nahi hai.', 'आज रोज़नामचे में कोई एंट्री नहीं है।', 'No daybook entries recorded today.')}</Empty>
                </div>
              ) : (
                book?.entries.map((e) => (
                  <div key={e.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 py-2.5 text-sm dark:border-slate-800">
                    <span>
                      <Badge tone={e.direction === 'in' ? 'good' : 'warning'} className="mr-2">
                        {e.direction === 'in' ? '+' : '−'} {rupees(e.amount)}
                      </Badge>
                      {e.note || e.category}
                    </span>
                    <Badge tone="neutral">{e.mode.toUpperCase()}</Badge>
                  </div>
                ))
              )}
            </Card>
          )}
        </fieldset>
      </form>
      {owner && tab === 'daybook' && book && (
        <CloseDay
          key={version}
          days={[]}
          date={book.business_date}
          onSaved={() => refresh((v) => v + 1)}
          uiLang={uiLang}
        />
      )}
    </div>
  );
}
