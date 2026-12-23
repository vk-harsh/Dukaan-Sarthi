/**
 * API Hook for communicating with the FastAPI backend.
 */

import type { Bill, BillCommitRequest, BillDraft, BillSaved, CatalogItem } from '../api/contract';
import { useState, useCallback } from 'react';
import axios from 'axios';
import { SHOP_CHANGED, shopScope } from './shopDrafts';

function resolveApiBase(): string {
  try {
    const qp = new URLSearchParams(window.location.search).get('api_base');
    if (qp && /^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(qp)) {
      return qp;
    }
  } catch {
    // ignore outside browser
  }
  return import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8000';
}

export const API_BASE = resolveApiBase();

function getLaunchToken(): string {
  try {
    const api = (window as unknown as { dukaanAPI?: { getLaunchToken?: () => string } }).dukaanAPI;
    if (api?.getLaunchToken) {
      const t = api.getLaunchToken();
      if (t) return t;
    }
    const q = new URLSearchParams(window.location.search).get('launch_token');
    if (q) return q;
  } catch {
    // ignore outside browser/electron
  }
  return import.meta.env.VITE_DUKAAN_LAUNCH_TOKEN || '';
}

export const LAUNCH_TOKEN = getLaunchToken();
export const WS_BASE =
  API_BASE.replace(/^http/, 'ws') + '/ws' + (LAUNCH_TOKEN ? `?token=${encodeURIComponent(LAUNCH_TOKEN)}` : '');

export function useApi() {
  const [client] = useState(() => {
    const instance = axios.create({
      baseURL: API_BASE,
      timeout: 30000,
    });

    instance.interceptors.request.use((config) => {
      const tok = getLaunchToken();
      if (tok) {
        config.headers.set('X-Dukaan-Token', tok);
      }
      const sid = sessionStorage.getItem('dukaan_session_id');
      if (sid) {
        config.headers.set('X-Dukaan-Session', sid);
      }
      if (shopScope()) config.headers.set('X-Dukaan-Shop', shopScope());
      return config;
    });

    instance.interceptors.response.use(
      (response) => response,
      (error) => {
        const message = error.response?.data?.detail || error.message || 'API Error';
        if (/^SHOP_CHANGED/.test(String(message)) && error.config?.method !== 'get') window.dispatchEvent(new Event(SHOP_CHANGED));
        const wrapped = new Error(message) as Error & { status?: number };
        if (typeof error.response?.status === 'number') wrapped.status = error.response.status;
        return Promise.reject(wrapped);
      }
    );

    return instance;
  });

  const request = useCallback(async <T,>(
    method: 'get' | 'post' | 'put' | 'delete',
    url: string,
    data?: unknown,
    timeout?: number
  ): Promise<T> => {
    const isForm = typeof FormData !== 'undefined' && data instanceof FormData;
    const response = await client.request<T>({
      method,
      url,
      data,
      ...(timeout === undefined ? {} : { timeout }),
      headers: isForm ? undefined : { 'Content-Type': 'application/json' },
    });
    if (method === 'post' && /^\/api\/(bills|khata|daybook|restore)\b/.test(url)) {
      window.dispatchEvent(new Event('dukaan:ledger-changed'));
    }
    return response.data;
  }, [client]);

  return { request, client };
}

export interface ImportHealthReport {
  duplicate_rows: number;
  negative_stock_rows: number;
  missing_price_rows: number;
  bad_date_rows: number;
  warnings: string[];
  status: 'clean' | 'warnings';
}

