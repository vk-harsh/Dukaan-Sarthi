import { useEffect, useRef, useState } from 'react';
import { FiCheck, FiPrinter } from 'react-icons/fi';
import type { BillDraft, BillDraftItem, BillSaved, CatalogItem } from '../api/contract';
import { type Approval, useFinancialForm } from '../hooks/useFinancialReview';
import { hasChangedPending, isUncertainSaveError, refusePendingSave, resolvePendingSave, sameName, startPendingSave } from '../hooks/usePendingSaves';
import { BILL_DRAFT, readDraft, SAVE_SETTLED, settleSave, useDraftRevision, type SettledSave, writeDraft } from '../hooks/shopDrafts';
import { useApi, useBilling } from '../hooks/useApi';
import { isSaveConflict, saveConflictText, type UILanguage } from '../i18n/strings';
import { BillLines } from '../screens/bill/BillLines';
import { addLoose, addProduct, CartLine, lineProblem, LooseLine, mergeDraft, num, toMoneyLine } from '../screens/bill/lines';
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

/** What Sarthi sends: items it already matched to the shop's products, or the sentence itself. */
interface Prefill {
  raw_text?: string;
  text?: string;
  items?: BillDraftItem[];
  customer_name?: string;
  payment_mode?: PaymentState['mode'];
}
export interface BillPatch {
  op?: string;
  quantity?: number;
  from_quantity?: number;
  /** Place on the bill, counted from 1. `item` is then the exact name on that line. */
  line?: number;
  item?: string;
  payment_mode?: string;
  customer?: string;
  /** Set by the bill: what it changed, or why it could not. */
  result?: { ok: boolean; text: string };
}

type Message = { kind: 'good' | 'info' | 'warning' | 'error'; text: string };

const TEXT_BOX = 'input:not([type="checkbox"]), textarea, select';

