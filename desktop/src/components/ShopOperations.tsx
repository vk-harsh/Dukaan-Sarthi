import React, { useEffect, useRef, useState } from 'react';
import { FiBookOpen, FiCommand, FiPrinter, FiShoppingBag, FiUserPlus } from 'react-icons/fi';
import { useApi } from '../hooks/useApi';

type ShopTab = 'billing' | 'customers' | 'daybook' | 'khata';

export const ShopOperations: React.FC<{ activeTable?: string; submissionMode?: boolean; onNavigateScreen?: (s: string) => void }> = ({
  activeTable,
  submissionMode = true,
  onNavigateScreen,
}) => {
  const { request } = useApi();
  const [tab, setTab] = useState<ShopTab>('khata');
  const [fontScale, setFontScale] = useState<'normal' | 'large'>('normal');
  const [quickCmd, setQuickCmd] = useState('');
  const [cmdResult, setCmdResult] = useState<string | null>(null);
  const cmdInputRef = useRef<HTMLInputElement | null>(null);

  // Billing state
  const [billText, setBillText] = useState('Sharma ji ke liye 2 kilo chini, bill banao');
  const [billCust, setBillCust] = useState('Walk-in Customer');
  const [billItems, setBillItems] = useState<Array<{ product_name: string; quantity: number; unit_price: number; gst_rate: number }>>([
    { product_name: 'Madhur Sugar 1kg', quantity: 2, unit_price: 45, gst_rate: 5 },
  ]);
  const [lastInvoice, setLastInvoice] = useState<string | null>(null);
  const [printHtml, setPrintHtml] = useState<string | null>(null);
  const [printLayout, setPrintLayout] = useState<'58mm' | '80mm' | 'a4'>(submissionMode ? 'a4' : '80mm');

  // Customers state
  const [custText, setCustText] = useState('');
  const [custName, setCustName] = useState('');
  const [custMobile, setCustMobile] = useState('');
  const [customers, setCustomers] = useState<Array<{ id: number; name: string; mobile: string; credit_limit: number }>>([]);

  // Daybook state
  const [dayDir, setDayDir] = useState<'in' | 'out'>('out');
  const [dayAmt, setDayAmt] = useState('100');
  const [dayCat, setDayCat] = useState('expense');
  const [dayNote, setDayNote] = useState('');
  const [daySummary, setDaySummary] = useState<{
    opening: number;
    total_in: number;
    total_out: number;
    closing: number;
    closing_formatted: string;
    is_closed: boolean;
    entries: Array<{ id: number; direction: string; amount: number; mode: string; category: string; note: string }>;
  } | null>(null);

  // Khata / Udhaar state (for form.khata_add)
  const [khataCust, setKhataCust] = useState('');
  const [khataItem, setKhataItem] = useState('Udhaar / General');
  const [khataQty] = useState('1');
  const [khataAmt, setKhataAmt] = useState('');
  const [khataAction, setKhataAction] = useState<'udhaar_debit' | 'payment_credit'>('udhaar_debit');
  const [khataEntries, setKhataEntries] = useState<Array<{ id: number; customer: string; item: string; amount: number; action: string; timestamp?: string }>>([]);

  const [status, setStatus] = useState<string | null>(null);

  const loadShopData = async () => {
    try {
      const [cRes, dRes, kRes] = await Promise.all([
        request<{ customers: typeof customers }>('get', '/api/customers'),
        request<typeof daySummary>('get', '/api/daybook/summary'),
        request<{ entries: typeof khataEntries }>('get', '/api/khata/entries'),
      ]);
      setCustomers(cRes.customers || []);
      setDaySummary(dRes);
      setKhataEntries(kRes.entries || []);
    } catch {
      // ignore initial offline race
    }
  };

  useEffect(() => {
    void loadShopData();
  }, []);

  // Global keyboard shortcuts (F1)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        cmdInputRef.current?.focus();
      } else if (e.altKey && e.key === '1') {
        e.preventDefault();
        if (onNavigateScreen) onNavigateScreen('billing');
        else setTab('billing');
      } else if (e.altKey && e.key === '2') {
        e.preventDefault();
        setTab('customers');
      } else if (e.altKey && e.key === '3') {
        e.preventDefault();
        setTab('daybook');
      } else if (e.altKey && e.key === '4') {
        e.preventDefault();
        setTab('khata');
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // Sarthi Hands-Free DOM Action Events (tab switch, prefill, confirmed commit)
  useEffect(() => {
    const onTab = (ev: Event) => {
      const detail = (ev as CustomEvent<Record<string, unknown>>).detail || {};
      const t = String(detail.tab || '');
      if (t === 'billing' || t === 'customers' || t === 'daybook' || t === 'khata') {
        setTab(t);
      }
      if (t === 'billing' && typeof detail.raw_text === 'string') {
        setBillText(detail.raw_text);
      } else if (t === 'customers') {
        if (typeof detail.customer === 'string') setCustName(detail.customer);
        if (typeof detail.mobile === 'string') setCustMobile(detail.mobile);
      } else if (t === 'daybook') {
        if (detail.direction === 'in' || detail.direction === 'out') setDayDir(detail.direction);
        if (typeof detail.amount === 'number' && detail.amount > 0) setDayAmt(String(detail.amount));
        if (typeof detail.note === 'string') setDayNote(detail.note);
      }
    };
    const onKhataPrefill = (ev: Event) => {
      const d = (ev as CustomEvent<Record<string, unknown>>).detail || {};
      setTab('khata');
      if (typeof d.customer === 'string') setKhataCust(d.customer);
      if (typeof d.amount === 'number' && d.amount > 0) setKhataAmt(String(d.amount));
      else if (typeof d.amount === 'string') setKhataAmt(d.amount);
      if (d.entry_type === 'credit' || d.entry_type === 'payment_credit' || d.entry_type === 'udhaar_credit') setKhataAction('payment_credit');
      else setKhataAction('udhaar_debit');
      if (typeof d.note === 'string') setKhataItem(d.note.trim().slice(0, 80));
      setStatus('Khata form pre-filled! Koi change ho toh bolein, ya "Confirm kar do" / [Enter] bolein.');
    };
    const onKhataPatch = (ev: Event) => {
      const d = (ev as CustomEvent<Record<string, unknown>>).detail || {};
      setTab('khata');
      const changed: string[] = [];
      if (typeof d.customer === 'string' && d.customer.trim()) {
        setKhataCust(d.customer.trim());
        changed.push(`Naam: ${d.customer.trim()}`);
      }
      if (typeof d.amount === 'number' && d.amount > 0) {
        setKhataAmt(String(d.amount));
        changed.push(`Amount: ₹${d.amount}`);
      }
      if (d.entry_type === 'credit' || d.entry_type === 'payment_credit' || d.entry_type === 'udhaar_credit') {
        setKhataAction('payment_credit');
        changed.push('Type: Jama / Credit (Lena)');
      } else if (d.entry_type === 'debit' || d.entry_type === 'udhaar_debit') {
        setKhataAction('udhaar_debit');
        changed.push('Type: Udhaar / Debit (Dena)');
      }
      if (typeof d.note === 'string' && d.note.trim()) {
        setKhataItem(d.note.trim().slice(0, 80));
        changed.push(`Description: ${d.note.trim()}`);
      }
      if (typeof d.replace_from === 'string' && typeof d.replace_to === 'string' && d.replace_from.trim()) {
        const fromL = d.replace_from.trim().toLowerCase();
        const toVal = d.replace_to.trim();
        const curCust = khataCust.trim();
        if (curCust && (curCust.toLowerCase().includes(fromL) || curCust.toLowerCase().slice(0, 3) === fromL.slice(0, 3))) {
          setKhataCust(toVal);
          changed.push(`Naam: ${curCust} -> ${toVal}`);
        } else if (khataItem.toLowerCase().includes(fromL)) {
          setKhataItem((prev) => prev.replace(new RegExp(fromL.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'i'), toVal));
          changed.push(`Description: ${toVal}`);
        } else if (!curCust) {
          setKhataCust(toVal);
          changed.push(`Naam: ${toVal}`);
        }
      }
      if (changed.length > 0) {
        setStatus(`Draft updated (${changed.join(' · ')}) — Save ke liye "Confirm kar do" ya [Enter] bolein.`);
      }
    };
    const onKhataSubmit = async (ev: Event) => {
      const d = (ev as CustomEvent<Record<string, unknown>>).detail || {};
      const cust = String(d.customer ?? khataCust).trim();
      const amtNum = Number(d.amount ?? khataAmt);
      const act = (d.entry_type === 'credit' || d.entry_type === 'payment_credit' || d.entry_type === 'udhaar_credit' || khataAction === 'payment_credit')
        ? 'payment_credit'
        : 'udhaar_debit';
      const rawNote = String(d.note ?? khataItem ?? '').trim();
      const itemText = (rawNote || 'General Udhaar').slice(0, 80);
      if (!cust || !Number.isFinite(amtNum) || amtNum <= 0) {
        setStatus('Customer name aur valid amount bharein.');
        return;
      }
      try {
        await request('post', '/api/khata/commit', {
          customer: cust,
          item: itemText,
          quantity: Number(khataQty) || 1,
          unit: 'unit',
          action: act,
          amount: amtNum,
          confirmed: true,
          idempotency_key: `khata-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        });
        setStatus(`Khata saved (SQLite WAL): ${cust} — ₹${amtNum} (${act})`);
        setKhataCust('');
        setKhataAmt('');
        setKhataItem('');
        await loadShopData();
      } catch (err) {
        setStatus(err instanceof Error ? err.message : 'Khata save error');
      }
    };
    window.addEventListener('sarthi:shop-tab', onTab);
    window.addEventListener('sarthi:khata-prefill', onKhataPrefill);
    window.addEventListener('sarthi:khata-patch', onKhataPatch);
    window.addEventListener('sarthi:khata-submit', onKhataSubmit);
    return () => {
      window.removeEventListener('sarthi:shop-tab', onTab);
      window.removeEventListener('sarthi:khata-prefill', onKhataPrefill);
      window.removeEventListener('sarthi:khata-patch', onKhataPatch);
      window.removeEventListener('sarthi:khata-submit', onKhataSubmit);
    };
  }, [khataCust, khataAmt, khataAction, khataItem, khataQty]);

  const runQuickCommand = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!quickCmd.trim()) return;
    try {
      const r = await request<{ intent_type: string; sub_intent: string; target_screen?: string; message?: string }>(
        'post',
        '/api/intent/route',
        { text: quickCmd }
      );
      setCmdResult(`${r.intent_type} (${r.sub_intent})${r.message ? ` — ${r.message}` : ''}`);
      if (r.sub_intent === 'switch_screen' && r.target_screen) {
        if (r.target_screen === 'billing' || r.target_screen === 'customers' || r.target_screen === 'daybook') {
          setTab(r.target_screen);
        } else {
          onNavigateScreen?.(r.target_screen);
        }
      } else if (r.sub_intent === 'write_bill') {
        setBillText(quickCmd);
        setTab('billing');
      } else if (r.sub_intent === 'write_customer') {
        setCustText(quickCmd);
        setTab('customers');
      } else if (r.sub_intent === 'write_daybook') {
        setTab('daybook');
      }
    } catch (err) {
      setCmdResult(err instanceof Error ? err.message : 'Command error');
    }
  };

  const handleSaveBill = async () => {
    try {
      const res = await request<{ invoice_no: string; total_formatted: string }>('post', '/api/bills/commit', {
        customer_name: billCust,
        items: billItems,
        payment_mode: 'cash',
        confirmed: true,
        active_table: activeTable,
      });
      setLastInvoice(res.invoice_no);
      setStatus(`Bill saved: ${res.invoice_no} (${res.total_formatted})`);
      await loadShopData();
    } catch (err) {
      setStatus(err instanceof Error ? err.message : 'Bill error');
    }
  };

  const handlePrintPreview = async () => {
    if (!lastInvoice) return;
    const resp = await request<string>('get', `/api/bills/${encodeURIComponent(lastInvoice)}/print?layout=${printLayout}`);
    setPrintHtml(resp);
  };

  const handleSaveCustomer = async () => {
    try {
      await request('post', '/api/customers', { name: custName, mobile: custMobile, confirmed: true });
      setCustName('');
      setCustMobile('');
      setStatus('Customer saved cleanly.');
      await loadShopData();
    } catch (err) {
      setStatus(err instanceof Error ? err.message : 'Customer save error');
    }
  };

  const handleAddDaybook = async () => {
    try {
      await request('post', '/api/daybook/entry', {
        direction: dayDir,
        amount: Number(dayAmt),
        mode: 'cash',
        category: dayCat,
        note: dayNote,
        confirmed: true,
      });
      setDayNote('');
      setStatus('Daybook entry added.');
      await loadShopData();
    } catch (err) {
      setStatus(err instanceof Error ? err.message : 'Daybook error');
    }
  };

  const handleCommitKhata = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const amtNum = Number(khataAmt);
    if (!khataCust.trim() || !Number.isFinite(amtNum) || amtNum <= 0) {
      setStatus('Customer name aur sahi amount (₹ > 0) bharein.');
      return;
    }
    try {
      await request('post', '/api/khata/commit', {
        customer: khataCust.trim(),
        item: khataItem.trim() || 'Udhaar / General',
        quantity: Number(khataQty) || 1,
        unit: 'unit',
        action: khataAction,
        amount: amtNum,
        confirmed: true,
        idempotency_key: `khata-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      });
      setStatus(`Khata entry saved: ${khataCust.trim()} ₹${amtNum}`);
      setKhataCust('');
      setKhataAmt('');
      await loadShopData();
    } catch (err) {
      setStatus(err instanceof Error ? err.message : 'Khata save error');
    }
  };

  return (
    <div className={`space-y-4 ${fontScale === 'large' ? 'text-base' : 'text-sm'}`}>
      {/* Quick Command Bar (F1 Keyboard-First) */}
      <form onSubmit={runQuickCommand} className="glass-card flex flex-wrap items-center gap-2 rounded-2xl p-3">
        <FiCommand className="h-4 w-4 text-blue-600" />
        <input
          ref={cmdInputRef}
          value={quickCmd}
          onChange={(e) => setQuickCmd(e.target.value)}
          placeholder="Quick Command (Ctrl+K): e.g. 'Sharma ji ke liye 2 chini bill banao', 'daybook kholo'..."
          className="input-field flex-1 focus-visible:ring-2 focus-visible:ring-blue-600"
          aria-label="Quick command bar"
        />
        <button type="submit" className="btn-primary px-4 py-2 text-xs focus-visible:ring-2 focus-visible:ring-blue-600">
          Go
        </button>
        <button
          type="button"
          onClick={() => setFontScale((f) => (f === 'normal' ? 'large' : 'normal'))}
          className="btn-secondary px-3 py-2 text-xs focus-visible:ring-2 focus-visible:ring-blue-600"
        >
          Font: {fontScale === 'normal' ? 'Normal' : 'Bada'}
        </button>
      </form>

      {cmdResult && <div className="rounded-xl bg-blue-50 px-3 py-2 text-xs text-blue-800 dark:bg-blue-950/40 dark:text-blue-200">{cmdResult}</div>}
      {status && <div className="rounded-xl bg-emerald-50 px-3 py-2 text-xs text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200">{status}</div>}

      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={() => setTab('khata')} className={tab === 'khata' ? 'btn-primary text-xs' : 'btn-secondary text-xs'}>
          <FiBookOpen className="mr-1 inline" /> Khata / Udhaar (Alt+4)
        </button>
        <button type="button" onClick={() => setTab('customers')} className={tab === 'customers' ? 'btn-primary text-xs' : 'btn-secondary text-xs'}>
          <FiUserPlus className="mr-1 inline" /> Customers (Alt+2)
        </button>
        <button type="button" onClick={() => setTab('daybook')} className={tab === 'daybook' ? 'btn-primary text-xs' : 'btn-secondary text-xs'}>
          <FiBookOpen className="mr-1 inline" /> Daybook (Alt+3)
        </button>
        {onNavigateScreen && (
          <button type="button" onClick={() => onNavigateScreen('billing')} className="btn-secondary text-xs">
            <FiShoppingBag className="mr-1 inline" /> Open Billing POS (Alt+1)
          </button>
        )}
      </div>

      {tab === 'billing' && (
        <section className="glass-card space-y-3 rounded-2xl p-5">
          <h3 className="font-bold">Keyboard-First POS Billing (F4)</h3>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <div>
              <label className="input-label">Customer Name</label>
              <input value={billCust} onChange={(e) => setBillCust(e.target.value)} className="input-field" />
            </div>
            <div>
              <label className="input-label">Voice/Text Draft Helper</label>
              <div className="flex gap-2">
                <input value={billText} onChange={(e) => setBillText(e.target.value)} className="input-field flex-1" />
                <button
                  type="button"
                  onClick={async () => {
                    const d = await request<{ draft: { customer_name: string; items: typeof billItems } }>('post', '/api/bills/draft', { text: billText, active_table: activeTable });
                    if (d.draft.customer_name) setBillCust(d.draft.customer_name);
                    if (d.draft.items.length > 0) setBillItems(d.draft.items);
                  }}
                  className="btn-secondary text-xs"
                >
                  Parse Draft
                </button>
              </div>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 pt-2">
            <button type="button" onClick={handleSaveBill} className="btn-primary px-4 py-2 text-xs">
              Confirm & Save Bill
            </button>
            {lastInvoice && (
              <>
                <select value={submissionMode ? 'a4' : printLayout} onChange={(e) => setPrintLayout(e.target.value as '58mm' | '80mm' | 'a4')} className="input-field w-28">
                  {!submissionMode && <option value="58mm">58 mm</option>}
                  {!submissionMode && <option value="80mm">80 mm</option>}
                  <option value="a4">A4 (PDF)</option>
                </select>
                <button
                  type="button"
                  data-sarthi-id="btn.print_bill"
                  onClick={handlePrintPreview}
                  className="btn-secondary inline-flex items-center gap-1 px-3 py-2 text-xs"
                >
                  <FiPrinter /> Print Preview ({lastInvoice})
                </button>
              </>
            )}
          </div>
          {printHtml && <iframe title="Bill Preview" srcDoc={printHtml} className="h-64 w-full rounded-xl border bg-white" />}
        </section>
      )}

      {tab === 'customers' && (
        <section className="glass-card space-y-3 rounded-2xl p-5">
          <h3 className="font-bold">Customer Master & Mobile Parser (F2)</h3>
          <div className="flex gap-2">
            <input value={custText} onChange={(e) => setCustText(e.target.value)} placeholder="Spoken/typed draft e.g. 'naya customer Ramesh nau aath...'" className="input-field flex-1" />
            <button
              type="button"
              onClick={async () => {
                const r = await request<{ draft: { name: string; mobile: string } }>('post', '/api/customers/parse', { text: custText });
                setCustName(r.draft.name);
                setCustMobile(r.draft.mobile);
              }}
              className="btn-secondary text-xs"
            >
              Parse Mobile
            </button>
          </div>
          <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
            <input value={custName} onChange={(e) => setCustName(e.target.value)} placeholder="Customer Name" className="input-field" />
            <input value={custMobile} onChange={(e) => setCustMobile(e.target.value)} placeholder="10-digit Mobile" className="input-field" />
            <button type="button" onClick={handleSaveCustomer} className="btn-primary text-xs">
              Save Customer
            </button>
          </div>
          <ul className="space-y-1 text-xs">
            {customers.map((c) => (
              <li key={c.id} className="flex justify-between border-b py-1">
                <span>{c.name}</span>
                <span className="font-mono">{c.mobile}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {tab === 'daybook' && (
        <section className="glass-card space-y-3 rounded-2xl p-5">
          <h3 className="font-bold">Roznamcha / Cash Daybook (F3)</h3>
          {daySummary && (
            <div className="grid grid-cols-2 gap-2 text-xs md:grid-cols-4">
              <div className="rounded-lg bg-blue-50 p-2 dark:bg-blue-950/30">Opening: ₹{daySummary.opening}</div>
              <div className="rounded-lg bg-emerald-50 p-2 dark:bg-emerald-950/30">Cash In: ₹{daySummary.total_in}</div>
              <div className="rounded-lg bg-rose-50 p-2 dark:bg-rose-950/30">Cash Out: ₹{daySummary.total_out}</div>
              <div className="rounded-lg bg-slate-100 p-2 font-bold dark:bg-slate-800">Closing: {daySummary.closing_formatted}</div>
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            <select value={dayDir} onChange={(e) => setDayDir(e.target.value as 'in' | 'out')} className="input-field w-28">
              <option value="out">Cash Out</option>
              <option value="in">Cash In</option>
            </select>
            <input value={dayAmt} onChange={(e) => setDayAmt(e.target.value)} placeholder="Amount ₹" className="input-field w-28" />
            <input value={dayCat} onChange={(e) => setDayCat(e.target.value)} placeholder="Category" className="input-field w-32" />
            <input value={dayNote} onChange={(e) => setDayNote(e.target.value)} placeholder="Note (e.g. chai/bijli)" className="input-field flex-1" />
            <button type="button" onClick={handleAddDaybook} className="btn-primary px-4 py-2 text-xs">
              Save Entry
            </button>
          </div>
        </section>
      )}

      {tab === 'khata' && (
        <section className="glass-card space-y-3 rounded-2xl p-5" data-sarthi-id="form.khata_add">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-bold">Customer Khata / Udhaar Register (SQLite WAL)</h3>
            <span className="text-[11px] text-slate-500 dark:text-slate-400">
              Edit via voice: &ldquo;Uske baare mein likho chini&rdquo;, &ldquo;Credit kar do&rdquo;, &ldquo;Naam Ramesh kar do&rdquo;
            </span>
          </div>
          <form onSubmit={(e) => void handleCommitKhata(e)} className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-12 items-start">
            <div className="lg:col-span-3">
              <input
                id="khata-cust-field"
                data-testid="khata-customer-input"
                value={khataCust}
                onChange={(e) => setKhataCust(e.target.value)}
                placeholder="e.g. Sharma ji"
                className="input-field"
              />
              <label htmlFor="khata-cust-field" className="mt-1 block px-1 text-[11px] font-semibold text-slate-600 dark:text-slate-300">
                Name / Naam
              </label>
            </div>
            <div className="lg:col-span-2">
              <input
                id="khata-amt-field"
                data-testid="khata-amount-input"
                type="number"
                min="1"
                step="any"
                value={khataAmt}
                onChange={(e) => setKhataAmt(e.target.value)}
                placeholder="e.g. 500"
                className="input-field"
              />
              <label htmlFor="khata-amt-field" className="mt-1 block px-1 text-[11px] font-semibold text-slate-600 dark:text-slate-300">
                Amount ₹ / Raashi
              </label>
            </div>
            <div className="lg:col-span-3">
              <select
                id="khata-type-field"
                data-testid="khata-action-select"
                value={khataAction}
                onChange={(e) => setKhataAction(e.target.value as 'udhaar_debit' | 'payment_credit')}
                className="input-field"
              >
                <option value="udhaar_debit">Udhaar Dena (Debit)</option>
                <option value="payment_credit">Jama / Lena (Credit)</option>
              </select>
              <label htmlFor="khata-type-field" className="mt-1 block px-1 text-[11px] font-semibold text-slate-600 dark:text-slate-300">
                Lena / Dena (Credit / Debit)
              </label>
            </div>
            <div className="lg:col-span-2">
              <input
                id="khata-desc-field"
                data-testid="khata-note-input"
                value={khataItem}
                onChange={(e) => setKhataItem(e.target.value)}
                placeholder="e.g. 2 kilo chini, tel..."
                className="input-field"
              />
              <label htmlFor="khata-desc-field" className="mt-1 block px-1 text-[11px] font-semibold text-slate-600 dark:text-slate-300">
                Uske Baare Mein / Description
              </label>
            </div>
            <div className="lg:col-span-2">
              <button type="submit" data-testid="khata-submit-btn" className="btn-primary w-full px-3 py-2.5 text-xs">
                Save Khata
              </button>
            </div>
          </form>
          {khataEntries.length > 0 && (
            <ul className="space-y-1 text-xs pt-2">
              {khataEntries.slice(0, 8).map((k) => (
                <li key={k.id} className="flex justify-between border-b border-slate-200/60 dark:border-slate-800 py-1">
                  <span>{k.customer} — {k.item}</span>
                  <span className="font-mono font-semibold">₹{k.amount} ({k.action})</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
};
