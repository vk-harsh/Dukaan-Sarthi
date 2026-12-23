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
  idle_days: number; // whole days since the last sale, or since it was added or refilled
  status: StockState;
  suggested_order_qty: number;
  order_fills_level: boolean;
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
  reason: 'opening' | 'sale' | 'sale_cancel' | 'sale_return' | 'purchase' | 'purchase_cancel' | 'count';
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

export interface KhataEntry {
  id: number;
  created_at: number;
  action: 'udhaar_debit' | 'payment_credit';
  item: string;
  amount: number;
  balance: number; // what was owed after this entry; below zero is an advance
  source_type: string; // 'bill', 'bill_return', 'bill_cancel', 'daybook', or '' when written by hand
  invoice_no: string;
}

export interface KhataAccount {
  customer: string;
  customer_id: number | null; // null: has a khata but no saved mobile number
  mobile: string;
  address: string;
  balance: number;
  oldest_due_days: number;
  entries: KhataEntry[]; // oldest first
}

export interface Customer {
  id: number;
  name: string;
  mobile: string;
  address: string;
  note: string;
  credit_limit: number;
}

export interface DaybookEntry {
  id: number;
  direction: 'in' | 'out';
  amount: number;
  mode: 'cash' | 'upi' | 'bank';
  category: string;
  party_name: string;
  note: string;
}

export interface Daybook {
  business_date: string;
  opening: number; // the opening_balance that was sent
  total_in: number;
  total_out: number;
  closing: number;
  expected_cash: number; // cash only; UPI and bank are left out
  closing_formatted: string;
  is_closed: boolean;
  entries: DaybookEntry[]; // newest first
}

export interface DaybookStatus {
  business_date: string;
  is_closed: boolean;
  opening: number;
  opening_from: string | null; // this day: it was entered; an earlier day: cash counted then; null: nothing known
  counted_cash: number | null;
  difference: number | null;
  unclosed_days: string[]; // oldest first, last 7 days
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
  returned: number; // money value of items returned so far
  items_count: number;
  is_cancelled: boolean;
  cancel_reason: string | null;
  print_count: number;
  created_at: number;
}

export interface BillDetail {
  invoice_no: string;
  customer_name: string;
  payment_mode: PaymentMode;
  business_date: string;
  total: number;
  returned: number;
  still_owed: number; // unpaid udhaar left on this bill
  is_cancelled: boolean;
  lines: BillLine[];
  returns: BillReturn[];
}

export interface BillLine {
  line_no: number;
  product_name: string;
  quantity: number;
  returned_quantity: number;
  unit_price: number;
  total: number;
}

export interface ReturnAmounts {
  total: number;
  khata_reduced: number;
  money_back: number;
}

export interface BillReturn extends ReturnAmounts {
  return_no: string;
  invoice_no: string;
  business_date: string;
  refund_mode: 'cash' | 'upi' | 'bank' | 'khata';
  reason: string;
  items: Array<{ line_no: number; product_name: string; quantity: number; total: number; restock: boolean }>;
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
  payment_said?: boolean;
  /** Items that fit more than one product, as "said: choice, choice". They are left out of the draft. */
  ambiguous_items?: string[];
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
    attributes?: Record<string, unknown>;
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
  customer_name: string;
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

// ---- Screens opened with something already selected
export interface MaalFocus {
  tab?: 'stock' | 'purchase' | 'suppliers';
  product_ids?: number[];
}

// ---- Home: one big number and today's jobs
export interface HomeSummary {
  business_date: string;
  as_of_at: number;
  sales: number;
  bills: number;
  last_week_sales: number | null; // same weekday last week, up to the same clock time; null = no bills that day
  last_week_date: string;
  cash_in_drawer: number;
  khata_due: number;
  low_stock_count: number;
  last_7_days: DayTotal[];
}

export interface DayTotal {
  business_date: string;
  total: number;
}

export interface TodayJobs {
  jobs: TodayJob[]; // at most 3, most useful first
  basis_days: number;
  low_confidence: boolean;
}

export interface TodayJob {
  id: string; // stable for the same job on the same day
  kind: 'restock' | 'collect' | 'slow_stock' | 'count_stock' | 'add_cost' | 'close_day' | 'backup' | 'setup';
  title: string; // one short line in the requested language
  reason: string; // "Kyun?" in one plain sentence with the real numbers
  urgent: boolean; // true = must be done today; the only thing that may be red
  action: JobAction;
}

export interface JobAction {
  label: string;
  screen: 'bill' | 'maal' | 'khata' | 'hisaab' | 'settings';
  maal?: MaalFocus;
  customer?: string;
}

// ---- Hisaab: charts from real bills
export interface Hisaab {
  from_date: string;
  to_date: string;
  total: number;
  previous_total: number | null; // the equal-length period before; null = no bills then
  bills: number;
  profit?: number | null; // owner only; null when cost prices are missing
  profit_covers_pct?: number; // owner only; share of sales whose cost is known
  by_day: DayTotal[]; // every day in the range, zero days included
  by_hour: HourTotal[]; // only hours with sales
  top_products: ProductTotal[];
  by_category: NamedTotal[];
  by_payment: NamedTotal[]; // cash, upi, bank, udhaar
}

export interface HourTotal {
  weekday: number; // 0 = Monday
  hour: number; // 0-23, local time
  total: number; // average per such weekday in the range
}

export interface ProductTotal {
  product_name: string;
  quantity: number;
  total: number;
}

export interface NamedTotal {
  name: string;
  total: number;
}

// ---- Predictions
export interface SalesForecast {
  enough_data: boolean;
  message: string; // one plain sentence: what to expect, or how many more days are needed
  basis_days: number;
  undated_cancellations?: number;
  low_confidence: boolean;
  history: DayTotal[];
  days: ForecastDay[]; // empty when enough_data is false
  today_date?: string;
  tomorrow_date?: string;
  tomorrow?: ForecastDay | null;
  includes_today?: boolean;
  /** The seven days from tomorrow, added up before rounding. */
  week?: ForecastWeek | null;
  selected_model?: string | null;
  display_name?: string | null;
  interval_method?: string;
  cache_hit?: boolean;
}

export interface ForecastWeek {
  from: string;
  to: string;
  days: number;
  expected: number;
  daily_mean: number;
}

export interface ForecastDay {
  business_date: string;
  expected: number;
  low: number;
  high: number;
  interval_available?: boolean;
}

// ---- Business packs
export interface PackList {
  active: string; // pack id; "general" until the owner chooses
  packs: Pack[];
}

export interface Pack {
  id: string;
  name: string;
  name_hi: string;
  units: string[];
  categories: string[];
  fields: PackField[]; // stored in Product.attributes
  bill_fields: PackField[]; // asked on each bill line, such as IMEI
}

export interface PackField {
  key: string;
  label: string;
  label_hi: string;
  type: 'text' | 'number' | 'date' | 'choice';
  options: string[]; // only for choice
}