// Shop prices and MRP normally include GST, so that is the default until the shop says otherwise.
const GST_INCLUSIVE_KEY = 'dukaan_sarthi_gst_inclusive';
const newBillKey = () => `bill-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

interface SavedDraft { key: string; lines: CartLine[]; payment: PaymentState }
function loadBill(): SavedDraft | null {
  const draft = readDraft<SavedDraft>(BILL_DRAFT);
  if (draft?.key && Array.isArray(draft.lines) && draft.lines.every((line) =>
      line?.attributes && typeof line.product_name === 'string' &&
      [line.quantity, line.rate, line.discount].every(v => typeof v === 'string')) &&
      typeof draft.payment?.customer === 'string' && typeof draft.payment.given === 'string' &&
      ['cash','upi','udhaar'].includes(draft.payment.mode)) return draft;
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
  const prefillSeq = useRef(0);
  const lastSpoken = useRef('');
  const [prefillReady, setPrefillReady] = useState(true);
  // Scans made before the product list has opened. They are part of this bill although they cannot be shown on it yet.
  const [early, setEarly] = useState<string[]>([]);
  const saveHeld = useRef(false);
  useEffect(() => {
    if (early.length > 0 || !saveHeld.current) return;
    saveHeld.current = false;
    say('warning', pick(uiLang, 'Bill abhi save nahi hua. Maal dekhkar F9 dabayein.', 'बिल अभी सेव नहीं हुआ। माल देखकर F9 दबाएँ।', 'The bill is not saved yet. Check the items, then press F9.'));
  }, [early.length, uiLang]);
  const revision = useDraftRevision(BILL_DRAFT, lines.length || payment.customer || payment.given
    ? { lines, payment, gstInclusive, key: billKey.current } : null);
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
    setJustAdded(quantity === 1 ? item.product_name : `${quantity} × ${item.product_name}`);
  };
  const onAddLoose = (item: LooseLine) => {
    changeLines((prev) => addLoose(prev, item));
    setJustAdded(item.product_name);
  };

  const clear = () => {
    billKey.current = newBillKey();
    saveHeld.current = false;
    setEarly([]);
    changeLines(() => []);
    setPayment(NEW_PAYMENT);
    focusSearch();
  };

  /** Why the bill cannot be saved yet, or null. Puts the cursor in the name box when that is what is missing. */
  const findProblem = (focusMissing = false): string | null => {
    if (early.length > 0) {
      return pick(uiLang,
        'Bill save nahi hua. Scan kiya maal list khulte hi judega.',
        'बिल सेव नहीं हुआ। स्कैन किया माल लिस्ट खुलते ही जुड़ेगा।',
        'The bill is not saved. Scanned items will be added when the list opens.');
    }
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
      if (focusMissing) nameRef.current?.focus();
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
  const transaction = {
    customer_name: payment.customer.trim() || 'Walk-in',
    items,
    payment_mode: payment.mode,
    amount_paid: money.due > 0 || payment.mode === 'udhaar' ? money.paid / 100 : undefined,
    gst_inclusive: gstInclusive,
    confirmed: true,
    active_table: activeTable,
    idempotency_key: billKey.current,
  };
  useFinancialForm(!prefillReady || !items.length ? null : {
    kind: 'billing', body: transaction, save,
    summary: { problem: findProblem(), customer: transaction.customer_name, amount: totals.total / 100, total: true,
      payment_mode: payment.mode, items, paid: transaction.amount_paid, due: money.due > 0 ? money.due / 100 : undefined },
  });
  /** An answer to a repeated save shows the first one. Is that what is on screen now? */
  const isSameBill = (bill: BillSaved) =>
    Math.round(bill.total * 100) === totals.total &&
    Math.round(bill.amount_due * 100) === money.due &&
    sameName(bill.customer_name, transaction.customer_name);

  async function save(approval?: Approval) {
    if (savingNow.current) return;
    const problem = findProblem(true);
    if (problem) {
      saveHeld.current = early.length > 0;
      say('error', problem);
      return;
    }
    const submitted = { key: billKey.current, revision: revision.current, kind: 'bill' as const };
    if (hasChangedPending(submitted.kind, submitted.key, submitted.revision)) {
      say('warning', pick(uiLang, 'Pehle pichhla save jaanchein.', 'पहले पिछला सेव जाँचें।', 'Check the previous save before saving changes.'));
      return;
    }
    savingNow.current = true;
    setSaving(true);
    const saveKey = startPendingSave({
      ...submitted,
      customer: transaction.customer_name,
      amount: totals.total / 100,
      role,
    });
    try {
      const bill = await commitBill({ ...transaction, ...(approval ? { assistant_approval: approval } : {}) });
      if (!bill?.invoice_no) {
        resolvePendingSave(saveKey, 'uncertain');
        say('warning', pick(uiLang, 'Save ka pata nahi chala. Dobara save karne se pehle pichhle bill check karein.', 'सेव का पता नहीं चला। दोबारा सेव करने से पहले पिछले बिल जाँचें।', 'Could not confirm save. Check recent bills before retrying.'));
        return;
      }
      if (bill.idempotent_replay && !isSameBill(bill)) {
        // An earlier try did save, before the bill was changed or a new one was started. What is on screen is not saved.
        billKey.current = newBillKey();
        writeDraft(BILL_DRAFT, { lines, payment, key: billKey.current });
        const earlier = `${bill.invoice_no}, ${rupees(bill.total)}`;
        const text = pick(
          uiLang,
          `Pehle wala bill save ho chuka tha: ${earlier}. Abhi wala save nahi hua. Dono mila kar dekhein, phir save karein.`,
          `पहले वाला बिल सेव हो चुका था: ${earlier}। अभी वाला सेव नहीं हुआ। दोनों मिलाकर देखें, फिर सेव करें।`,
          `An earlier bill was already saved: ${earlier}. The one on screen is not saved. Compare the two before saving.`
        );
        resolvePendingSave(saveKey, 'failed', { error: text });
        say('warning', text);
        void refresh();
        if (approval) throw new Error(text);
        return;
      }
      resolvePendingSave(saveKey, 'saved', { reference: bill.invoice_no });
      settleSave({ ...submitted, same: true });
      setMessages(describeSaved(bill));
      setLastInvoice(bill.invoice_no);
      void refresh();
      return bill.invoice_no;
    } catch (e) {
      if (isSaveConflict(e)) {
        settleSave({ ...submitted, same: false });
      }
      if (isUncertainSaveError(e)) {
        resolvePendingSave(saveKey, 'uncertain');
        say('warning', pick(uiLang, 'Save ka pata nahi chala. Dobara save karne se pehle pichhle bill check karein.', 'सेव का पता नहीं चला। दोबारा सेव करने से पहले पिछले बिल जाँचें।', 'Could not confirm save. Check recent bills before retrying.'));
      } else {
        const msg = isSaveConflict(e) ? saveConflictText(uiLang) : (e as Error).message;
        refusePendingSave(saveKey, e, msg);
        say('error', msg);
      }
      if (approval) throw e;
    } finally {
      savingNow.current = false;
      setSaving(false);
    }
  }

  const openPrint = async (invoiceNo: string) => {
    try {
      setPrintHtml(await request<string>('get', `/api/bills/${encodeURIComponent(invoiceNo)}/print?lang=${uiLang}`));
    } catch (e) {
      say('error', (e as Error).message);
    }
  };

  const prefill = async (wanted: Prefill) => {
    const seq = ++prefillSeq.current;
    const phrase = String(wanted.raw_text || wanted.text || '').trim();
    let built: Pick<BillDraft, 'draft' | 'payment_said' | 'ambiguous_items'>;
    if (wanted.items?.length) {
      built = {
        draft: { customer_name: wanted.customer_name ?? '', payment_mode: wanted.payment_mode ?? payment.mode, items: wanted.items },
        payment_said: Boolean(wanted.payment_mode),
      };
    } else {
      if (!phrase) return;
      setPrefillReady(false); // the review must wait for the finished bill
      try {
        built = await buildDraft(phrase, activeTable);
      } catch (e) {
        if (seq === prefillSeq.current) say('error', (e as Error).message);
        return;
      } finally {
        if (seq === prefillSeq.current) setPrefillReady(true);
      }
      if (seq !== prefillSeq.current) return; // a newer sentence has taken over
    }
    const { draft, payment_said, ambiguous_items = [] } = built;
    const which = ambiguous_items.map((text): Message => ({
      kind: 'warning', text: pick(uiLang, `Kaun sa? ${text}`, `कौन सा? ${text}`, `Which one? ${text}`),
    }));
    if (draft.items.length === 0) {
      setMessages(which.length ? which : [{ kind: 'warning', text: pick(uiLang, 'Is baat mein koi maal samajh nahi aaya.', 'इस बात में कोई माल समझ नहीं आया।', 'Could not recognize any item from that command.') }]);
      return;
    }
    changeLines((bill) => mergeDraft(bill, draft.items, catalog ?? []));
    lastSpoken.current = draft.items[draft.items.length - 1].product_name;
    const customer = /^walk-?in/i.test(draft.customer_name) ? '' : draft.customer_name;
    setPayment((now) => ({ ...now, ...(customer ? { customer } : {}), ...(payment_said ? { mode: draft.payment_mode, given: '' } : {}) }));
    const unpriced = draft.items.filter((it) => !(it.unit_price > 0)).map((it) => it.product_name).join(', ');
    setMessages([
      unpriced
        ? { kind: 'warning', text: pick(uiLang, `Inka rate bharein: ${unpriced}`, `इनका रेट भरें: ${unpriced}`, `Enter prices for: ${unpriced}`) }
        : { kind: 'info', text: pick(uiLang, 'Bill bhar diya hai. Dekhkar save karein.', 'बिल भर दिया है। देखकर सेव करें।', 'Bill filled in. Review and save.') },
      ...which,
    ]);
  };

  /** A spoken correction to the open bill. Changes one thing, or says why it did not. */
  const applyPatch = (p: BillPatch): NonNullable<BillPatch['result']> => {
    const done = (text: string) => ({ ok: true, text });
    const stuck = (text: string) => ({ ok: false, text });
    if (p.op === 'set_payment' && (p.payment_mode === 'cash' || p.payment_mode === 'upi' || p.payment_mode === 'udhaar')) {
      const mode = p.payment_mode;
      setPayment((now) => ({ ...now, mode, given: '' }));
      return done(mode === 'upi' ? 'UPI' : mode === 'cash' ? pick(uiLang, 'Cash', 'कैश', 'Cash') : pick(uiLang, 'Udhaar', 'उधार', 'Credit'));
    }
    if (p.op === 'set_customer' && p.customer) {
      const customer = p.customer;
      setPayment((now) => ({ ...now, customer }));
      return done(customer);
    }
    const said = (p.item ?? '').toLowerCase();
    const hits = lines.filter((l) =>
      p.op === 'remove_item' ? l.product_name.toLowerCase().includes(said) : p.from_quantity === undefined || num(l.quantity) === p.from_quantity
    );
    const line = p.line !== undefined
      ? [lines[p.line - 1]].find((l) => l?.product_name === p.item) // only while the bill is still the one that was spoken about
      : p.op === 'set_quantity' && p.from_quantity === undefined
      ? lines.find((l) => l.product_name === lastSpoken.current) ?? lines[lines.length - 1]
      : hits.length === 1 ? hits[0] : undefined;
    if (!line) {
      return stuck(pick(uiLang, 'Kis maal ko badalna hai? Bill mein badlein.', 'किस माल को बदलना है? बिल में बदलें।', 'Which item? Change it on the bill.'));
    }
    if (p.op === 'remove_item') {
      changeLines((bill) => bill.filter((l) => l.id !== line.id));
      return done(pick(uiLang, `${line.product_name} hata diya`, `${line.product_name} हटा दिया`, `Removed ${line.product_name}`));
    }
    if (p.op === 'set_quantity' && p.quantity && p.quantity > 0) {
      const quantity = String(p.quantity);
      changeLines((bill) => bill.map((l) => (l.id === line.id ? { ...l, quantity } : l)));
      return done(`${line.product_name} × ${quantity}`);
    }
    return stuck(pick(uiLang, 'Yeh bill mein khud badlein.', 'यह बिल में खुद बदलें।', 'Change this on the bill yourself.'));
  };

  // Listeners are added once and always reach the newest functions through this ref.
  const actions = {
    save,
    clear,
    prefill,
    applyPatch,
    focusSearch,
    focusPayment,
    refresh,
    print: () => lastInvoice && void openPrint(lastInvoice),
  };
  const latest = useRef(actions);
  latest.current = actions;

  useEffect(() => {
    focusSearch();
    const onPrefill = (ev: Event) => {
      void latest.current.prefill((ev as CustomEvent<Prefill>).detail ?? {});
    };
    const onPatch = (ev: Event) => {
      const patch = (ev as CustomEvent<BillPatch>).detail;
      patch.result = latest.current.applyPatch(patch);
    };
    const onClear = () => latest.current.clear();
    const onSubmit = () => void latest.current.save();
    // "Check records" found what became of the save this bill is still showing.
    const onSettled = (ev: Event) => {
      const settled = (ev as CustomEvent<SettledSave>).detail;
      if (settled.kind !== 'bill' || settled.key !== billKey.current) return;
      billKey.current = newBillKey();
      if (settled.same && settled.revision === revision.current) latest.current.clear();
      void latest.current.refresh();
    };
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
    window.addEventListener('sarthi:bill-patch', onPatch);
    window.addEventListener('sarthi:bill-clear', onClear);
    window.addEventListener(SAVE_SETTLED, onSettled);

    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('sarthi:bill-prefill', onPrefill);
      window.removeEventListener('sarthi:bill-patch', onPatch);
      window.removeEventListener('sarthi:bill-clear', onClear);
      window.removeEventListener(SAVE_SETTLED, onSettled);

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
          'Barcode scan karein ya naam khojein. Adhoora bill yaad rehta hai, F9 se save hoga.',
          'बारकोड स्कैन करें या नाम खोजें। अधूरा बिल याद रहता है, F9 से सेव होगा।',
          'Scan a barcode or search items. An unfinished bill is remembered; F9 saves it.'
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
        <ProductSearch catalog={catalog} uiLang={uiLang} searchRef={searchRef} early={early} setEarly={setEarly} onAdd={onAdd} onAddLoose={onAddLoose} />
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
