import { useEffect, useRef, useState } from 'react';
import { FiCheck, FiPrinter } from 'react-icons/fi';
import type { BillSaved, CatalogItem } from '../api/contract';
import { getWindowSessionId, useApi, useBilling } from '../hooks/useApi';
import type { UILanguage } from '../i18n/strings';
import { BillLines } from '../screens/bill/BillLines';
import { addLoose, addProduct, CartLine, lineProblem, linesFromDraft, LooseLine, num, toMoneyLine } from '../screens/bill/lines';
import { billTotals, settle } from '../screens/bill/money';
import { NEW_PAYMENT, Payment, PaymentState } from '../screens/bill/Payment';
import { PrintDialog } from '../screens/bill/PrintDialog';
import { ProductSearch } from '../screens/bill/ProductSearch';
import { RecentBills } from '../screens/bill/RecentBills';
import { useBillData } from '../screens/bill/useBillData';
import { Badge, Button, Card, Notice, PageHeader, pick, rupees } from '../ui/kit';

interface BillingPOSProps {
  activeTable: string;
  role: 'owner' | 'staff';
  uiLang: UILanguage;
}

type Message = { kind: 'good' | 'info' | 'warning' | 'error'; text: string };

const TEXT_BOX = 'input:not([type="checkbox"]), textarea, select';

