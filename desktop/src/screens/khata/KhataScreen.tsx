import { useState, useEffect, useRef } from 'react';
import type { Customer, Daybook, KhataBalance, KhataAccount } from '../../api/contract';
import { localeFor, type UILanguage } from '../../i18n/strings';
import { Button, Input, Select, Card, Notice, pick, rupees } from '../../ui/kit';
import { useApi } from '../../hooks/useApi';
import { CloseDay } from '../hisaab/CloseDay';

type Tab = 'khata' | 'customers' | 'daybook';
export function KhataScreen({ uiLang, owner, billing }: { uiLang: UILanguage; owner: boolean; billing: () => void }) {
  const { request } = useApi();
  const t = (a: string, b: string, c: string) => pick(uiLang, a, b, c);
  const tabs = {
    khata: t('Khata / Udhaar', 'खाता / उधार', 'Customer Credit'),
    customers: t('Grahak', 'ग्राहक', 'Customers'),
    daybook: t('Roznamcha', 'रोज़नामचा', 'Daybook'),
  };
  const [tab, setTab] = useState<Tab>('khata');
  const [rows, setRows] = useState<KhataBalance[]>([]);
  const [people, setPeople] = useState<Customer[]>([]);
  const [book, setBook] = useState<Daybook>();
  const [account, setAccount] = useState<KhataAccount>();
  const [customer, name] = useState('');
  const [amount, sum] = useState('');
  const [note, describe] = useState('');
  const [mode, setMode] = useState('cash');
  const [credit, paid] = useState(false);
  const [person, setPerson] = useState('');
  const [mobile, setMobile] = useState('');
  const [cash, setCash] = useState('');
  const [memo, setMemo] = useState('');
  const [direction, setDirection] = useState('out');
  const [message, say] = useState('');
  const [error, fail] = useState('');
  const [version, refresh] = useState(0);
  const [largest, sort] = useState(false);
  const [busy, setBusy] = useState(false);
  const key = useRef(crypto.randomUUID());
  const form = useRef<HTMLFormElement>(null);
  const showError = (e: unknown) => fail(e instanceof Error ? e.message : t('Dobara koshish karein', 'फिर कोशिश करें', 'Please try again'));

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
      if (e.type === 'sarthi:khata-submit') {
        if (tab === 'khata') form.current?.requestSubmit();
        return;
      }
      const fresh = e.type === 'sarthi:khata-prefill';
      if (fresh) setMode('cash');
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
    const events = ['sarthi:shop-tab', 'sarthi:khata-prefill', 'sarthi:khata-patch', 'sarthi:khata-submit'];
    events.forEach((id) => window.addEventListener(id, handle));
    window.addEventListener('keydown', shortcut);
    return () => {
      events.forEach((id) => window.removeEventListener(id, handle));
      window.removeEventListener('keydown', shortcut);
    };
  }, [billing, customer, tab]);

  async function save() {
    if (busy) return;
    setBusy(true);
    fail('');
    say('');
    try {
      const base = { confirmed: true, idempotency_key: key.current };
      if (tab === 'khata') {
        if (!customer.trim()) throw new Error(t('Naam likhein', 'नाम लिखें', 'Enter a customer name'));
        if (credit) {
          await request('post', '/api/daybook/entry', {
            ...base,
            party_name: customer.trim(),
            category: 'udhaar_received',
            direction: 'in',
            amount: Number(amount),
            mode,
            note,
          });
        } else
          await request('post', '/api/khata/commit', {
            ...base,
            customer: customer.trim(),
            item: note.trim() || 'Udhaar',
            action: 'udhaar_debit',
            amount: Number(amount),
            quantity: 1,
            unit: 'unit',
          });
        sum('');
        describe('');
        say(t('Khata likh diya', 'खाता लिख दिया', 'Credit entry saved'));
      } else if (tab === 'customers') {
        await request('post', '/api/customers', { ...base, name: person, mobile });
        setPerson('');
        setMobile('');
        say(t('Grahak jod diya', 'ग्राहक जोड़ दिया', 'Customer added'));
      } else {
        await request('post', '/api/daybook/entry', {
          ...base,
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
      key.current = crypto.randomUUID();
      refresh((v) => v + 1);
    } catch (e) {
      showError(e);
    } finally {
      setBusy(false);
    }
  }
  const total = rows.reduce((s, r) => s + Math.max(0, Math.round(r.balance * 100)), 0);
  const ordered = [...rows].sort(
    (a, b) => (largest ? b.balance - a.balance : b.oldest_due_days - a.oldest_due_days) || b.balance - a.balance,
  );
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
      <div className="flex items-center gap-2 flex-wrap">
        <strong className="mr-auto text-xl">
          {t('Kul udhaar', 'कुल उधार', 'Outstanding dues')} {rupees(total / 100)}
        </strong>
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
      </div>
      {error && <Notice kind="error">{error}</Notice>}
      {message && <Notice kind="good">{message}</Notice>}
      <form
        ref={form}
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <fieldset disabled={busy}>
          {tab === 'khata' ? (
            <div className="grid gap-4 md:grid-cols-[minmax(240px,1fr)_2fr]">
              <Card title={t('Baaki hisaab', 'बाकी हिसाब', 'Open balances')}>
                <Select
                  label={t('Pehle dikhayein', 'पहले दिखाएँ', 'Sort by')}
                  value={String(largest)}
                  onChange={(e) => sort(e.target.value === 'true')}
                >
                  <option value="false">{t('Sabse purana', 'सबसे पुराना', 'Oldest first')}</option>
                  <option value="true">{t('Sabse bada', 'सबसे बड़ा', 'Largest first')}</option>
                </Select>
                <div className="max-h-96 overflow-auto">
                  {ordered.map((r) => (
                    <Button key={r.customer} className="mt-2 w-full justify-between" onClick={() => choose(r.customer)}>
                      <span className="break-all text-left">
                        {r.customer}
                        <br />
                        {r.oldest_due_days} {t('din', 'दिन', r.oldest_due_days === 1 ? 'day' : 'days')}
                      </span>
                      {rupees(r.balance)}
                    </Button>
                  ))}
                </div>
              </Card>
              <div className="space-y-3">
                <Card data-sarthi-id="form.khata_add" title={customer || t('Nayi entry', 'नई एंट्री', 'New entry')}>
                  <div className="grid grid-cols-2 gap-3">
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
                    <Button tone="primary" type="submit" data-testid="khata-submit-btn">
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
                        <div key={e.id} className="flex justify-between gap-2 border-t py-2">
                          <span>
                            {new Date(e.created_at * 1000).toLocaleDateString(localeFor(uiLang))} · {e.invoice_no || e.item}
                          </span>
                          <span>
                            {e.action === 'payment_credit' ? '−' : '+'}
                            {rupees(e.amount)}
                          </span>
                          <strong>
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
              {book?.entries.map((e) => (
                <p key={e.id} className="border-b py-2">
                  {e.direction === 'in' ? '+' : '−'}
                  {rupees(e.amount)} · {e.mode} · {e.note || e.category}
                </p>
              ))}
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