export function useIngest() {
  const { request } = useApi();

  const ingestFile = useCallback(async (filePath: string, tableName?: string, sheetName?: string) => {
    return request<{
      success: boolean;
      table_name: string;
      row_count: number;
      columns: Array<{ name: string; type: string }>;
      sample_rows: Record<string, unknown>[];
      health_report?: ImportHealthReport;
    }>('post', '/api/ingest', { file_path: filePath, table_name: tableName, sheet_name: sheetName });
  }, [request]);

  const ingestUpload = useCallback(async (file: File, tableName?: string, sheetName?: string) => {
    const formData = new FormData();
    formData.append('file', file);
    if (tableName) formData.append('table_name', tableName);
    if (sheetName) formData.append('sheet_name', sheetName);

    return request<{
      success: boolean;
      table_name: string;
      row_count: number;
      columns: Array<{ name: string; type: string }>;
      sample_rows: Record<string, unknown>[];
      health_report?: ImportHealthReport;
    }>('post', '/api/ingest/upload', formData);
  }, [request]);

  const listTables = useCallback(async () => {
    return request<{ tables: string[] }>('get', '/api/tables');
  }, [request]);

  const getSchema = useCallback(async (tableName: string) => {
    return request<{ schema: Array<{ name: string; type: string }> }>('get', `/api/tables/${encodeURIComponent(tableName)}/schema`);
  }, [request]);

  const listSampleDatasets = useCallback(async () => {
    return request<{ datasets: string[] }>('get', '/api/sample-datasets');
  }, [request]);

  const loadSampleDataset = useCallback(async (filename: string, tableName?: string) => {
    return request<{
      success: boolean;
      table_name: string;
      row_count: number;
      columns: Array<{ name: string; type: string }>;
      sample_rows: Record<string, unknown>[];
      health_report?: ImportHealthReport;
    }>('post', '/api/sample-datasets/load', { filename, table_name: tableName });
  }, [request]);

  return { ingestFile, ingestUpload, listTables, getSchema, listSampleDatasets, loadSampleDataset };
}

export function useNLToSQL() {
  const { request } = useApi();

  const generateSQL = useCallback(async (question: string, activeTables: string[], maxRows?: number) => {
    return request<{
      success: boolean;
      sql: string;
      rows: Record<string, unknown>[];
      columns: string[];
      execution_ms: number;
      retries: number;
      ml_summary?: string;
      interpreted_as?: string;
      data_period?: string;
    }>('post', '/api/nl2sql', { question, active_tables: activeTables, max_rows: maxRows });
  }, [request]);

  const executeQuery = useCallback(async (sql: string) => {
    return request<{ success: boolean; sql: string; rows: Record<string, unknown>[] }>('post', '/api/query', { sql });
  }, [request]);

  const explainSQL = useCallback(async (sql: string) => {
    return request<{
      success: boolean;
      tables: string[];
      steps: Array<{ step: string; hinglish: string; english: string }>;
      line_explanations: Array<{ clause: string; sql_fragment: string; hinglish: string; english: string }>;
      summary_hinglish: string;
      summary_english: string;
    }>('post', '/api/explain', { sql });
  }, [request]);

  return { generateSQL, executeQuery, explainSQL };
}

export function useInsights() {
  const { request } = useApi();

  const generateInsights = useCallback(async (
    rows: Record<string, unknown>[],
    question: string,
    currency: string = 'INR',
    exportFormat: 'none' | 'pdf' | 'xlsx' | 'csv' = 'none'
  ) => {
    return request<{
      success: boolean;
      chart_spec: Record<string, unknown>;
      kpi_cards: Array<{
        id: string;
        title: string;
        value: string;
        subtitle: string;
        type: string;
        icon: string;
        trend: string;
      }>;
      insights: string[];
      export_path?: string;
      export_filename?: string;
    }>('post', '/api/insights', { rows, question, currency, export_format: exportFormat });
  }, [request]);

  return { generateInsights };
}