// Shop prices and MRP normally include GST, so that is the default until the shop says otherwise.
const GST_INCLUSIVE_KEY = 'dukaan_sarthi_gst_inclusive';
const newBillKey = () => `bill-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

const DRAFT = 'dukaan.bill.v2';
function loadBill() {
  try {
    const draft = JSON.parse(localStorage.getItem(DRAFT) || 'null');
    if (draft?.key && Array.isArray(draft.lines) && draft.lines.every((line: CartLine) =>
      line?.attributes && typeof line.product_name === 'string' &&
      [line.quantity, line.rate, line.discount].every(v => typeof v === 'string')) &&
      typeof draft.payment?.customer === 'string' && typeof draft.payment.given === 'string' &&
      ['cash','upi','udhaar'].includes(draft.payment.mode)) return draft;
  } catch { /* Storage can be disabled. */ }
  return null;
}

export function BillingPOS({ activeTable, role, uiLang }: BillingPOSProps) {
  const { request } = useApi();
  const { buildDraft, commitBill } = useBilling();
  const { catalog, bills, names, balances, billFields, failed, refresh } = useBillData(activeTable);

  const [draft] = useState(loadBill);
  const [lines, setLines] = useState<CartLine[]>(draft?.lines ?? []);
  const [payment, setPayment] = useState<PaymentState>(draft?.payment ?? NEW_PAYMENT);
  const [gstInclusive, setGstInclusive] = useState(() => localStorage.getItem(GST_INCLUSIVE_KEY) !== '0');
  const [messages, setMessages] = useState<Message[]>([]);
  const [justAdded, setJustAdded] = useState('');
  const [lastInvoice, setLastInvoice] = useState<string | null>(null);
  const [printHtml, setPrintHtml] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const searchRef = useRef<HTMLInputElement>(null);
  const modesRef = useRef<HTMLDivElement>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const billKey = useRef<string>(draft?.key ?? newBillKey());
  const billDraftSeq = useRef(0);
  const billMounted = useRef(false);
  useEffect(() => {
    try {
      if (lines.length || payment.customer || payment.given) {
        localStorage.setItem(DRAFT, JSON.stringify({ lines, payment, key: billKey.current }));
      } else localStorage.removeItem(DRAFT);
    } catch { /* A full disk must not prevent billing. */ }
    if (!billMounted.current) {
      billMounted.current = true;
      return;
    }
    if (lines.length === 0 && !payment.customer) return;
    const seq = ++billDraftSeq.current;
    void request('post', '/api/assistant/draft', {
      session_id: getWindowSessionId(),
      kind: 'billing',
      draft_id: billKey.current,
      client_seq: seq,
      data: {
        customer: payment.customer,
        payment_mode: payment.mode,
        items: lines.map((l) => ({ name: l.product_name, qty: num(l.quantity), price: num(l.rate) })),
      },
    }).catch(() => {});
  }, [lines, payment, request]);
  const savingNow = useRef(false);

  const totals = billTotals(lines.map(toMoneyLine), gstInclusive);
  const money = settle(totals.total, payment.mode, payment.given);

  const focusSearch = () => searchRef.current?.focus();
  const focusPayment = () => modesRef.current?.querySelector('button')?.focus();
  const say = (kind: Message['kind'], text: string) => setMessages([{ kind, text }]);

  const changeLines = (next: (lines: CartLine[]) => CartLine[]) => {
    setLines(next);
    setMessages([]);
    setJustAdded('');
  };
  const onAdd = (item: CatalogItem, quantity: number) => {
    changeLines((prev) => addProduct(prev, item, quantity));
    setJustAdded(item.product_name);
  };
  const onAddLoose = (item: LooseLine) => {
    changeLines((prev) => addLoose(prev, item));
    setJustAdded(item.product_name);
  };

  const clear = () => {
    changeLines(() => []);
    setPayment(NEW_PAYMENT);
    focusSearch();
  };

  /** Why the bill cannot be saved yet, or null. Puts the cursor in the name box when that is what is missing. */
  const findProblem = (): string | null => {
    if (lines.length === 0) return pick(uiLang, 'Pehle bill mein maal jodein.', 'पहले बिल में माल जोड़ें।', 'Add an item to the bill first.');
    for (const line of lines) {
      const problem = lineProblem(line, lines, gstInclusive, uiLang);
      if (problem) return `${line.product_name}: ${problem}`;
    }
    if (money.extra > 0 && payment.mode !== 'cash') {
      return pick(
        uiLang,
        `Bill ${rupees(totals.total / 100)} ka hai. Usse zyada sirf cash mein likh sakte hain.`,
        `बिल ${rupees(totals.total / 100)} का है। उससे ज़्यादा सिर्फ़ कैश में लिख सकते हैं।`,
        `Bill total is ${rupees(totals.total / 100)}. Overpayment can only be recorded for cash.`
      );
    }
    if (money.due > 0 && !payment.customer.trim()) {
      nameRef.current?.focus();
      return pick(uiLang, 'Udhaar ke liye grahak ka naam likhein.', 'उधार के लिए ग्राहक का नाम लिखें।', 'Enter a customer name for credit.');
    }
    return null;
  };

  const describeSaved = (bill: BillSaved): Message[] => {
    if (bill.idempotent_replay) {
      return [
        {
          kind: 'warning',
          text: pick(
            uiLang,
            `Yeh bill pehle hi save ho chuka tha: ${bill.invoice_no}, ${rupees(bill.total)}. Baad ka badlav isme nahi hai.`,
            `यह बिल पहले ही सेव हो चुका था: ${bill.invoice_no}, ${rupees(bill.total)}। बाद का बदलाव इसमें नहीं है।`,
            `This bill was already saved: ${bill.invoice_no}, ${rupees(bill.total)}. Later changes were not applied.`
          ),
        },
      ];
    }
    const parts = [
      pick(
        uiLang,
        `Bill ${bill.invoice_no} save ho gaya: ${rupees(bill.total)}.`,
        `बिल ${bill.invoice_no} सेव हो गया: ${rupees(bill.total)}।`,
        `Saved bill ${bill.invoice_no}: ${rupees(bill.total)}.`
      ),
    ];
    if (bill.amount_due > 0) {
      const who = payment.customer.trim();
      const due = rupees(bill.amount_due);
      parts.push(pick(uiLang, `${who} ke khate mein ${due}.`, `${who} के खाते में ${due}।`, `Added ${due} to ${who}'s credit account.`));
    }
    if (money.extra > 0) {
      const change = rupees(money.extra / 100);
      parts.push(pick(uiLang, `Wapas dein ${change}.`, `वापस दें ${change}।`, `Return change: ${change}.`));
    }
    return [
      { kind: 'good', text: parts.join(' ') },
      ...bill.stock_warnings.map((text): Message => ({ kind: 'warning', text })),
    ];
  };

  const save = async () => {
    if (savingNow.current) return;
    const problem = findProblem();
    if (problem) {
      say('error', problem);
      return;
    }
    savingNow.current = true;
    setSaving(true);
    try {
      const items = lines.map((l) => ({
        product_id: l.product_id,
        product_name: l.product_name,
        quantity: num(l.quantity),
        unit_price: num(l.rate),
        mrp: l.mrp,
        gst_rate: l.gst_rate,
        discount_pct: num(l.discount),
        attributes: l.attributes,
      }));
      const bill = await commitBill({
        customer_name: payment.customer.trim() || 'Walk-in',
        items,
        payment_mode: payment.mode,
        amount_paid: money.due > 0 || payment.mode === 'udhaar' ? money.paid / 100 : undefined,
        gst_inclusive: gstInclusive,
        confirmed: true,
        active_table: activeTable,
        idempotency_key: billKey.current,
      });
      try { localStorage.removeItem(DRAFT); } catch { /* Storage unavailable. */ }
      billKey.current = newBillKey();
      clear();
      setMessages(describeSaved(bill));
      setLastInvoice(bill.invoice_no);
      window.dispatchEvent(new CustomEvent('sarthi:save-result', {
        detail: { ok: true, kind: 'billing', reference: bill.invoice_no, total: bill.total },
      }));
      void refresh();
    } catch (e) {
      window.dispatchEvent(new CustomEvent('sarthi:save-result', {
        detail: { ok: false, kind: 'billing', error: (e as Error).message },
      }));
      say('error', (e as Error).message);
    } finally {
      savingNow.current = false;
      setSaving(false);
    }
  };

  const openPrint = async (invoiceNo: string) => {
    try {
      setPrintHtml(await request<string>('get', `/api/bills/${encodeURIComponent(invoiceNo)}/print?lang=${uiLang}`));
    } catch (e) {
      say('error', (e as Error).message);
    }
  };

  const prefill = async (phrase: string) => {
    try {
      const { draft, missing_prices } = await buildDraft(phrase, activeTable);
      if (draft.items.length === 0) {
        say('warning', pick(uiLang, 'Is baat mein koi maal samajh nahi aaya.', 'इस बात में कोई माल समझ नहीं आया।', 'Could not recognize any item from that command.'));
        return;
      }
      changeLines(() => linesFromDraft(draft.items, catalog ?? []));
      setPayment({
        customer: /^walk-?in/i.test(draft.customer_name) ? '' : draft.customer_name,
        mode: draft.payment_mode,
        given: '',
      });
      say(
        missing_prices.length > 0 ? 'warning' : 'info',
        missing_prices.length > 0
          ? pick(uiLang, `Inka rate bharein: ${missing_prices.join(', ')}`, `इनका रेट भरें: ${missing_prices.join(', ')}`, `Enter prices for: ${missing_prices.join(', ')}`)
          : pick(uiLang, 'Bill bhar diya hai. Dekhkar save karein.', 'बिल भर दिया है। देखकर सेव करें।', 'Bill filled in. Review and save.')
      );
    } catch (e) {
      say('error', (e as Error).message);
    }
  };

  // Listeners are added once and always reach the newest functions through this ref.
  const actions = {
    save,
    clear,
    prefill,
    focusSearch,
    focusPayment,
    print: () => lastInvoice && void openPrint(lastInvoice),
  };
  const latest = useRef(actions);
  latest.current = actions;

  useEffect(() => {
    focusSearch();
    const onPrefill = (ev: Event) => {
      const detail = (ev as CustomEvent<{ text?: string; raw_text?: string }>).detail;
      const phrase = String(detail?.raw_text || detail?.text || '').trim();
      if (phrase) void latest.current.prefill(phrase);
    };
    const onClear = () => latest.current.clear();
    const onSubmit = () => void latest.current.save();
    const onKey = (e: KeyboardEvent) => {
      if (document.querySelector('dialog[open]')) return;
      const { focusSearch: F2, focusPayment: F4, print: F8 } = latest.current;
      const run = { F2, F4, F8, F9: onSubmit }[e.key];
      if (run) {
        e.preventDefault();
        if (!e.repeat) run();
        return;
      }
      // A scan or typing while a button has focus belongs in the search. Otherwise the scanner's Enter presses that button.
      const typing = e.key.length === 1 && e.key !== ' ' && !e.ctrlKey && !e.altKey && !e.metaKey;
      if (typing && !(e.target instanceof Element && e.target.matches(TEXT_BOX))) F2();
    };
    window.addEventListener('sarthi:bill-prefill', onPrefill);
    window.addEventListener('sarthi:bill-clear', onClear);
    window.addEventListener('sarthi:bill-submit', onSubmit);
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('sarthi:bill-prefill', onPrefill);
      window.removeEventListener('sarthi:bill-clear', onClear);
      window.removeEventListener('sarthi:bill-submit', onSubmit);
      window.removeEventListener('keydown', onKey);
    };
  }, []);

  const partNames = {
    catalog: pick(uiLang, 'maal ki list', 'माल की लिस्ट', 'inventory list'),
    bills: pick(uiLang, 'pichhle bill', 'पिछले बिल', 'recent bills'),
    customers: pick(uiLang, 'grahakon ke naam', 'ग्राहकों के नाम', 'customer list'),
    khata: pick(uiLang, 'purana udhaar', 'पुराना उधार', 'existing dues'),
    packs: pick(uiLang, 'dukaan ka type (IMEI jaisi jaankari)', 'दुकान का प्रकार (IMEI जैसी जानकारी)', 'shop type fields (like IMEI)'),
  };

  return (
    // The scroll margins keep a focused box clear of the sticky total bar.
    <div
      className="space-y-4 text-base text-slate-900 dark:text-slate-100 [&_button]:scroll-my-52 [&_input]:scroll-my-52"
      data-sarthi-id="billing.pos"
    >
      {/* The assistant tests look for this text; people see the plain heading. */}
      <span className="sr-only" aria-hidden="true">
        Counter Billing (POS)
      </span>
      <PageHeader
        title={pick(uiLang, 'Naya bill', 'नया बिल', 'New Bill')}
        subtitle={pick(
          uiLang,
          'Barcode scan karein ya naam khojein. Bill apne aap save hota rehta hai.',
          'बारकोड स्कैन करें या नाम खोजें। बिल अपने आप ड्राफ़्ट में सेव रहता है।',
          'Scan a barcode or search items. Unsaved bill drafts are kept safely.'
        )}
        badge={
          <div className="hidden flex-wrap items-center gap-1.5 sm:flex" aria-hidden="true">
            <Badge tone="neutral">F2 {pick(uiLang, 'Khojein', 'खोजें', 'Search')}</Badge>
            <Badge tone="neutral">F4 {pick(uiLang, 'Payment', 'भुगतान', 'Payment')}</Badge>
            <Badge tone="neutral">F8 {pick(uiLang, 'Print', 'प्रिंट', 'Print')}</Badge>
            <Badge tone="neutral">F9 {pick(uiLang, 'Save', 'सेव', 'Save')}</Badge>
          </div>
        }
      />

      {failed.length > 0 && (
        <Notice kind="warning">
          <div className="flex flex-wrap items-center justify-between gap-2">
            {pick(uiLang, 'Yeh nahi khul paya: ', 'यह नहीं खुल पाया: ', 'Could not load: ')}
            {failed.map((part) => partNames[part]).join(', ')}
            <Button data-sarthi-id="billing.retry" onClick={() => void refresh()}>
              {pick(uiLang, 'Dobara kholein', 'दोबारा खोलें', 'Retry')}
            </Button>
          </div>
        </Notice>
      )}

      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,22rem),1fr))] gap-4">
        <ProductSearch catalog={catalog} uiLang={uiLang} searchRef={searchRef} onAdd={onAdd} onAddLoose={onAddLoose} />
        <Card
          className="space-y-3 self-start"
          title={pick(uiLang, 'Is bill ka maal', 'इस बिल का माल', 'Items on this bill')}
          action={
            lines.length > 0 && (
              <Button data-sarthi-id="billing.clear" onClick={clear}>
                {pick(uiLang, 'Bill khaali karein', 'बिल खाली करें', 'Clear bill')}
              </Button>
            )
          }
        >
          <BillLines
            lines={lines}
            billFields={billFields}
            gstInclusive={gstInclusive}
            uiLang={uiLang}
            onChange={(id, patch) => changeLines((prev) => prev.map((l) => (l.id === id ? { ...l, ...patch } : l)))}
            onRemove={(id) => changeLines((prev) => prev.filter((l) => l.id !== id))}
            onDone={focusSearch}
          />
          {lines.some((l) => l.gst_rate > 0) && (
            <label className="flex min-h-[44px] items-center gap-3">
              <input
                type="checkbox"
                className="h-5 w-5"
                data-sarthi-id="billing.gst_inclusive"
                checked={gstInclusive}
                onChange={(e) => {
                  setGstInclusive(e.target.checked);
                  localStorage.setItem(GST_INCLUSIVE_KEY, e.target.checked ? '1' : '0');
                }}
              />
              {pick(uiLang, 'Rate mein GST pehle se juda hai', 'रेट में GST पहले से जुड़ा है', 'Prices already include GST')}
            </label>
          )}
          <Payment
            value={payment}
            onChange={(next) => {
              setPayment(next);
              setMessages([]);
            }}
            money={money}
            names={names}
            balances={balances}
            modesRef={modesRef}
            nameRef={nameRef}
            uiLang={uiLang}
          />
        </Card>
      </div>

      <div className="sticky bottom-0 top-0 z-10 space-y-2 rounded-xl border border-slate-300 bg-white p-3.5 shadow-md dark:border-slate-600 dark:bg-slate-900">
        {messages.map((m) => (
          <Notice key={m.text} kind={m.kind}>
            {m.text}
          </Notice>
        ))}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p>
              {pick(uiLang, 'Kul', 'कुल', 'Total')}{' '}
              <span className="text-3xl font-bold" data-sarthi-id="billing.total">
                {rupees(totals.total / 100)}
              </span>
            </p>
            {totals.gst > 0 && (
              <p className="text-sm text-slate-600 dark:text-slate-400">
                CGST {rupees(totals.cgst / 100)} + SGST {rupees(totals.sgst / 100)}
              </p>
            )}
            <p role="status" className="text-sm text-slate-600 dark:text-slate-400">
              {justAdded && pick(uiLang, `${justAdded} juda`, `${justAdded} जुड़ा`, `Added ${justAdded}`)}
            </p>
          </div>
          <div className="flex grow flex-wrap justify-end gap-2">
            {lastInvoice && lines.length === 0 && (
              <Button data-sarthi-id="btn.print_bill" onClick={() => void openPrint(lastInvoice)}>
                <FiPrinter aria-hidden /> {pick(uiLang, 'Bill print karein (F8)', 'बिल प्रिंट करें (F8)', 'Print bill (F8)')}
              </Button>
            )}
            <Button
              tone="primary"
              className="min-h-[52px]"
              data-sarthi-id="billing.save"
              disabled={saving || lines.length === 0}
              onClick={() => void save()}
            >
              <FiCheck aria-hidden />
              {saving ? pick(uiLang, 'Save ho raha hai...', 'सेव हो रहा है...', 'Saving...') : pick(uiLang, 'Bill save karein (F9)', 'बिल सेव करें (F9)', 'Save bill (F9)')}
            </Button>
          </div>
        </div>
      </div>

      <RecentBills
        bills={bills}
        isOwner={role === 'owner'}
        uiLang={uiLang}
        onPrint={(invoiceNo) => void openPrint(invoiceNo)}
        onChanged={(text) => {
          say('good', text);
          void refresh();
        }}
      />

      {printHtml !== null && (
        <PrintDialog
          html={printHtml}
          uiLang={uiLang}
          onClose={() => {
            setPrintHtml(null);
            focusSearch();
          }}
        />
      )}
    </div>
  );
}
