import React, { useMemo, useRef, useState } from 'react';
import ReactECharts from 'echarts-for-react';
import {
  FiAlertTriangle,
  FiBarChart2,
  FiBell,
  FiDatabase,
  FiDownload,
  FiFileText,
  FiPackage,
  FiPlay,
  FiRefreshCw,
  FiTrendingUp,
  FiUploadCloud,
} from 'react-icons/fi';
import { ImportHealthReport, MLAlertsResponse, MLPricingResponse } from '../../hooks/useApi';

export interface ColumnInfo {
  name: string;
  type: string;
}

export interface KpiCard {
  id: string;
  title: string;
  value: string;
  subtitle: string;
  type: string;
  icon: string;
  trend: string;
}

export interface DashboardProps {
  activeView: 'dashboard' | 'data' | 'insights';
  tables: string[];
  selectedTable: string;
  onSelectTable: (table: string) => void;
  tableSchema: ColumnInfo[];
  sampleRows: Record<string, unknown>[];
  sampleDatasets: string[];
  onLoadSample: (filename: string) => Promise<void>;
  onUploadFile: (file: File) => Promise<void>;
  onIngestLocalPath: (filePath: string) => Promise<void>;
  question: string;
  onQuestionChange: (q: string) => void;
  onRunQuestion: (q?: string) => Promise<void>;
  sql: string;
  executionMs: number | null;
  queryRows: Record<string, unknown>[];
  chartSpec: Record<string, unknown> | null;
  kpiCards: KpiCard[];
  insights: string[];
  onExport: (format: 'pdf' | 'xlsx' | 'csv') => Promise<void>;
  loading: boolean;
  error: string | null;
  alertsData?: MLAlertsResponse | null;
  pricingData?: MLPricingResponse | null;
  interpretedAs?: string | null;
  dataPeriod?: string | null;
  healthReport?: ImportHealthReport | null;
  explainData?: {
    tables: string[];
    steps: Array<{ step: string; hinglish: string; english: string }>;
    line_explanations: Array<{ clause: string; sql_fragment: string; hinglish: string; english: string }>;
    summary_hinglish: string;
    summary_english: string;
  } | null;
  onSamjhao?: () => Promise<void>;
  onRunForecast?: (targetMonth?: number) => Promise<void>;
  onRunPricing?: () => Promise<void>;
  onRunSegments?: () => Promise<void>;
  onRunBasket?: () => Promise<void>;
  onRunFestivals?: () => Promise<void>;
  onRunClearance?: () => Promise<void>;
  onRunGST?: () => Promise<void>;
  onRunUdhaar?: () => Promise<void>;
  isStaff?: boolean;
  submissionMode?: boolean;
}

const SAMPLE_LABELS: Record<string, string> = {
  'general_store_sales.csv': 'General Store',
  'supermart_2yr_sales.csv': '2-Yr Supermart',
  'supermart_large_sales.csv': 'Large Supermart',
  'inventory.xlsx': 'Inventory',
  'sales_data.csv': 'Sample Sales',
  'tally_export.csv': 'Tally Export',
};

const EXAMPLE_QUESTIONS = [
  'Total sales by category',
  'Top selling products',
  'Show low stock alerts',
  'GST summary',
  'Daily sales trend',
  'Average margin by product',
];

