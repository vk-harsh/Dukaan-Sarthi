import React, { useEffect, useRef, useState } from 'react';
import { FiBookOpen, FiCommand, FiPrinter, FiShoppingBag, FiUserPlus } from 'react-icons/fi';
import { useApi } from '../hooks/useApi';

type ShopTab = 'billing' | 'customers' | 'daybook';

export const ShopOperations: React.FC<{ activeTable?: string; submissionMode?: boolean; onNavigateScreen?: (s: string) => void }> = ({
  activeTable,
  submissionMode = true,
  onNavigateScreen,
}) => {
  const { request } = useApi();
  const [tab, setTab] = useState<ShopTab>('billing');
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
  const [status, setStatus] = useState<string | null>(null);

  const loadShopData = async () => {
    try {
      const [cRes, dRes] = await Promise.all([
        request<{ customers: typeof customers }>('get', '/api/customers'),
        request<typeof daySummary>('get', '/api/daybook/summary'),
      ]);
      setCustomers(cRes.customers || []);
      setDaySummary(dRes);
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
        setTab('billing');
      } else if (e.altKey && e.key === '2') {
        e.preventDefault();
        setTab('customers');
      } else if (e.altKey && e.key === '3') {
        e.preventDefault();
        setTab('daybook');
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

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
        <button type="button" onClick={() => setTab('billing')} className={tab === 'billing' ? 'btn-primary text-xs' : 'btn-secondary text-xs'}>
          <FiShoppingBag className="mr-1 inline" /> Billing (Alt+1)
        </button>
        <button type="button" onClick={() => setTab('customers')} className={tab === 'customers' ? 'btn-primary text-xs' : 'btn-secondary text-xs'}>
          <FiUserPlus className="mr-1 inline" /> Customers (Alt+2)
        </button>
        <button type="button" onClick={() => setTab('daybook')} className={tab === 'daybook' ? 'btn-primary text-xs' : 'btn-secondary text-xs'}>
          <FiBookOpen className="mr-1 inline" /> Daybook (Alt+3)
        </button>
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
                <button type="button" onClick={handlePrintPreview} className="btn-secondary inline-flex items-center gap-1 px-3 py-2 text-xs">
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
    </div>
  );
};
