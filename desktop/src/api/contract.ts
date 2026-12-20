// Field names shared by the backend and every screen. Rules and endpoints: docs/CONTRACT.md.
// backend/tests/test_connected_core.py compares these interfaces with real responses.
// Money is rupees, quantity is a plain number, *_at is Unix seconds, business_date is YYYY-MM-DD.

export type PaymentMode = 'cash' | 'upi' | 'bank' | 'udhaar';
export type StockState = 'out' | 'low' | 'slow' | 'ok' | 'untracked';

export interface Product {
  id: number;
  product_name: string;
  sku: string;
  barcode: string | null;
  category: string;
  unit: string;
  hsn: string;
  gst_rate: number;
  unit_price: number;
  mrp: number | null;
  reorder_level: number;
  stock: number | null;
  track_stock: boolean;
  attributes: Record<string, unknown>;
  cost_price?: number | null; // missing for staff
}

export interface StockItem extends Product {
  avg_daily_sales: number;
  days_left: number | null;
  last_sold_at: number | null;
  status: StockState;
  suggested_order_qty: number;
}

export interface StockStatus {
  items: StockItem[];
  counts: Record<StockState, number>;
  basis_days: number;
  low_confidence: boolean;
}

export interface StockMovement {
  id: number;
  change: number;
  reason: 'opening' | 'sale' | 'sale_cancel' | 'purchase' | 'purchase_cancel' | 'count';
  source_ref: string;
  note: string;
  created_at: number;
}

export interface Supplier {
  id: number;
  name: string;
  mobile: string;
  gstin: string;
  address: string;
  balance_due: number;
}

export interface PurchaseItem {
  product_id: number;
  product_name: string;
  quantity: number;
  unit_cost: number;
  gst_rate: number;
  total: number;
}

export interface Purchase {
  id: number;
  supplier_id: number;
  supplier_name: string;
  bill_no: string;
  business_date: string;
  taxable: number;
  gst: number;
  total: number;
  total_formatted: string;
  paid: number;
  is_cancelled: boolean;
  cancel_reason: string | null;
  created_at: number;
  items?: PurchaseItem[]; // only when one purchase is opened
}

export interface KhataBalance {
  customer: string;
  mobile: string;
  balance: number;
  balance_formatted: string;
  oldest_due_days: number;
}

export interface CatalogItem {
  product_id: number | null;
  product_name: string;
  category: string;
  unit: string;
  barcode: string | null;
  unit_price: number;
  mrp: number | null;
  gst_rate: number;
  stock: number | null;
}

export interface Bill {
  id: number;
  invoice_no: string;
  fy_label: string;
  business_date: string;
  customer_name: string;
  payment_mode: PaymentMode;
  doc_type: string;
  taxable: number;
  gst: number;
  cgst: number;
  sgst: number;
  total: number;
  total_formatted: string;
  amount_paid: number;
  items_count: number;
  is_cancelled: boolean;
  cancel_reason: string | null;
  print_count: number;
  created_at: number;
}

export interface BillDraftItem {
  product_id: number | null;
  product_name: string;
  quantity: number;
  unit_price: number;
  mrp: number | null;
  gst_rate: number;
  discount_pct: number;
  available_stock: number | null;
}

export interface BillDraft {
  draft: { customer_name: string; payment_mode: PaymentMode; items: BillDraftItem[] };
  missing_prices: string[];
  requires_confirmation: boolean;
}

export interface BillCommitRequest {
  customer_name: string;
  items: Array<{
    product_id?: number | null;
    product_name: string;
    quantity: number;
    unit_price: number;
    mrp?: number | null;
    gst_rate?: number;
    discount_pct?: number;
  }>;
  payment_mode: PaymentMode;
  amount_paid?: number;
  gst_inclusive?: boolean;
  confirmed: boolean;
  active_table?: string;
  idempotency_key?: string;
}

export interface BillSaved {
  invoice_no: string;
  business_date: string;
  taxable: number;
  gst: number;
  cgst: number;
  sgst: number;
  total: number;
  total_formatted: string;
  amount_paid: number;
  amount_due: number;
  stock_warnings: string[];
  idempotent_replay: boolean;
}