export const Dashboard: React.FC<DashboardProps> = ({
  activeView,
  tables,
  selectedTable,
  onSelectTable,
  tableSchema,
  sampleRows,
  sampleDatasets,
  onLoadSample,
  onUploadFile,
  onIngestLocalPath,
  question,
  onQuestionChange,
  onRunQuestion,
  sql,
  executionMs,
  queryRows,
  chartSpec,
  kpiCards,
  insights,
  onExport,
  loading,
  error,
  alertsData,
  pricingData,
  interpretedAs,
  dataPeriod,
  healthReport,
  explainData,
  onSamjhao,
  onRunForecast,
  onRunPricing,
  onRunSegments,
  onRunBasket,
  onRunFestivals,
  onRunClearance,
  onRunGST,
  onRunUdhaar,
  isStaff = false,
  submissionMode = true,
}) => {
  const [dragActive, setDragActive] = useState(false);
  const [chartOverride, setChartOverride] = useState<'auto' | 'bar' | 'line' | 'pie'>('auto');
  const [showSql, setShowSql] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const effectiveChartOption = useMemo(() => {
    if (!chartSpec) return null;
    if (chartOverride === 'auto') return chartSpec;
    const cloned = JSON.parse(JSON.stringify(chartSpec)) as Record<string, unknown>;
    const series = cloned.series as Array<Record<string, unknown>> | undefined;
    if (Array.isArray(series) && series.length > 0 && series[0].type !== 'gauge') {
      if (chartOverride === 'pie') {
        const xAxis = cloned.xAxis as { data?: string[] } | undefined;
        const labels = xAxis?.data || [];
        const vals = (series[0].data as number[]) || [];
        return {
          tooltip: { trigger: 'item' },
          legend: { show: true, bottom: '4%', textStyle: { color: '#a1a1aa' } },
          series: [
            {
              type: 'pie',
              radius: ['40%', '70%'],
              data: labels.map((name, idx) => ({ name, value: vals[idx] ?? 0 })),
            },
          ],
        };
      }
      series.forEach((s) => {
        s.type = chartOverride;
      });
    }
    return cloned;
  }, [chartSpec, chartOverride]);

  const handleDrop = async (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragActive(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      await onUploadFile(file);
    }
  };

  const handlePickElectronFile = async () => {
    if (window.dukaanAPI?.isElectron) {
      const chosen = await window.dukaanAPI.openFileDialog();
      if (chosen) {
        await onIngestLocalPath(chosen);
        return;
      }
    }
    fileInputRef.current?.click();
  };

  const hasQueryResult = Boolean(sql);
  const displayRows = hasQueryResult ? queryRows : sampleRows;
  const rawDisplayCols = displayRows.length > 0 ? Object.keys(displayRows[0]) : tableSchema.map((c) => c.name);
  const displayCols = isStaff ? rawDisplayCols.filter((c) => !/cost|profit|margin/i.test(c)) : rawDisplayCols;

  return (
    <div className="space-y-6">
      {error && (
        <div className="animate-error-shake flex items-center gap-2 rounded-xl border border-red-400/50 bg-red-50/90 dark:bg-red-500/10 backdrop-blur-md px-4 py-3 text-sm text-red-700 dark:text-red-300">
          <FiAlertTriangle className="shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {(activeView === 'dashboard' || activeView === 'data') && (
        <section className="glass-card rounded-2xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <FiDatabase className="text-brand-500" />
              <h2 className="text-base font-semibold">Data Sources</h2>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-full border border-amber-300 bg-amber-50 px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-800 dark:border-amber-500/40 dark:bg-amber-500/15 dark:text-amber-300">
                Demo data
              </span>
              {sampleDatasets.map((ds) => (
                <button
                  key={ds}
                  type="button"
                  disabled={loading}
                  onClick={() => void onLoadSample(ds)}
                  className="btn-secondary py-1.5 px-3 text-xs"
                >
                  {SAMPLE_LABELS[ds] ?? ds}
                </button>
              ))}
            </div>
          </div>

          <div
            data-agent-id="drop-zone"
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={(e) => void handleDrop(e)}
            className={dragActive ? 'drop-zone-active' : 'drop-zone'}
          >
            <input
              ref={fileInputRef}
              data-agent-id="file-input"
              type="file"
              accept=".csv,.xlsx,.xls"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void onUploadFile(f);
              }}
            />
            <FiUploadCloud className="mx-auto mb-2 h-8 w-8 text-brand-500" />
            <p className="text-sm font-medium">
              Drop Excel, CSV, or Tally exports here
            </p>
            <p className="mt-1 text-xs text-slate-500 dark:text-surface-400">
              Auto-detects headers, cleans ₹ / $ symbols, normalizes dates, and stays 100% offline.
            </p>
            <button
              type="button"
              data-agent-id="ingest-btn"
              onClick={() => void handlePickElectronFile()}
              className="btn-primary mt-3 py-2 px-4 text-xs"
            >
              Browse Spreadsheet
            </button>
          </div>

          {tables.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <div className="flex items-center gap-2" data-agent-id="table-list">
                <span className="text-xs font-medium text-slate-600 dark:text-surface-400">Active Table:</span>
                <select
                  data-agent-id="ingest-table-select"
                  value={selectedTable}
                  onChange={(e) => onSelectTable(e.target.value)}
                  className="input-field py-1.5 px-3 w-auto text-xs"
                >
                  {tables.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
                {tableSchema.length > 0 && (
                  <span className="badge-brand">{tableSchema.length} columns</span>
                )}
              </div>

              <button
                type="button"
                data-agent-id="refresh-data"
                onClick={() => void onRunQuestion()}
                className="btn-ghost text-xs"
              >
                <FiRefreshCw />
                Refresh
              </button>
            </div>
          )}
          {healthReport && healthReport.warnings.length > 0 && (
            <div
              data-agent-id="import-health-banner"
              className="rounded-xl border border-amber-300 bg-amber-50/90 px-3.5 py-2.5 text-xs text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200"
            >
              <span className="font-semibold">Import Health Check:</span>{' '}
              {healthReport.warnings.join(' · ')}
            </div>
          )}
        </section>
      )}

      {(activeView === 'dashboard' || activeView === 'insights') &&
        alertsData &&
        (alertsData.alerts.length > 0 || alertsData.overdue_payments.length > 0) && (
          <section
            data-agent-id="smart-alerts-panel"
            className="glass-card rounded-2xl p-5 space-y-4 border-l-4 border-l-amber-500"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <FiBell className="text-amber-500" />
                <h2 className="text-base font-semibold">Smart Alerts &amp; Action Warnings</h2>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs font-medium">
                {alertsData.counts.critical > 0 && (
                  <span className="rounded-full bg-red-100 text-red-700 px-2.5 py-0.5 dark:bg-red-500/20 dark:text-red-300">
                    {alertsData.counts.critical} Critical
                  </span>
                )}
                {alertsData.counts.high > 0 && (
                  <span className="rounded-full bg-amber-100 text-amber-800 px-2.5 py-0.5 dark:bg-amber-500/20 dark:text-amber-300">
                    {alertsData.counts.high} High
                  </span>
                )}
                {alertsData.counts.medium > 0 && (
                  <span className="rounded-full bg-blue-100 text-blue-700 px-2.5 py-0.5 dark:bg-brand-500/20 dark:text-brand-300">
                    {alertsData.counts.medium} Medium
                  </span>
                )}
              </div>
            </div>

            {alertsData.morning_briefing && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-blue-200 bg-blue-50/90 px-3.5 py-2.5 text-xs text-blue-950 dark:border-brand-500/30 dark:bg-brand-500/10 dark:text-brand-100">
                <span className="font-medium">{alertsData.morning_briefing.headline}</span>
                <a
                  href={alertsData.morning_briefing.whatsapp_url}
                  target="_blank"
                  rel="noreferrer"
                  className="rounded-lg bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-700 transition-colors shrink-0"
                >
                  WhatsApp Briefing
                </a>
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2.5">
              {alertsData.alerts.slice(0, 6).map((alert, idx) => {
                const badgeClass =
                  alert.severity === 'critical'
                    ? 'border-red-300 bg-red-50 text-red-900 dark:border-red-500/40 dark:bg-red-500/10 dark:text-red-200'
                    : alert.severity === 'high'
                    ? 'border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200'
                    : 'border-blue-200 bg-blue-50 text-blue-900 dark:border-brand-500/30 dark:bg-brand-500/10 dark:text-brand-200';
                return (
                  <div key={idx} className={`rounded-xl border p-3 text-xs space-y-1 ${badgeClass}`}>
                    <div className="font-semibold flex items-center justify-between gap-2">
                      <span>{alert.title}</span>
                      <span className="uppercase text-[10px] opacity-80">{alert.severity}</span>
                    </div>
                    <p className="opacity-90 leading-relaxed">{alert.detail}</p>
                    {alert.kyun && (
                      <p className="text-[11px] opacity-80 italic">
                        <span className="font-semibold not-italic">Kyun?</span> {alert.kyun}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>

            {(alertsData.reorder_suggestions.length > 0 || alertsData.overdue_payments.length > 0) && (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 pt-1">
                {alertsData.reorder_suggestions.length > 0 && (
                  <div className="rounded-xl border border-blue-100 bg-slate-50/80 p-3 dark:border-surface-800 dark:bg-surface-950/60">
                    <h3 className="text-xs font-semibold mb-2 flex items-center gap-1.5">
                      <FiPackage className="text-brand-500" />
                      Smart Reorder Suggestions
                    </h3>
                    <div className="overflow-x-auto max-h-44">
                      <table className="data-table text-xs">
                        <thead>
                          <tr>
                            <th>Product</th>
                            <th>Stock</th>
                            <th>Days Left</th>
                            <th>Reorder Qty</th>
                          </tr>
                        </thead>
                        <tbody>
                          {alertsData.reorder_suggestions.slice(0, 6).map((r) => (
                            <tr key={r.product_name}>
                              <td className="font-medium">{r.product_name}</td>
                              <td>{r.current_stock}</td>
                              <td>{r.days_until_stockout}d</td>
                              <td className="font-semibold text-brand-600 dark:text-brand-400">+{r.recommended_reorder_qty}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}

                {alertsData.overdue_payments.length > 0 && (
                  <div className="rounded-xl border border-red-200/80 bg-red-50/40 p-3 dark:border-red-500/20 dark:bg-red-950/20">
                    <h3 className="text-xs font-semibold mb-2 flex items-center gap-1.5 text-red-700 dark:text-red-300">
                      <FiAlertTriangle />
                      Long-Overdue Customer Payments
                    </h3>
                    <div className="overflow-x-auto max-h-44">
                      <table className="data-table text-xs">
                        <thead>
                          <tr>
                            <th>Invoice</th>
                            <th>Party</th>
                            <th>Due Days</th>
                            <th>Amount</th>
                            <th>Action</th>
                          </tr>
                        </thead>
                        <tbody>
                          {alertsData.overdue_payments.slice(0, 6).map((p, i) => (
                            <tr key={`${p.invoice_no}-${i}`}>
                              <td>{p.invoice_no}</td>
                              <td className="font-medium">{p.party}</td>
                              <td className="text-red-600 dark:text-red-400 font-semibold">{p.due_days}d</td>
                              <td>₹{p.due_amount.toLocaleString('en-IN')}</td>
                              <td>
                                {p.whatsapp_url && (
                                  <a
                                    href={p.whatsapp_url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-block rounded bg-emerald-600 px-2 py-0.5 text-[10px] font-semibold text-white hover:bg-emerald-700"
                                  >
                                    WhatsApp
                                  </a>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>
            )}
          </section>
        )}

      {(activeView === 'dashboard' || activeView === 'insights') && (
        <section className="glass-card rounded-2xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <FiBarChart2 className="text-brand-500" />
              <h2 className="text-base font-semibold">Ask Your Business Data (English or Hinglish)</h2>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <select
                data-agent-id="chart-type-select"
                value={chartOverride}
                onChange={(e) => setChartOverride(e.target.value as 'auto' | 'bar' | 'line' | 'pie')}
                className="input-field py-1.5 px-2.5 w-auto text-xs"
              >
                <option value="auto">Auto Chart</option>
                <option value="bar">Bar Chart</option>
                <option value="line">Line Chart</option>
                <option value="pie">Pie Chart</option>
              </select>

              <button
                type="button"
                data-agent-id="export-pdf"
                disabled={displayRows.length === 0 || loading}
                onClick={() => void onExport('pdf')}
                className="btn-secondary py-1.5 px-3 text-xs"
              >
                <FiFileText />
                Export PDF
              </button>
              <button
                type="button"
                data-agent-id="export-excel"
                disabled={displayRows.length === 0 || loading}
                onClick={() => void onExport('xlsx')}
                className="btn-secondary py-1.5 px-3 text-xs"
              >
                <FiDownload />
                Excel
              </button>
              <button
                type="button"
                data-agent-id="export-csv"
                disabled={displayRows.length === 0 || loading}
                onClick={() => void onExport('csv')}
                className="btn-secondary py-1.5 px-3 text-xs"
              >
                <FiDownload />
                CSV
              </button>
            </div>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void onRunQuestion();
            }}
            className="flex gap-2"
          >
            <input
              type="text"
              data-agent-id="nl-query-input"
              value={question}
              onChange={(e) => onQuestionChange(e.target.value)}
              placeholder="e.g., Top selling products, Low stock alerts, Kul bikri by category..."
              className="input-field flex-1"
            />
            <button
              type="submit"
              data-agent-id="nl-query-btn"
              disabled={loading || tables.length === 0}
              className="btn-primary shrink-0"
            >
              <FiPlay />
              {loading ? 'Running...' : 'Ask'}
            </button>
          </form>

          <div className="flex flex-wrap items-center gap-2" data-agent-id="nl-query-examples">
            {EXAMPLE_QUESTIONS.filter((ex) => !isStaff || !/margin|profit|cost/i.test(ex)).map((ex) => (
              <button
                key={ex}
                type="button"
                disabled={loading || tables.length === 0}
                onClick={() => {
                  onQuestionChange(ex);
                  void onRunQuestion(ex);
                }}
                className="rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs font-medium text-blue-700 hover:bg-blue-100 hover:border-brand-500 dark:border-surface-700/80 dark:bg-surface-900 dark:text-surface-200 dark:hover:border-brand-500 dark:hover:text-brand-400 transition-colors disabled:opacity-50"
              >
                {ex}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-blue-100 dark:border-surface-800/80" data-agent-id="ml-quick-actions">
            <span className="text-xs font-semibold text-slate-500 dark:text-surface-400 flex items-center gap-1 mr-1">
              <FiTrendingUp className="text-brand-500" />
              Statistical Insights:
            </span>
            {onRunForecast && (
              <>
                <button
                  type="button"
                  disabled={loading || !selectedTable}
                  onClick={() => void onRunForecast()}
                  className="rounded-full border border-brand-500/40 bg-brand-500/10 px-3 py-1 text-xs font-semibold text-brand-700 hover:bg-brand-500/20 dark:text-brand-300 transition-colors disabled:opacity-50"
                >
                  Predict Next Month
                </button>
                <button
                  type="button"
                  disabled={loading || !selectedTable}
                  onClick={() => void onRunForecast(3)}
                  className="rounded-full border border-brand-500/40 bg-brand-500/10 px-3 py-1 text-xs font-semibold text-brand-700 hover:bg-brand-500/20 dark:text-brand-300 transition-colors disabled:opacity-50"
                >
                  Predict March Demand
                </button>
              </>
            )}
            {!submissionMode && onRunPricing && !isStaff && (
              <button
                type="button"
                disabled={loading || !selectedTable}
                onClick={() => void onRunPricing()}
                className="rounded-full border border-brand-500/40 bg-brand-500/10 px-3 py-1 text-xs font-semibold text-brand-700 hover:bg-brand-500/20 dark:text-brand-300 transition-colors disabled:opacity-50"
              >
                Supply-Demand Price Optimizer
              </button>
            )}
            {onRunSegments && (
              <button
                type="button"
                disabled={loading || !selectedTable}
                onClick={() => void onRunSegments()}
                className="rounded-full border border-brand-500/40 bg-brand-500/10 px-3 py-1 text-xs font-semibold text-brand-700 hover:bg-brand-500/20 dark:text-brand-300 transition-colors disabled:opacity-50"
              >
                ABC-XYZ Stock
              </button>
            )}
            {onRunBasket && (
              <button
                type="button"
                disabled={loading || !selectedTable}
                onClick={() => void onRunBasket()}
                className="rounded-full border border-brand-500/40 bg-brand-500/10 px-3 py-1 text-xs font-semibold text-brand-700 hover:bg-brand-500/20 dark:text-brand-300 transition-colors disabled:opacity-50"
              >
                Combo Bundles
              </button>
            )}
            {!submissionMode && onRunFestivals && (
              <button
                type="button"
                disabled={loading || !selectedTable}
                onClick={() => void onRunFestivals()}
                className="rounded-full border border-brand-500/40 bg-brand-500/10 px-3 py-1 text-xs font-semibold text-brand-700 hover:bg-brand-500/20 dark:text-brand-300 transition-colors disabled:opacity-50"
              >
                Festival Planner
              </button>
            )}
            {!submissionMode && onRunClearance && (
              <button
                type="button"
                disabled={loading || !selectedTable}
                onClick={() => void onRunClearance()}
                className="rounded-full border border-brand-500/40 bg-brand-500/10 px-3 py-1 text-xs font-semibold text-brand-700 hover:bg-brand-500/20 dark:text-brand-300 transition-colors disabled:opacity-50"
              >
                Dead-Stock Combos
              </button>
            )}
            {onRunGST && (
              <button
                type="button"
                disabled={loading || !selectedTable}
                onClick={() => void onRunGST()}
                className="rounded-full border border-brand-500/40 bg-brand-500/10 px-3 py-1 text-xs font-semibold text-brand-700 hover:bg-brand-500/20 dark:text-brand-300 transition-colors disabled:opacity-50"
              >
                GST Slab Report
              </button>
            )}
            {onRunUdhaar && (
              <button
                type="button"
                disabled={loading || !selectedTable}
                onClick={() => void onRunUdhaar()}
                className="rounded-full border border-brand-500/40 bg-brand-500/10 px-3 py-1 text-xs font-semibold text-brand-700 hover:bg-brand-500/20 dark:text-brand-300 transition-colors disabled:opacity-50"
              >
                Udhaar Risk
              </button>
            )}
          </div>

          {sql && (
            <div className="rounded-xl border border-blue-100 bg-slate-50 p-3 dark:border-surface-800 dark:bg-surface-950/90">
              <div className="flex items-center justify-between text-xs text-slate-500 dark:text-surface-400 mb-1">
                <button type="button" onClick={() => setShowSql((s) => !s)} className="hover:text-slate-800 dark:hover:text-surface-200 font-medium">
                  {showSql ? 'Hide Query Details' : 'View Query Details'}
                </button>
                <div className="flex items-center gap-2">
                  {onSamjhao && !sql.trim().startsWith('--') && (
                    <button
                      type="button"
                      data-agent-id="samjhao-btn"
                      onClick={() => void onSamjhao()}
                      className="rounded-full border border-brand-500/40 bg-brand-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-brand-700 hover:bg-brand-500/20 dark:text-brand-300"
                    >
                      Samjhao (Why?)
                    </button>
                  )}
                  {executionMs !== null && <span className="badge-success">Verified · {executionMs} ms</span>}
                </div>
              </div>
              {showSql && <code className="block font-mono text-xs text-blue-700 dark:text-brand-400 break-all">{sql}</code>}
              {explainData && (
                <div data-agent-id="samjhao-panel" className="mt-2.5 rounded-lg border border-blue-200 bg-white/80 p-3 text-xs space-y-1.5 dark:border-blue-500/30 dark:bg-surface-900/80">
                  <div className="font-semibold text-brand-700 dark:text-brand-300">
                    Samjhao — Step-by-Step Explanation ({explainData.tables.join(', ')}):
                  </div>
                  <ul className="space-y-1 text-[11px] text-slate-700 dark:text-surface-300">
                    {explainData.line_explanations.map((le, idx) => (
                      <li key={idx}>
                        <span className="font-mono font-semibold text-brand-600 dark:text-brand-400">{le.clause}:</span>{' '}
                        {le.hinglish} <span className="opacity-75">({le.english})</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {(interpretedAs || dataPeriod) && (
            <div
              data-agent-id="did-you-mean"
              className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-600 dark:text-surface-400 px-1"
            >
              {interpretedAs && (
                <span>
                  <span className="font-semibold text-brand-600 dark:text-brand-400">Did you mean:</span>{' '}
                  &ldquo;{interpretedAs}&rdquo; — answering based on this interpretation.
                </span>
              )}
              {dataPeriod && (
                <span
                  data-agent-id="data-period-badge"
                  className="rounded-full border border-blue-200 bg-blue-50 px-2.5 py-0.5 font-semibold text-blue-700 dark:border-brand-500/40 dark:bg-brand-500/15 dark:text-brand-300"
                >
                  Data Period: {dataPeriod}
                </span>
              )}
            </div>
          )}

          {(insights.length > 0 || (hasQueryResult && queryRows.length === 0)) && (
            <div
              data-agent-id="inline-direct-answer"
              className="animate-blur-reveal rounded-xl border border-blue-200 bg-blue-50/80 backdrop-blur-md p-3.5 text-xs font-medium text-blue-950 dark:border-brand-500/40 dark:bg-brand-500/15 dark:text-brand-100"
            >
              <span className="font-bold uppercase tracking-wide text-[10px] text-blue-700 dark:text-brand-300 mr-2">
                Answer:
              </span>
              {queryRows.length === 0 && hasQueryResult
                ? 'No matching records found (0 rows) for this query.'
                : insights[0].replace(/\*\*/g, '')}
              {queryRows.length > 0 && (
                <span className="ml-2 text-[11px] opacity-75">
                  ({queryRows.length} items)
                </span>
              )}
            </div>
          )}
          {healthReport && healthReport.warnings.length > 0 && (
            <div
              data-agent-id="import-health-banner"
              className="rounded-xl border border-amber-300 bg-amber-50/90 px-3.5 py-2.5 text-xs text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200"
            >
              <span className="font-semibold">Import Health Check:</span>{' '}
              {healthReport.warnings.join(' · ')}
            </div>
          )}
        </section>
      )}

      {loading && activeView !== 'data' && (
        <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4" aria-label="Loading skeleton">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="glass-card rounded-2xl p-5 space-y-3 animate-pulse">
              <div className="h-3 w-20 rounded bg-blue-200/70 dark:bg-surface-800" />
              <div className="h-7 w-28 rounded bg-blue-200/90 dark:bg-surface-700" />
              <div className="h-2.5 w-32 rounded bg-blue-100/80 dark:bg-surface-800" />
            </div>
          ))}
          {healthReport && healthReport.warnings.length > 0 && (
            <div
              data-agent-id="import-health-banner"
              className="rounded-xl border border-amber-300 bg-amber-50/90 px-3.5 py-2.5 text-xs text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200"
            >
              <span className="font-semibold">Import Health Check:</span>{' '}
              {healthReport.warnings.join(' · ')}
            </div>
          )}
        </section>
      )}

      {!loading && kpiCards.length > 0 && activeView !== 'data' && (
        <section className={`grid grid-cols-1 sm:grid-cols-2 ${kpiCards.length === 4 ? 'xl:grid-cols-4' : 'xl:grid-cols-3'} gap-4`}>
          {kpiCards.map((kpi, idx) => (
            <div
              key={kpi.id}
              data-agent-id="kpi-card"
              onMouseMove={(e) => {
                const r = e.currentTarget.getBoundingClientRect();
                e.currentTarget.style.setProperty('--mx', `${e.clientX - r.left}px`);
                e.currentTarget.style.setProperty('--my', `${e.clientY - r.top}px`);
              }}
              style={{ animationDelay: `${idx * 45}ms` }}
              className="kpi-card animate-blur-reveal"
            >
              <div className="flex items-center justify-between text-xs text-slate-500 dark:text-surface-400">
                <span>{kpi.title}</span>
                <span className="text-lg">{kpi.icon}</span>
              </div>
              <div className="mt-2 text-2xl font-bold text-brand-600 dark:text-brand-400">{kpi.value}</div>
              <div className="mt-1 text-xs text-slate-500 dark:text-surface-500">{kpi.subtitle}</div>
            </div>
          ))}
          {healthReport && healthReport.warnings.length > 0 && (
            <div
              data-agent-id="import-health-banner"
              className="rounded-xl border border-amber-300 bg-amber-50/90 px-3.5 py-2.5 text-xs text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200"
            >
              <span className="font-semibold">Import Health Check:</span>{' '}
              {healthReport.warnings.join(' · ')}
            </div>
          )}
        </section>
      )}

      {activeView !== 'data' && (effectiveChartOption || insights.length > 0) && (
        <section className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="chart-container lg:col-span-2">
            <h3 className="text-sm font-semibold mb-3">Visual Analytics</h3>
            {effectiveChartOption ? (
              <ReactECharts option={effectiveChartOption} style={{ height: 320, width: '100%' }} notMerge />
            ) : (
              <div className="h-64 flex items-center justify-center text-sm text-surface-500">
                Load a dataset and ask a question to render charts.
              </div>
            )}
          </div>

          <div className="glass-card rounded-2xl p-5 space-y-3" data-agent-id="insight-item">
            <h3 className="text-sm font-semibold">Direct Answer & Business Insights</h3>
            {insights.length > 0 ? (
              <ul className="space-y-2.5">
                {insights.map((item, idx) => (
                  <li
                    key={idx}
                    className={
                      idx === 0 && item.startsWith('Direct Answer')
                        ? 'rounded-xl border border-blue-300 bg-blue-50 p-3.5 text-xs font-semibold leading-relaxed text-blue-900 shadow-sm dark:border-brand-500/50 dark:bg-brand-500/15 dark:text-brand-200'
                        : 'rounded-xl border border-blue-100 bg-slate-50 p-3 text-xs leading-relaxed text-slate-800 dark:border-brand-500/20 dark:bg-brand-500/5 dark:text-surface-200'
                    }
                  >
                    {item.replace(/\*\*/g, '')}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-surface-500">Ask a question to generate automated takeaways.</p>
            )}
          </div>
          {healthReport && healthReport.warnings.length > 0 && (
            <div
              data-agent-id="import-health-banner"
              className="rounded-xl border border-amber-300 bg-amber-50/90 px-3.5 py-2.5 text-xs text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200"
            >
              <span className="font-semibold">Import Health Check:</span>{' '}
              {healthReport.warnings.join(' · ')}
            </div>
          )}
        </section>
      )}

      {!submissionMode && activeView !== 'data' && pricingData && pricingData.suggestions.length > 0 && (
        <section className="glass-card rounded-2xl p-5 space-y-3" data-agent-id="pricing-optimizer-panel">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold flex items-center gap-2">
              <FiTrendingUp className="text-brand-500" />
              Supply-Demand Dynamic Pricing Suggestions
            </h3>
            <div className="flex items-center gap-2 text-xs font-medium">
              <span className="rounded-full bg-emerald-100 text-emerald-700 px-2.5 py-0.5 dark:bg-emerald-500/20 dark:text-emerald-300">
                {pricingData.counts.increase} Increase
              </span>
              <span className="rounded-full bg-amber-100 text-amber-800 px-2.5 py-0.5 dark:bg-amber-500/20 dark:text-amber-300">
                {pricingData.counts.decrease} Discount
              </span>
              <span className="rounded-full bg-slate-100 text-slate-700 px-2.5 py-0.5 dark:bg-surface-800 dark:text-surface-300">
                {pricingData.counts.hold} Hold
              </span>
            </div>
          </div>
          <div className="overflow-x-auto max-h-72">
            <table className="data-table text-xs">
              <thead>
                <tr>
                  <th>Product</th>
                  <th>Action</th>
                  <th>Current</th>
                  <th>Suggested</th>
                  <th>Change</th>
                  <th>MRP / Note</th>
                  <th>Demand Growth</th>
                  <th>Supply Days</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {pricingData.suggestions.slice(0, 15).map((s) => (
                  <tr key={s.product_name}>
                    <td className="font-medium">{s.product_name}</td>
                    <td>
                      <span
                        className={
                          s.action === 'increase'
                            ? 'rounded-full bg-emerald-100 text-emerald-700 px-2 py-0.5 font-semibold dark:bg-emerald-500/20 dark:text-emerald-300'
                            : s.action === 'decrease'
                            ? 'rounded-full bg-amber-100 text-amber-800 px-2 py-0.5 font-semibold dark:bg-amber-500/20 dark:text-amber-300'
                            : 'rounded-full bg-slate-100 text-slate-600 px-2 py-0.5 dark:bg-surface-800 dark:text-surface-400'
                        }
                      >
                        {s.action.toUpperCase()}
                      </span>
                    </td>
                    <td>₹{s.current_price}</td>
                    <td className="font-semibold">₹{s.suggested_price}</td>
                    <td className={s.change_pct > 0 ? 'text-emerald-600 dark:text-emerald-400 font-semibold' : s.change_pct < 0 ? 'text-amber-600 dark:text-amber-400 font-semibold' : ''}>
                      {s.change_pct > 0 ? `+${s.change_pct}%` : `${s.change_pct}%`}
                    </td>
                    <td className="text-[11px] text-slate-600 dark:text-surface-400">{s.mrp_note || (s.mrp ? `MRP ₹${s.mrp}` : '—')}</td>
                    <td>{s.demand_growth_pct > 0 ? `+${s.demand_growth_pct}%` : `${s.demand_growth_pct}%`}</td>
                    <td>{s.days_of_supply !== null ? `${s.days_of_supply}d` : '—'}</td>
                    <td className="max-w-xs">
                      <div>{s.reason}</div>
                      {s.kyun && <div className="text-[10px] text-brand-700 dark:text-brand-300 mt-0.5">Kyun? {s.kyun}</div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {healthReport && healthReport.warnings.length > 0 && (
            <div
              data-agent-id="import-health-banner"
              className="rounded-xl border border-amber-300 bg-amber-50/90 px-3.5 py-2.5 text-xs text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200"
            >
              <span className="font-semibold">Import Health Check:</span>{' '}
              {healthReport.warnings.join(' · ')}
            </div>
          )}
        </section>
      )}

      {hasQueryResult && queryRows.length === 0 && (
        <section className="glass-card rounded-2xl p-5 text-xs text-slate-600 dark:text-surface-400" data-agent-id="table-preview">
          Query Results (0 rows) — No records matched your filter.
          {healthReport && healthReport.warnings.length > 0 && (
            <div
              data-agent-id="import-health-banner"
              className="rounded-xl border border-amber-300 bg-amber-50/90 px-3.5 py-2.5 text-xs text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200"
            >
              <span className="font-semibold">Import Health Check:</span>{' '}
              {healthReport.warnings.join(' · ')}
            </div>
          )}
        </section>
      )}

      {displayRows.length > 0 && (
        <section className="glass-card rounded-2xl p-5 overflow-hidden" data-agent-id="table-preview">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold">
              {hasQueryResult ? `Query Results (${queryRows.length} rows)` : `Table Preview: ${selectedTable}`}
            </h3>
          </div>
          <div className="overflow-x-auto max-h-80">
            <table className="data-table">
              <thead>
                <tr>
                  {displayCols.map((col) => (
                    <th key={col}>{col}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {displayRows.slice(0, 50).map((row, idx) => (
                  <tr key={idx} data-agent-id={idx === 0 ? 'table-row' : undefined}>
                    {displayCols.map((col) => (
                      <td key={col}>{row[col] === null || row[col] === undefined ? '—' : String(row[col])}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {healthReport && healthReport.warnings.length > 0 && (
            <div
              data-agent-id="import-health-banner"
              className="rounded-xl border border-amber-300 bg-amber-50/90 px-3.5 py-2.5 text-xs text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200"
            >
              <span className="font-semibold">Import Health Check:</span>{' '}
              {healthReport.warnings.join(' · ')}
            </div>
          )}
        </section>
      )}
    </div>
  );
};