export function useAsistent() {
  const { request } = useApi();

  const chat = useCallback(async (message: string, context?: Record<string, unknown>) => {
    return request<{
      success: boolean;
      tier: string;
      result: Record<string, unknown> | null;
      error?: string;
      execution_ms: number;
    }>('post', '/api/asistent/chat', { message, context });
  }, [request]);

  const triggerGuide = useCallback(async (
    targetAgentId: string,
    stepTitle: string,
    instruction: string,
    highlightStyle: 'circle' | 'box' | 'arrow' = 'circle'
  ) => {
    return request<{ success: boolean; rendered: boolean }>('post', '/api/asistent/guide', {
      target_agent_id: targetAgentId,
      step_title: stepTitle,
      instruction,
      highlight_style: highlightStyle,
    });
  }, [request]);

  const voice = useCallback(async (audioBase64: string, language: string = 'auto') => {
    return request<{
      success: boolean;
      transcript: string;
      fast_path_action?: string;
      language: string;
      confidence: number;
      error_code?: string | null;
      route_result: Record<string, unknown>;
    }>('post', '/api/asistent/voice', { audio_base64: audioBase64, language });
  }, [request]);

  const uia = useCallback(async (
    windowTitleRegex: string,
    action: string,
    controlName?: string,
    text?: string
  ) => {
    return request<{
      success: boolean;
      tier?: string;
      matched_control?: string;
      bounds: Record<string, number>;
      control_info?: Record<string, unknown>;
      guide_only?: boolean;
      error?: string;
    }>('post', '/api/asistent/uia', { window_title_regex: windowTitleRegex, action, control_name: controlName, text });
  }, [request]);

  const listWindows = useCallback(async () => {
    return request<{ windows: Array<{ title: string; pid: number; bounds: Record<string, number> }> }>('get', '/api/asistent/uia/windows');
  }, [request]);

  const setMode = useCallback(async (mode: 'guide' | 'approve' | 'handsfree') => {
    return request<{ success: boolean; mode: string }>('post', '/api/asistent/mode', {
      mode,
      confirmed: true,
      source: 'ui',
    });
  }, [request]);

  const wakeSpot = useCallback(async (audioBase64: string, language: 'auto' | 'en' | 'hi' = 'auto') => {
    return request<{
      success: boolean;
      woken: boolean;
      transcript: string;
      inline_command?: string;
    }>('post', '/api/asistent/wake-spot', { audio_base64: audioBase64, language });
  }, [request]);

  const routeIntent = useCallback(async (
    text: string,
    opts?: {
      input_source?: 'typed' | 'microphone' | 'wake_word' | 'shortcut';
      lang?: string;
      session_id?: string;
      operation_id?: string;
      planner_mode?: 'bounded' | 'legacy';
    },
  ) => {
    return request<{
      success: boolean;
      role?: 'owner' | 'staff';
      ai_used?: 'local' | 'ollama' | 'gemini';
      model_used?: string;
      effective_provider?: 'local' | 'ollama' | 'gemini';
      fallback_to_local?: boolean;
      fallback_reason?: string;
      operation_id?: string;
      execution_status?: string;
      cancelled?: boolean;
      command_class?: string;
      risk_category?: number;
      error_code?: string | null;
      tool_name?: string;
      spoken_confirm_allowed?: boolean;
      allow_ai_fallback?: boolean;
      draft_preview?: PurchaseListDraft | null;
      confirmation_token?: {
        operation_id: string;
        draft_revision: number;
        target_id: string;
      } | null;
      intent_type: 'READ' | 'WRITE' | 'CONTROL' | 'UNKNOWN';
      sub_intent: string;
      target_screen?: string;
      target_id?: string;
      risk?: 'safe_read_nav' | 'write_confirm';
      allowed_roles?: ('owner' | 'staff')[];
      ui_plan?: Array<{
        target_id: string;
        action: 'click' | 'scroll' | 'fill' | 'focus' | 'prefill_confirm' | 'submit';
        risk: 'safe_read_nav' | 'write_confirm';
        allowed_roles: ('owner' | 'staff')[];
        label: string;
        hinglish_label: string;
        payload?: Record<string, unknown>;
      }>;
      clean_text: string;
      requires_confirmation: boolean;
      message?: string;
      clarification_options?: ClarificationOption[];
      patch?: {
        customer?: string;
        amount?: number;
        entry_type?: 'debit' | 'credit';
        note?: string;
        replace_from?: string;
        replace_to?: string;
        op?: 'set_quantity' | 'remove_item' | 'set_payment' | 'set_customer' | 'replace_party';
        quantity?: number;
        from_quantity?: number;
        item?: string;
        line?: number;
        payment_mode?: string;
      };
    }>('post', '/api/intent/route', { text, planner_mode: 'bounded', session_id: getWindowSessionId(), ...(opts || {}) });
  }, [request]);

  const cancelAssistant = useCallback(async (opts?: { session_id?: string; clear_memory?: boolean; operation_id?: string }) => {
    return request<{ success: boolean }>('post', '/api/assistant/cancel', { session_id: getWindowSessionId(), ...(opts || {}) });
  }, [request]);

  const syncAssistantDraft = useCallback(async (payload: {
    session_id?: string;
    kind: 'billing' | 'khata' | 'purchase_list' | 'clear' | 'clear_purchase_list';
    draft_id?: string;
    client_seq?: number;
    data?: Record<string, unknown>;
  }) => {
    return request<{ success: boolean; accepted?: boolean; draft_id?: string; revision?: number }>('post', '/api/assistant/draft', {
      session_id: getWindowSessionId(),
      ...payload,
    });
  }, [request]);

  const confirmAssistant = useCallback(async (payload: {
    session_id?: string;
    operation_id?: string;
    draft_id?: string;
    draft_revision?: number;
    input_source?: 'typed' | 'microphone' | 'wake_word' | 'shortcut';
  }) => {
    return request<{ success: boolean; authorized: boolean; error_code?: string }>('post', '/api/assistant/confirm', {
      session_id: getWindowSessionId(),
      ...payload,
    });
  }, [request]);

  const getMode = useCallback(async () => {
    return request<{ mode: 'guide' | 'approve' | 'handsfree' }>('get', '/api/asistent/mode');
  }, [request]);

  const approvalResponse = useCallback(async (decision: 'approved' | 'cancelled' | 'switch_to_guide') => {
    return request<{ success: boolean; decision: string }>('post', '/api/asistent/approval', { decision });
  }, [request]);

  const takeoverStatus = useCallback(async () => {
    return request<{ triggered: boolean; reason?: string; automating: boolean }>('get', '/api/asistent/takeover/status');
  }, [request]);

  const takeoverReset = useCallback(async () => {
    return request<{ success: boolean }>('post', '/api/asistent/takeover/reset');
  }, [request]);

  const listSkills = useCallback(async () => {
    return request<{
      skills: Array<{ name: string; description: string }>;
      recent_executions: Array<{ skill_name: string; duration_ms: number; local_mode: boolean; success: boolean }>;
    }>('get', '/api/skills');
  }, [request]);

  const getCapabilities = useCallback(async () => {
    return request<{
      resolved?: { effective_features?: Record<string, boolean> };
      owner_switches?: Record<string, boolean>;
    }>('get', '/api/system/capabilities');
  }, [request]);

  return {
    chat,
    triggerGuide,
    voice,
    uia,
    listWindows,
    setMode,
    getMode,
    approvalResponse,
    takeoverStatus,
    takeoverReset,
    listSkills,
    routeIntent,
    cancelAssistant,
    syncAssistantDraft,
    confirmAssistant,
    wakeSpot,
    getCapabilities,
  };
}

