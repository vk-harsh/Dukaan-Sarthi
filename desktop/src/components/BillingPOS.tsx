import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  FiAlertTriangle,
  FiCheckCircle,
  FiMinus,
  FiPlus,
  FiPrinter,
  FiRefreshCw,
  FiSearch,
  FiShoppingBag,
  FiTrash2,
} from 'react-icons/fi';
import type { Bill, CatalogItem } from '../api/contract';
import { API_BASE, LAUNCH_TOKEN, useApi, useBilling } from '../hooks/useApi';

export interface BillingCartLine {
  product_id: number | null;
  item: string;
  qty: number;
  rate: number;
  mrp: number | null;
  gst_rate: number;
  stock: number | null;
}

interface BillingPOSProps {
  activeTable: string;
  role: 'owner' | 'staff';
  uiLang: 'hinglish' | 'hi';
}

function toPaise(rupees: number): number {
  return Math.round(Number(rupees || 0) * 100);
}

function formatRupeesFromPaise(paise: number): string {
  const neg = paise < 0 ? '-' : '';
  const abs = Math.abs(paise);
  const whole = Math.floor(abs / 100);
  const rem = abs % 100;
  return `${neg}₹${whole.toLocaleString('en-IN')}.${String(rem).padStart(2, '0')}`;
}

export const BillingPOS: React.FC<BillingPOSProps> = ({ activeTable, role, uiLang }) => {
  const isHi = uiLang === 'hi';
  const { request } = useApi();
  const { getCatalog, listBills, buildDraft, commitBill } = useBilling();

  const [catalog, setCatalog] = useState<CatalogItem[]>([]);
  const [recentBills, setRecentBills] = useState<Bill[]>([]);
  const [customers, setCustomers] = useState<Array<{ id: number; name: string }>>([]);
  const [searchTerm, setSearchTerm] = useState('');

  const [cart, setCart] = useState<BillingCartLine[]>([]);
  const [customerName, setCustomerName] = useState('Walk-in');
  const [paymentMode, setPaymentMode] = useState<'cash' | 'upi' | 'udhaar'>('cash');
  const [gstInclusive, setGstInclusive] = useState(false);

  const [customItemName, setCustomItemName] = useState('');
  const [customQty, setCustomQty] = useState('1');
  const [customRate, setCustomRate] = useState('');

  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [lastInvoiceNo, setLastInvoiceNo] = useState<string | null>(null);
  const [printHtml, setPrintHtml] = useState<string | null>(null);
  const [idempotencyKey, setIdempotencyKey] = useState<string>(() => `bill-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);

  const refreshAll = useCallback(async () => {
    try {
      const [catRes, billsRes, custRes] = await Promise.all([
        getCatalog(activeTable),
        listBills(30),
        request<{ success: boolean; customers: Array<{ id: number; name: string }> }>('get', '/api/customers'),
      ]);
      setCatalog(catRes.items || []);
      setRecentBills(billsRes.bills || []);
      setCustomers(custRes.customers || []);
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : String(e));
    }
  }, [activeTable, getCatalog, listBills, request]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  const filteredCatalog = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    if (!q) return catalog.slice(0, 12);
    return catalog.filter((c) => c.product_name.toLowerCase().includes(q) || c.barcode === q).slice(0, 16);
  }, [catalog, searchTerm]);

  const addProductToCart = useCallback((prod: CatalogItem, qtyToAdd = 1) => {
    setErrorMsg(null);
    setStatusMsg(null);
    setCart((prev) => {
      const idx = prev.findIndex((x) => x.item.toLowerCase() === prod.product_name.toLowerCase());
      if (idx >= 0) {
        const copy = [...prev];
        copy[idx] = { ...copy[idx], qty: Number((copy[idx].qty + qtyToAdd).toFixed(2)) };
        return copy;
      }
      return [
        ...prev,
        {
          product_id: prod.product_id,
          item: prod.product_name,
          qty: qtyToAdd,
          rate: prod.unit_price,
          mrp: prod.mrp,
          gst_rate: prod.gst_rate,
          stock: prod.stock,
        },
      ];
    });
  }, []);

  const addCustomLine = useCallback(() => {
    const name = customItemName.trim();
    const qty = Number(customQty);
    const rate = Number(customRate);
    if (!name || !Number.isFinite(qty) || qty <= 0 || !Number.isFinite(rate) || rate <= 0) {
      setErrorMsg(isHi ? 'सही आइटम नाम, मात्रा और रेट भरें।' : 'Sahi item name, qty aur rate bharein.');
      return;
    }
    setErrorMsg(null);
    setCart((prev) => [...prev, { product_id: null, item: name, qty, rate, mrp: null, gst_rate: 0, stock: null }]);
    setCustomItemName('');
    setCustomQty('1');
    setCustomRate('');
  }, [customItemName, customQty, customRate, isHi]);

  const updateCartLine = useCallback((index: number, patch: Partial<BillingCartLine>) => {
    setErrorMsg(null);
    setCart((prev) => {
      const copy = [...prev];
      const current = copy[index];
      if (!current) return prev;
      const next = { ...current, ...patch };
      if (next.mrp !== null && next.rate > next.mrp) {
        setErrorMsg(`MRP cap: ${next.item} rate ₹${next.rate} cannot exceed MRP ₹${next.mrp}.`);
        return prev;
      }
      if (next.qty <= 0) {
        return copy.filter((_, i) => i !== index);
      }
      copy[index] = next;
      return copy;
    });
  }, []);

  const totals = useMemo(() => {
    let subtotalPaise = 0;
    let gstPaise = 0;
    for (const line of cart) {
      const grossPaise = Math.round(line.qty * toPaise(line.rate));
      const ratePct = Number(line.gst_rate || 0);
      if (gstInclusive && ratePct > 0) {
        const base = Math.round((grossPaise * 100) / (100 + ratePct));
        subtotalPaise += base;
        gstPaise += grossPaise - base;
      } else {
        const tax = Math.round((grossPaise * ratePct) / 100);
        subtotalPaise += grossPaise;
        gstPaise += tax;
      }
    }
    const cgstPaise = Math.floor(gstPaise / 2);
    const sgstPaise = gstPaise - cgstPaise;
    return {
      subtotalPaise,
      gstPaise,
      cgstPaise,
      sgstPaise,
      grandPaise: subtotalPaise + gstPaise,
    };
  }, [cart, gstInclusive]);

  const handleSaveBill = useCallback(async () => {
    if (cart.length === 0) {
      setErrorMsg(isHi ? 'बिल में कम से कम 1 आइटम जोड़ें।' : 'Bill mein kam se kam 1 item jodein.');
      return;
    }
    for (const line of cart) {
      if (!(line.rate > 0)) {
        setErrorMsg(isHi ? `${line.item} का रेट भरें।` : `${line.item} ka rate bharein.`);
        return;
      }
      if (line.mrp !== null && line.rate > line.mrp) {
        setErrorMsg(`MRP cap violation: ${line.item} rate ₹${line.rate} > MRP ₹${line.mrp}.`);
        return;
      }
    }
    setSaving(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await commitBill({
        customer_name: customerName.trim() || 'Walk-in',
        items: cart.map((c) => ({
          product_id: c.product_id,
          product_name: c.item,
          quantity: c.qty,
          unit_price: c.rate,
          mrp: c.mrp,
          gst_rate: c.gst_rate,
        })),
        payment_mode: paymentMode,
        gst_inclusive: gstInclusive,
        confirmed: true,
        active_table: activeTable,
        idempotency_key: idempotencyKey,
      });
      setLastInvoiceNo(res.invoice_no);
      const saved = isHi
        ? `बिल ${res.invoice_no} सेव हो गया (${res.total_formatted})।`
        : `Bill ${res.invoice_no} save ho gaya (${res.total_formatted}, CGST ₹${res.cgst} + SGST ₹${res.sgst}).`;
      setStatusMsg([saved, ...res.stock_warnings].join(' '));
      setCart([]);
      // The next customer must not inherit this one's name or udhaar.
      setCustomerName('Walk-in');
      setPaymentMode('cash');
      setIdempotencyKey(`bill-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
      await refreshAll();
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  }, [activeTable, cart, commitBill, customerName, gstInclusive, idempotencyKey, isHi, paymentMode, refreshAll]);

  const openPrintPreview = useCallback(async (invoiceNo: string) => {
    setErrorMsg(null);
    try {
      const headers: Record<string, string> = {};
      if (LAUNCH_TOKEN) headers['X-Dukaan-Token'] = LAUNCH_TOKEN;
      const sid = sessionStorage.getItem('dukaan_session_id');
      if (sid) headers['X-Dukaan-Session'] = sid;
      const resp = await fetch(`${API_BASE}/api/bills/${encodeURIComponent(invoiceNo)}/print`, { headers });
      if (!resp.ok) throw new Error(`Print load failed (${resp.status})`);
      const html = await resp.text();
      setPrintHtml(html);
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : String(e));
    }
  }, []);

  // Voice / Assistant event wiring (prefill always waits for Approve Mode confirm)
  useEffect(() => {
    const onPrefill = async (ev: Event) => {
      const detail = (ev as CustomEvent<{ text?: string; raw_text?: string }>).detail || {};
      const phrase = String(detail.raw_text || detail.text || '').trim();
      if (!phrase) return;
      try {
        const { draft } = await buildDraft(phrase, activeTable);
        if (draft.customer_name) setCustomerName(draft.customer_name);
        if (Array.isArray(draft.items) && draft.items.length > 0) {
          setCart(
            draft.items.map((it) => ({
              product_id: it.product_id,
              item: it.product_name,
              qty: it.quantity,
              rate: it.unit_price,
              mrp: it.mrp,
              gst_rate: it.gst_rate,
              stock: it.available_stock,
            }))
          );
          setStatusMsg(`Bill cart pre-filled (${draft.items.length} item${draft.items.length > 1 ? 's' : ''}). Confirm [Enter] karke save karein.`);
        }
      } catch (e) {
        setErrorMsg(e instanceof Error ? e.message : String(e));
      }
    };
    const onClear = () => {
      setCart([]);
      setStatusMsg('Bill cart clear kar diya gaya.');
      setErrorMsg(null);
    };
    const onSubmit = () => {
      handleSaveBill();
    };
    window.addEventListener('sarthi:bill-prefill', onPrefill);
    window.addEventListener('sarthi:bill-clear', onClear);
    window.addEventListener('sarthi:bill-submit', onSubmit);
    return () => {
      window.removeEventListener('sarthi:bill-prefill', onPrefill);
      window.removeEventListener('sarthi:bill-clear', onClear);
      window.removeEventListener('sarthi:bill-submit', onSubmit);
    };
  }, [activeTable, buildDraft, handleSaveBill]);

  return (
    <div className="space-y-4" data-sarthi-id="billing.pos">
      {/* Header */}
      <div className="glass-card rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-slate-900">
            {isHi ? 'बिलिंग काउंटर (POS)' : 'Counter Billing (POS)'}
          </h2>
          <p className="text-xs text-slate-500">
            {isHi
              ? 'तेज़ बिलिंग, MRP सुरक्षा, CGST+SGST और A4 प्रिंट प्रीव्यू'
              : 'Fast counter billing with MRP price-cap guard, integer-paise CGST+SGST & A4 receipt'}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-[11px] font-semibold px-2.5 py-1 rounded-full bg-blue-50 text-blue-700 border border-blue-200">
            Role: {role === 'owner' ? 'Owner' : 'Staff (Cost/Cancel Hidden)'}
          </span>
          <button
            type="button"
            onClick={() => refreshAll()}
            className="text-xs px-3 py-1.5 rounded-lg glass-chip hover:bg-blue-50 inline-flex items-center gap-1"
          >
            <FiRefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-xl px-4 py-2.5 text-xs bg-red-50 border border-red-200 text-red-700 flex items-center gap-2">
          <FiAlertTriangle className="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}
      {statusMsg && (
        <div className="rounded-xl px-4 py-2.5 text-xs bg-emerald-50 border border-emerald-200 text-emerald-700 flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-2">
            <FiCheckCircle className="w-4 h-4 shrink-0" /> {statusMsg}
          </span>
          {lastInvoiceNo && (
            <button
              type="button"
              data-sarthi-id="btn.print_bill"
              onClick={() => openPrintPreview(lastInvoiceNo)}
              className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white text-xs font-semibold inline-flex items-center gap-1"
            >
              <FiPrinter className="w-3.5 h-3.5" /> Print A4 ({lastInvoiceNo})
            </button>
          )}
        </div>
      )}

      {/* Main 2-column Counter Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Left: Product Search & Quick Add */}
        <div className="lg:col-span-5 glass-card rounded-2xl p-4 space-y-3">
          <div className="flex items-center gap-2">
            <div className="relative flex-1">
              <FiSearch className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder={isHi ? 'सामान खोजें (जैसे Chini, Butter)...' : 'Search product (e.g. Chini, Amul Butter)...'}
                className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-slate-200 bg-white/80 focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-72 overflow-y-auto pr-1">
            {filteredCatalog.map((prod) => {
              const outOfStock = prod.stock !== null && prod.stock <= 0;
              return (
                <button
                  key={prod.product_name}
                  type="button"
                  onClick={() => addProductToCart(prod, 1)}
                  className="text-left p-2.5 rounded-xl border border-slate-200/80 bg-white/75 hover:bg-blue-50/70 hover:border-blue-300 transition flex flex-col justify-between gap-1"
                >
                  <div className="text-xs font-semibold text-slate-800 line-clamp-1">{prod.product_name}</div>
                  <div className="flex items-center justify-between text-[11px] text-slate-500">
                    <span className="font-semibold text-blue-700">₹{prod.unit_price}</span>
                    {prod.mrp !== null && <span>MRP ₹{prod.mrp}</span>}
                  </div>
                  <div className="flex items-center justify-between text-[10px]">
                    <span className="text-slate-400">GST {prod.gst_rate}%</span>
                    {prod.stock !== null && (
                      <span
                        className={`px-1.5 py-0.5 rounded-full font-semibold ${
                          outOfStock
                            ? 'bg-red-100 text-red-700'
                            : prod.stock <= 5
                            ? 'bg-amber-100 text-amber-700'
                            : 'bg-emerald-100 text-emerald-700'
                        }`}
                      >
                        Stock: {prod.stock}
                      </span>
                    )}
                  </div>
                </button>
              );
            })}
            {filteredCatalog.length === 0 && (
              <div className="col-span-2 text-xs text-slate-400 py-4 text-center">
                {isHi ? 'कोई प्रोडक्ट नहीं मिला — नीचे कस्टम आइटम जोड़ें।' : 'No matching catalog item — add custom item below.'}
              </div>
            )}
          </div>

          {/* Custom / Loose Kirana Item */}
          <div className="pt-3 border-t border-slate-200/70 space-y-2">
            <div className="text-[11px] font-semibold text-slate-600">
              {isHi ? '+ खुला / कस्टम आइटम जोड़ें' : '+ Quick Custom / Loose Item'}
            </div>
            <div className="grid grid-cols-12 gap-1.5">
              <input
                type="text"
                value={customItemName}
                onChange={(e) => setCustomItemName(e.target.value)}
                placeholder="Item name"
                className="col-span-5 px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 bg-white/80"
              />
              <input
                type="number"
                min="0.1"
                step="0.5"
                value={customQty}
                onChange={(e) => setCustomQty(e.target.value)}
                placeholder="Qty"
                className="col-span-2 px-2 py-1.5 text-xs rounded-lg border border-slate-200 bg-white/80"
              />
              <input
                type="number"
                min="1"
                value={customRate}
                onChange={(e) => setCustomRate(e.target.value)}
                placeholder="₹ Rate"
                className="col-span-3 px-2 py-1.5 text-xs rounded-lg border border-slate-200 bg-white/80"
              />
              <button
                type="button"
                onClick={addCustomLine}
                className="col-span-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold flex items-center justify-center"
              >
                <FiPlus className="w-4 h-4" />
              </button>
            </div>
          </div>
        </div>

        {/* Right: Live Bill Cart + Payment + Summary */}
        <div className="lg:col-span-7 glass-card rounded-2xl p-4 space-y-3 flex flex-col justify-between">
          <div className="space-y-3">
            {/* Customer & Payment Mode */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <div>
                <label className="block text-[10px] font-semibold text-slate-500 mb-1">
                  {isHi ? 'ग्राहक (Customer)' : 'Customer'}
                </label>
                <input
                  list="billing-customers-list"
                  value={customerName}
                  onChange={(e) => setCustomerName(e.target.value)}
                  className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 bg-white/85"
                  placeholder="Walk-in"
                />
                <datalist id="billing-customers-list">
                  <option value="Walk-in" />
                  {customers.map((c) => (
                    <option key={c.id} value={c.name} />
                  ))}
                </datalist>
              </div>
              <div>
                <label className="block text-[10px] font-semibold text-slate-500 mb-1">
                  {isHi ? 'पेमेंट मोड' : 'Payment Mode'}
                </label>
                <select
                  value={paymentMode}
                  onChange={(e) => setPaymentMode(e.target.value as 'cash' | 'upi' | 'udhaar')}
                  className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 bg-white/85"
                >
                  <option value="cash">Walk-in Cash</option>
                  <option value="upi">UPI</option>
                  <option value="udhaar">Customer Khata (Udhaar)</option>
                </select>
              </div>
              <div className="flex items-end">
                <label className="inline-flex items-center gap-2 text-xs text-slate-600 cursor-pointer pb-1.5">
                  <input
                    type="checkbox"
                    checked={gstInclusive}
                    onChange={(e) => setGstInclusive(e.target.checked)}
                    className="rounded border-slate-300"
                  />
                  GST Inclusive Rate
                </label>
              </div>
            </div>

            {/* Cart Table */}
            <div className="overflow-x-auto border border-slate-200/70 rounded-xl bg-white/60">
              <table className="w-full text-xs">
                <thead className="bg-slate-100/80 text-slate-600">
                  <tr>
                    <th className="text-left px-3 py-2">Item</th>
                    <th className="text-center px-2 py-2">Qty</th>
                    <th className="text-right px-2 py-2">Rate (₹)</th>
                    <th className="text-right px-2 py-2">GST%</th>
                    <th className="text-right px-3 py-2">Total</th>
                    <th className="w-8"></th>
                  </tr>
                </thead>
                <tbody>
                  {cart.map((line, idx) => {
                    const lineGrossPaise = Math.round(line.qty * toPaise(line.rate));
                    return (
                      <tr key={`${line.item}-${idx}`} className="border-t border-slate-200/60">
                        <td className="px-3 py-2 font-medium text-slate-800">
                          <div>{line.item}</div>
                          {line.mrp !== null && (
                            <span className="text-[10px] text-slate-400">MRP ₹{line.mrp}</span>
                          )}
                        </td>
                        <td className="px-2 py-2">
                          <div className="inline-flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => updateCartLine(idx, { qty: Number((line.qty - 1).toFixed(2)) })}
                              className="p-1 rounded bg-slate-100 hover:bg-slate-200"
                              aria-label="Decrease qty"
                            >
                              <FiMinus className="w-3 h-3" />
                            </button>
                            <input
                              type="number"
                              min="0.1"
                              step="0.5"
                              value={line.qty}
                              onChange={(e) => updateCartLine(idx, { qty: Number(e.target.value || 0) })}
                              className="w-12 text-center py-0.5 border border-slate-200 rounded bg-white"
                            />
                            <button
                              type="button"
                              onClick={() => updateCartLine(idx, { qty: Number((line.qty + 1).toFixed(2)) })}
                              className="p-1 rounded bg-slate-100 hover:bg-slate-200"
                              aria-label="Increase qty"
                            >
                              <FiPlus className="w-3 h-3" />
                            </button>
                          </div>
                        </td>
                        <td className="px-2 py-2 text-right">
                          <input
                            type="number"
                            min="0"
                            step="1"
                            value={line.rate}
                            onChange={(e) => updateCartLine(idx, { rate: Number(e.target.value || 0) })}
                            className="w-16 text-right py-0.5 px-1 border border-slate-200 rounded bg-white"
                          />
                        </td>
                        <td className="px-2 py-2 text-right text-slate-500">{line.gst_rate}%</td>
                        <td className="px-3 py-2 text-right font-semibold text-slate-800">
                          {formatRupeesFromPaise(lineGrossPaise)}
                        </td>
                        <td className="px-1 py-2 text-center">
                          <button
                            type="button"
                            onClick={() => setCart((prev) => prev.filter((_, i) => i !== idx))}
                            className="text-red-500 hover:text-red-700 p-1"
                            aria-label="Remove item"
                          >
                            <FiTrash2 className="w-3.5 h-3.5" />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                  {cart.length === 0 && (
                    <tr>
                      <td colSpan={6} className="py-8 text-center text-slate-400">
                        {isHi
                          ? 'कार्ट खाली है — बाईं तरफ से आइटम चुनें या बोलें "2 Amul butter ka bill banao"'
                          : 'Cart is empty — pick items from left or say "2 Amul butter ka bill banao"'}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Bill Summary & Actions */}
          <div className="pt-3 border-t border-slate-200/70 space-y-3">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
              <div className="p-2 rounded-xl bg-white/70 border border-slate-200/60">
                <div className="text-[10px] text-slate-500">Subtotal</div>
                <div className="font-semibold text-slate-800">{formatRupeesFromPaise(totals.subtotalPaise)}</div>
              </div>
              <div className="p-2 rounded-xl bg-white/70 border border-slate-200/60">
                <div className="text-[10px] text-slate-500">CGST</div>
                <div className="font-semibold text-slate-800">{formatRupeesFromPaise(totals.cgstPaise)}</div>
              </div>
              <div className="p-2 rounded-xl bg-white/70 border border-slate-200/60">
                <div className="text-[10px] text-slate-500">SGST</div>
                <div className="font-semibold text-slate-800">{formatRupeesFromPaise(totals.sgstPaise)}</div>
              </div>
              <div className="p-2 rounded-xl bg-blue-50 border border-blue-200">
                <div className="text-[10px] text-blue-600 font-semibold">Grand Total</div>
                <div className="font-bold text-blue-800 text-sm">{formatRupeesFromPaise(totals.grandPaise)}</div>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <button
                type="button"
                data-sarthi-id="billing.clear"
                onClick={() => setCart([])}
                disabled={cart.length === 0}
                className="px-3 py-2 rounded-xl text-xs font-semibold border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 disabled:opacity-40"
              >
                Clear Cart
              </button>
              <div className="flex items-center gap-2">
                {lastInvoiceNo && (
                  <button
                    type="button"
                    data-sarthi-id="btn.print_bill"
                    onClick={() => openPrintPreview(lastInvoiceNo)}
                    className="px-3 py-2 rounded-xl text-xs font-semibold border border-blue-200 bg-blue-50 text-blue-700 hover:bg-blue-100 inline-flex items-center gap-1.5"
                  >
                    <FiPrinter className="w-3.5 h-3.5" /> Print Preview ({lastInvoiceNo})
                  </button>
                )}
                <button
                  type="button"
                  data-sarthi-id="billing.save"
                  onClick={handleSaveBill}
                  disabled={saving || cart.length === 0}
                  className="px-4 py-2 rounded-xl text-xs font-semibold bg-blue-600 hover:bg-blue-700 text-white shadow-sm disabled:opacity-40 inline-flex items-center gap-1.5"
                >
                  <FiShoppingBag className="w-3.5 h-3.5" />
                  {saving ? 'Saving...' : 'Confirm & Save Bill'}
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Recent Immutable Bills Table */}
      <div className="glass-card rounded-2xl p-4 space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-800">
            {isHi ? 'हाल के बिल' : 'Recent bills'}
          </h3>
          <span className="text-[11px] text-slate-500">{recentBills.length} bills</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="text-slate-500 border-b border-slate-200">
              <tr>
                <th className="text-left py-2 px-2">Invoice</th>
                <th className="text-left py-2 px-2">Customer</th>
                <th className="text-left py-2 px-2">Mode</th>
                <th className="text-right py-2 px-2">GST</th>
                <th className="text-right py-2 px-2">Total</th>
                <th className="text-right py-2 px-2">Receipt</th>
              </tr>
            </thead>
            <tbody>
              {recentBills.slice(0, 10).map((b) => (
                <tr key={b.invoice_no} className="border-b border-slate-100">
                  <td className="py-2 px-2 font-mono font-semibold text-slate-800">{b.invoice_no}</td>
                  <td className="py-2 px-2 text-slate-700">
                    {b.customer_name}
                    {b.is_cancelled && <span className="ml-1 font-semibold text-red-600">(Cancelled)</span>}
                  </td>
                  <td className="py-2 px-2 uppercase text-[10px] font-semibold text-slate-500">{b.payment_mode}</td>
                  <td className="py-2 px-2 text-right text-slate-600">{formatRupeesFromPaise(toPaise(b.gst))}</td>
                  <td className="py-2 px-2 text-right font-semibold text-slate-900">{formatRupeesFromPaise(toPaise(b.total))}</td>
                  <td className="py-2 px-2 text-right">
                    <button
                      type="button"
                      onClick={() => openPrintPreview(b.invoice_no)}
                      className="text-[11px] px-2 py-1 rounded-lg bg-slate-100 hover:bg-blue-50 text-blue-700 font-semibold inline-flex items-center gap-1"
                    >
                      <FiPrinter className="w-3 h-3" /> Reprint
                    </button>
                  </td>
                </tr>
              ))}
              {recentBills.length === 0 && (
                <tr>
                  <td colSpan={6} className="py-4 text-center text-slate-400">
                    No bills saved yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* A4 Print Preview Modal */}
      {printHtml && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl shadow-2xl max-w-2xl w-full max-h-[90vh] flex flex-col overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-200 flex items-center justify-between">
              <span className="text-sm font-bold text-slate-800">A4 Receipt Print Preview</span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => window.print()}
                  className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-semibold inline-flex items-center gap-1"
                >
                  <FiPrinter className="w-3.5 h-3.5" /> Print / Save PDF
                </button>
                <button
                  type="button"
                  onClick={() => setPrintHtml(null)}
                  className="px-3 py-1.5 rounded-lg bg-slate-100 text-slate-700 text-xs font-semibold"
                >
                  Close
                </button>
              </div>
            </div>
            <iframe
              title="A4 Bill Receipt"
              srcDoc={printHtml}
              className="w-full flex-1 min-h-[480px] border-0"
            />
          </div>
        </div>
      )}
    </div>
  );
};