export interface PurchaseDraftItem {
  product_id: number;
  product_name: string;
  current_stock: number;
  suggested_qty: number;
  unit: string;
  avg_daily_sold: number;
  days_of_stock_left?: number | null;
  lead_time_days?: number;
  cover_days?: number;
  note?: string;
}

export interface PurchaseListDraft {
  draft_id: string;
  kind: 'purchase_list';
  unsaved: boolean;
  mixed_units?: boolean;
  assumptions?: string;
  lead_time_days?: number;
  cover_days?: number;
  items: PurchaseDraftItem[];
  product_ids?: number[];
}

export interface ClarificationOption {
  index: number;
  stable_id: string;
  label: string;
  kind: string;
  payload?: Record<string, unknown>;
}

/** "1. " in front of a choice, but not in front of an amount: "2. 3 packets" would read as two or three. */
export const numbered = (o: ClarificationOption) => (o.kind === 'quantity' ? '' : `${o.index}. `);

/** Per-window isolated conversation ID so two open windows never share pending approvals or memory. */
export function getWindowSessionId(): string {
  const KEY = 'dukaan_sarthi_window_session_v1';
  try {
    let id = window.sessionStorage.getItem(KEY);
    if (!id) {
      id = `win_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
      window.sessionStorage.setItem(KEY, id);
    }
    return id;
  } catch {
    return 'win_fallback';
  }
}

export function usePrivacy() {
  const { request } = useApi();

  const getStatus = useCallback(async () => {
    return request<{
      local_mode_enabled: boolean;
      network_access: string;
      default_providers: { llm: string; vision: string; stt: string };
    }>('get', '/api/privacy/status');
  }, [request]);

  const setLocalMode = useCallback(async (enabled: boolean) => {
    return request<{ success: boolean; local_mode: boolean }>('post', '/api/privacy/local-mode', { enabled });
  }, [request]);

  return { getStatus, setLocalMode };
}

export function useExports() {
  const downloadExport = useCallback(async (filename: string) => {
    const response = await fetch(`${API_BASE}/api/exports/${encodeURIComponent(filename)}`);
    if (!response.ok) throw new Error('Download failed');

    const blob = await response.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    window.URL.revokeObjectURL(url);
    document.body.removeChild(a);
  }, []);

  return { downloadExport };
}

export function useHealth() {
  const { request } = useApi();

  const checkHealth = useCallback(async () => {
    return request<{
      status: string;
      version: string;
      local_mode: boolean;
      submission_mode?: boolean;
      skills_count?: number;
      shop_scope?: string;
      restore_outcome?: 'completed' | 'rolled_back' | 'discarded' | null;
      detail?: string;
    }>('get', '/health');
  }, [request]);

  return { checkHealth };
}

export interface MLAlert {
  severity: 'critical' | 'high' | 'medium';
  category: string;
  title: string;
  detail: string;
  product: string;
  kyun?: string;
}

export interface MLReorderSuggestion {
  product_name: string;
  current_stock: number;
  daily_velocity: number;
  days_until_stockout: number;
  recommended_reorder_qty: number;
  urgency: string;
}

export interface MLOverduePayment {
  invoice_no: string;
  party: string;
  due_days: number;
  due_amount: number;
  severity: string;
  whatsapp_message?: string;
  whatsapp_url?: string;
}

export interface MLMorningBriefing {
  headline: string;
  latest_date: string;
  latest_day_sales: number;
  total_overdue_amount: number;
  critical_alerts: number;
  whatsapp_message: string;
  whatsapp_url: string;
}

export interface MLAlertsResponse {
  success: boolean;
  alerts: MLAlert[];
  reorder_suggestions: MLReorderSuggestion[];
  overdue_payments: MLOverduePayment[];
  counts: { critical: number; high: number; medium: number };
  morning_briefing?: MLMorningBriefing;
}

export interface MLForecastPrediction {
  product_name: string;
  predicted_units: number;
  predicted_sales: number;
  seasonal_avg_units: number;
  recent_3m_avg_units: number;
  confidence_pct: number;
  used_prior_year_seasonality: boolean;
}

export interface MLForecastResponse {
  success: boolean;
  target_month: number;
  target_month_name: string;
  months_analyzed: number;
  predictions: MLForecastPrediction[];
  summary: string;
}

export interface MLPricingSuggestion {
  product_name: string;
  action: 'increase' | 'decrease' | 'hold';
  current_price: number;
  suggested_price: number;
  change_pct: number;
  mrp?: number | null;
  cost_price?: number | null;
  projected_profit_per_unit?: number | null;
  projected_margin_pct?: number | null;
  mrp_note?: string;
  daily_velocity: number;
  demand_growth_pct: number;
  days_of_supply: number | null;
  current_stock: number | null;
  reason: string;
  kyun?: string;
}

export interface MLPricingResponse {
  success: boolean;
  suggestions: MLPricingSuggestion[];
  counts: { increase: number; decrease: number; hold: number };
  summary: string;
}

export interface MLSegmentsResponse {
  success: boolean;
  segments: Array<Record<string, unknown>>;
  summary: string;
}

export interface MLBasketResponse {
  success: boolean;
  pairs: Array<Record<string, unknown>>;
  summary: string;
}

export function useML() {
  const { request } = useApi();

  const getAlerts = useCallback(async (tableName: string) => {
    return request<MLAlertsResponse>('get', `/api/ml/alerts/${encodeURIComponent(tableName)}`);
  }, [request]);

  const forecast = useCallback(async (tableName: string, targetMonth?: number, question?: string, topN = 10) => {
    return request<MLForecastResponse>('post', '/api/ml/forecast', {
      table_name: tableName,
      target_month: targetMonth ?? null,
      question: question ?? null,
      top_n: topN,
    });
  }, [request]);

  const getPricing = useCallback(async (tableName: string) => {
    return request<MLPricingResponse>('get', `/api/ml/pricing/${encodeURIComponent(tableName)}`);
  }, [request]);

  const getSegments = useCallback(async (tableName: string) => {
    return request<MLSegmentsResponse>('get', `/api/ml/segments/${encodeURIComponent(tableName)}`);
  }, [request]);

  const getBasket = useCallback(async (tableName: string) => {
    return request<MLBasketResponse>('get', `/api/ml/basket/${encodeURIComponent(tableName)}`);
  }, [request]);

  const getFestivals = useCallback(async (tableName: string, targetMonth?: number) => {
    const q = targetMonth ? `?target_month=${targetMonth}` : '';
    return request<{ success: boolean; target_month: number; festival: string; plans: Array<Record<string, unknown>>; summary: string }>(
      'get',
      `/api/ml/festivals/${encodeURIComponent(tableName)}${q}`
    );
  }, [request]);

  const getClearance = useCallback(async (tableName: string) => {
    return request<{ success: boolean; combos: Array<Record<string, unknown>>; summary: string }>(
      'get',
      `/api/ml/clearance/${encodeURIComponent(tableName)}`
    );
  }, [request]);

  const getGST = useCallback(async (tableName: string) => {
    return request<{ success: boolean; slabs: Array<Record<string, unknown>>; totals: Record<string, number>; summary: string }>(
      'get',
      `/api/ml/gst/${encodeURIComponent(tableName)}`
    );
  }, [request]);

  const getUdhaar = useCallback(async (tableName: string) => {
    return request<{
      success: boolean;
      customers: Array<Record<string, unknown>>;
      buckets: Record<string, { count: number; amount: number }>;
      total_overdue_amount: number;
      estimated_30d_cash_in: number;
      scoring_note: string;
      summary: string;
    }>('get', `/api/ml/udhaar/${encodeURIComponent(tableName)}`);
  }, [request]);

  return { getAlerts, forecast, getPricing, getSegments, getBasket, getFestivals, getClearance, getGST, getUdhaar };
}

export interface DashboardSummaryResponse {
  success: boolean;
  todays_sales_paise: number;
  todays_sales_formatted: string;
  todays_bills_count: number;
  cash_in_galla_paise: number;
  cash_in_galla_formatted: string;
  pending_udhaar_paise: number;
  pending_udhaar_formatted: string;
  critical_low_stock_count: number;
  recent_activity: Array<{
    kind: 'bill' | 'khata' | 'daybook';
    title: string;
    subtitle: string;
    amount_formatted: string;
    created_at: number;
  }>;
}

export function useDashboardSummary() {
  const { request } = useApi();

  const getSummary = useCallback(async (tableName?: string) => {
    const q = tableName ? `?table=${encodeURIComponent(tableName)}` : '';
    return request<DashboardSummaryResponse>('get', `/api/dashboard/summary${q}`);
  }, [request]);

  return { getSummary };
}

export function useBilling() {
  const { request } = useApi();

  const getCatalog = useCallback(async (tableName?: string) => {
    const q = tableName ? `?table=${encodeURIComponent(tableName)}` : '';
    return request<{ success: boolean; items: CatalogItem[] }>('get', `/api/bills/catalog${q}`);
  }, [request]);

  const listBills = useCallback(async (limit = 50) => {
    return request<{ success: boolean; bills: Bill[] }>('get', `/api/bills?limit=${limit}`);
  }, [request]);

  const buildDraft = useCallback(async (text: string, activeTable?: string) => {
    return request<{ success: boolean } & BillDraft>('post', '/api/bills/draft', { text, active_table: activeTable });
  }, [request]);

  const commitBill = useCallback(async (payload: BillCommitRequest) => {
    return request<{ success: boolean } & BillSaved>('post', '/api/bills/commit', payload);
  }, [request]);

  return { getCatalog, listBills, buildDraft, commitBill };
}

export type AiProvider = 'local' | 'ollama' | 'gemini';

export interface AiConfigResponse {
  success: boolean;
  ai_provider: AiProvider;
  effective_provider: AiProvider;
  ollama_model?: string;
  preferred_ollama_model?: string;
  ollama_host?: string;
  ollama_allowed?: boolean;
  strict_offline?: boolean;
  local_mode?: boolean;
  submission_mode?: boolean;
  has_key: boolean;
  masked_key: string;
  privacy_notice?: string;
}

export interface OllamaStatusResponse {
  status: string;
  allowed: boolean;
  available: boolean;
  probed: boolean;
  local_host: string;
  models: string[];
  eligible_models: string[];
  preferred_model: string | null;
  selected_model?: string;
  error_kind?: string | null;
  error?: string;
}

export interface CommandCheatCategory {
  category: string;
  title: string;
  examples: string[];
}

export function useAiConfig() {
  const { request } = useApi();

  const getAiConfig = useCallback(async () => {
    return request<AiConfigResponse>('get', '/api/ai/config');
  }, [request]);

  const setAiConfig = useCallback(async (payload: {
    ai_provider: AiProvider;
    api_key?: string;
    clear_key?: boolean;
    ollama_model?: string;
    strict_offline?: boolean;
  }) => {
    return request<AiConfigResponse>('post', '/api/ai/config', payload);
  }, [request]);

  const getOllamaStatus = useCallback(async (probe = false) => {
    return request<OllamaStatusResponse>('get', `/api/ollama/status?probe=${probe ? 1 : 0}`);
  }, [request]);

  const getCommandCheatSheet = useCallback(async () => {
    return request<{ success: boolean; categories: CommandCheatCategory[] }>('get', '/api/intent/commands');
  }, [request]);

  return { getAiConfig, setAiConfig, getOllamaStatus, getCommandCheatSheet };
}
