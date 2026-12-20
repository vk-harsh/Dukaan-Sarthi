import { useCallback, useEffect, useRef, useState } from 'react';
import {
  FiBarChart2,
  FiBookOpen,
  FiDatabase,
  FiHelpCircle,
  FiHome,
  FiLock,
  FiMoon,
  FiRefreshCw,
  FiSettings,
  FiShoppingBag,
  FiSun,
} from 'react-icons/fi';
import { UI_STRINGS, UILanguage, sanitizeUiError } from './i18n/strings';
import { AsistentPanel, ChatMessage } from './components/AsistentPanel/AsistentPanel';
import { BillingPOS } from './components/BillingPOS';
import { ColumnInfo, Dashboard, KpiCard } from './components/Dashboard/Dashboard';
import { SetupAssistant } from './components/SetupAssistant';
import { ShopOperations } from './components/ShopOperations';
import { SkydiveOverlay } from './components/SkydiveOverlay/SkydiveOverlay';
import { VirtualCursor, VirtualCursorState } from './components/SkydiveOverlay/VirtualCursor';
import {
  SARTHI_ACTION_REGISTRY,
  SarthiActionStep,
  SarthiDomId,
  findSarthiElement,
  isRoleAllowedForAction,
} from './registry/actionRegistry';
import {
  CommandCheatCategory,
  DashboardSummaryResponse,
  ImportHealthReport,
  MLAlertsResponse,
  MLPricingResponse,
  WS_BASE,
  useAiConfig,
  useAsistent,
  useDashboardSummary,
  useExports,
  useHealth,
  useIngest,
  useInsights,
  useML,
  useNLToSQL,
  usePrivacy,
} from './hooks/useApi';
import { useOverlay } from './hooks/useOverlay';
import { AgentId, isValidAgentId } from './registry/semanticIds';

type NavView = 'dashboard' | 'billing' | 'shop' | 'data' | 'insights' | 'settings' | 'help';

const MODE_STORAGE_KEY = 'dukaan_sarthi_copilot_mode';

function readSavedCopilotMode(): 'guide' | 'approve' | 'handsfree' {
  try {
    const raw = window.localStorage.getItem(MODE_STORAGE_KEY);
    if (raw === 'guide' || raw === 'approve' || raw === 'handsfree') return raw;
  } catch {
    // ignore storage restriction
  }
  return 'guide';
}

export function App() {
  const isOverlayWindow =
    typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('overlay') === '1';

  const [dark, setDark] = useState(false);
  const [sessionRole, setSessionRole] = useState<'owner' | 'staff'>('owner');
  const [uiLang, setUiLang] = useState<UILanguage>('hinglish');
  const [fontScale, setFontScale] = useState<'normal' | 'large'>('normal');
  const [showTour, setShowTour] = useState(false);
  const [tourStep, setTourStep] = useState(0);
  const [activeView, setActiveView] = useState<NavView>('dashboard');
  const [backendOnline, setBackendOnline] = useState(false);

  const [tables, setTables] = useState<string[]>([]);
  const [selectedTable, setSelectedTable] = useState('');
  const [tableSchema, setTableSchema] = useState<ColumnInfo[]>([]);
  const [sampleRows, setSampleRows] = useState<Record<string, unknown>[]>([]);
  const [sampleDatasets, setSampleDatasets] = useState<string[]>([]);

  const [question, setQuestion] = useState('Total sales by category');
  const [sql, setSql] = useState('');
  const [executionMs, setExecutionMs] = useState<number | null>(null);
  const [queryRows, setQueryRows] = useState<Record<string, unknown>[]>([]);
  const [chartSpec, setChartSpec] = useState<Record<string, unknown> | null>(null);
  const [kpiCards, setKpiCards] = useState<KpiCard[]>([]);
  const [insights, setInsights] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [alertsData, setAlertsData] = useState<MLAlertsResponse | null>(null);
  const [pricingData, setPricingData] = useState<MLPricingResponse | null>(null);
  const [interpretedAs, setInterpretedAs] = useState<string | null>(null);
  const [dataPeriod, setDataPeriod] = useState<string | null>(null);
  const [healthReport, setHealthReport] = useState<ImportHealthReport | null>(null);
  const [explainData, setExplainData] = useState<{
    tables: string[];
    steps: Array<{ step: string; hinglish: string; english: string }>;
    line_explanations: Array<{ clause: string; sql_fragment: string; hinglish: string; english: string }>;
    summary_hinglish: string;
    summary_english: string;
  } | null>(null);

  const [mode, setModeState] = useState<'guide' | 'approve' | 'handsfree'>(() => readSavedCopilotMode());
  const [aiProvider, setAiProvider] = useState<'local' | 'gemini'>('local');
  const [commandCategories, setCommandCategories] = useState<CommandCheatCategory[]>([]);
  const [dashboardSummary, setDashboardSummary] = useState<DashboardSummaryResponse | null>(null);
  const [fallbackToast, setFallbackToast] = useState<string | null>(null);
  const [submissionMode, setSubmissionMode] = useState<boolean>(import.meta.env.VITE_SUBMISSION_MODE !== '0');
  const [localMode, setLocalModeState] = useState(true);
  const [takeoverTriggered, setTakeoverTriggered] = useState(false);
  const [wakeSignal, setWakeSignal] = useState(0);
  const [wakeWordEnabled, setWakeWordEnabled] = useState(false);
  const [voiceListening, setVoiceListening] = useState(false);
  const [cursorState, setCursorState] = useState<VirtualCursorState>({
    active: false,
    phase: 'idle',
    mode: 'guide',
    targetId: null,
    targetRect: null,
    label: '',
    hinglishLabel: '',
  });
  const pendingPlanRef = useRef<{ steps: SarthiActionStep[]; index: number; downgradedFromAuto: boolean }>({
    steps: [],
    index: 0,
    downgradedFromAuto: false,
  });
  const cursorPhaseRef = useRef<VirtualCursorState['phase']>('idle');
  cursorPhaseRef.current = cursorState.phase;
  const [skillsInfo, setSkillsInfo] = useState<Array<{ name: string; description: string }>>([]);
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 'welcome',
      sender: 'asistent',
      text: 'Namaste! Upload your Excel, CSV, or Tally file (or pick a sample store dataset) to get started. I am in Guide Mode so you stay in control.',
      tier: 'tier_1_in_app',
      executionMs: 1,
    },
  ]);

  const overlay = useOverlay();
  const healthApi = useHealth();
  const aiConfigApi = useAiConfig();
  const dashSummaryApi = useDashboardSummary();
  const ingestApi = useIngest();
  const nlApi = useNLToSQL();
  const insightsApi = useInsights();
  const asistentApi = useAsistent();
  const privacyApi = usePrivacy();
  const exportsApi = useExports();
  const mlApi = useML();
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    const onSetMode = (ev: Event) => {
      const m = (ev as CustomEvent<{ mode?: 'guide' | 'approve' | 'handsfree' }>).detail?.mode;
      if (m === 'guide' || m === 'approve' || m === 'handsfree') {
        void handleModeChange(m);
      }
    };
    const onSetRole = (ev: Event) => {
      const r = (ev as CustomEvent<{ role?: 'owner' | 'staff' }>).detail?.role;
      if (r === 'owner' || r === 'staff') {
        void handleSwitchRole(r);
      }
    };
    const onSetLang = (ev: Event) => {
      const l = (ev as CustomEvent<{ lang?: 'hi' | 'hinglish' }>).detail?.lang;
      if (l === 'hi' || l === 'hinglish') {
        setUiLang(l);
      }
    };
    window.addEventListener('sarthi:set-mode', onSetMode);
    window.addEventListener('sarthi:set-role', onSetRole);
    window.addEventListener('sarthi:set-lang', onSetLang);
    return () => {
      window.removeEventListener('sarthi:set-mode', onSetMode);
      window.removeEventListener('sarthi:set-role', onSetRole);
      window.removeEventListener('sarthi:set-lang', onSetLang);
    };
  });

  useEffect(() => {
    if (isOverlayWindow) {
      document.documentElement.style.background = 'transparent';
      document.body.style.background = 'transparent';
      return;
    }
    document.documentElement.classList.toggle('dark', dark);
  }, [dark, isOverlayWindow]);

  const refreshTables = useCallback(async () => {
    try {
      const { tables: tbls } = await ingestApi.listTables();
      setTables(tbls);
      if (tbls.length > 0 && !tbls.includes(selectedTable)) {
        // Own bills lead once the shop has its own product list. Before that, a practice bill must not hide the
        // imported or demo data.
        const imported = tbls.find((t) => t !== 'shop_sales' && t !== 'shop_stock');
        const ownShop = tbls.includes('shop_sales') && tbls.includes('shop_stock');
        setSelectedTable(ownShop ? 'shop_sales' : imported ?? tbls[0]);
      }
    } catch {
      // Backend might still be warming up
    }
  }, [ingestApi, selectedTable]);

  useEffect(() => {
    const boot = async () => {
      try {
        const h = await healthApi.checkHealth();
        setBackendOnline(h.status === 'healthy');
        setLocalModeState(h.local_mode);
        if (typeof h.submission_mode === 'boolean') {
          setSubmissionMode(h.submission_mode);
        }
        const { getAiConfig, getCommandCheatSheet } = aiConfigApi;
        const [samples, m, sk, caps, aiCfg, cmdRes, dashSum] = await Promise.all([
          ingestApi.listSampleDatasets(),
          asistentApi.getMode(),
          asistentApi.listSkills(),
          asistentApi.getCapabilities().catch(() => null),
          getAiConfig().catch(() => null),
          getCommandCheatSheet().catch(() => null),
          dashSummaryApi.getSummary().catch(() => null),
        ]);
        setSampleDatasets(samples.datasets);
        const savedLocal = (() => {
          try {
            const v = window.localStorage.getItem(MODE_STORAGE_KEY);
            return v === 'guide' || v === 'approve' || v === 'handsfree' ? v : null;
          } catch {
            return null;
          }
        })();
        if (savedLocal) {
          setModeState(savedLocal);
          if (m.mode !== savedLocal) {
            void asistentApi.setMode(savedLocal).catch(() => {});
          }
        } else {
          setModeState(m.mode || 'guide');
        }
        if (aiCfg) setAiProvider(aiCfg.effective_provider || 'local');
        if (cmdRes?.categories) setCommandCategories(cmdRes.categories);
        if (dashSum) setDashboardSummary(dashSum);
        setSkillsInfo(sk.skills);
        if (caps) {
          setWakeWordEnabled(
            Boolean(caps.resolved?.effective_features?.voice_pc && caps.owner_switches?.wake_word_enabled)
          );
        }
        await refreshTables();
      } catch {
        setBackendOnline(false);
      }
    };
    void boot();
    // Run once on mount
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const ingestRef = useRef(ingestApi);
  ingestRef.current = ingestApi;
  const nlRef = useRef(nlApi);
  nlRef.current = nlApi;
  const mlRef = useRef(mlApi);
  mlRef.current = mlApi;

  useEffect(() => {
    if (!selectedTable) {
      setAlertsData(null);
      setPricingData(null);
      return;
    }
    void (async () => {
      try {
        const [schemaRes, previewRes, alertsRes] = await Promise.all([
          ingestRef.current.getSchema(selectedTable),
          nlRef.current.executeQuery(`SELECT * FROM "${selectedTable}" LIMIT 50`),
          mlRef.current.getAlerts(selectedTable).catch(() => null),
        ]);
        setTableSchema(schemaRes.schema);
        setSampleRows(previewRes.rows);
        setAlertsData(alertsRes);
        setPricingData(null);
      } catch {
        // Ignore transient schema error
      }
    })();
  }, [selectedTable]);

  const handleOverlayEvent = useCallback(
    (payload: { type: string; [key: string]: unknown }) => {
      if (payload.type === 'takeover') {
        const reason = payload.reason === 'mouse_move' ? 'mouse_move' : 'double_esc';
        setTakeoverTriggered(true);
        overlay.showTakeover(reason);
      } else if (payload.type === 'show_spotlight') {
        const targetId = String(payload.target_agent_id || 'nl-query-input');
        const safeId: AgentId = isValidAgentId(targetId) ? targetId : 'nl-query-input';
        overlay.showSpotlight(
          safeId,
          String(payload.step_title || 'Guide'),
          String(payload.instruction || ''),
          (payload.highlight_style as 'circle' | 'box' | 'arrow') || 'circle'
        );
      } else if (payload.type === 'clear_spotlights') {
        overlay.clearAllSpotlights();
      } else if (payload.type === 'show_approval') {
        overlay.showApproval(
          String(payload.action_summary || 'Confirm action'),
          payload.target_bounds as { x: number; y: number; w: number; h: number } | undefined,
          (payload.risk_level as 'low' | 'medium' | 'high') || 'medium',
          () => void asistentApi.approvalResponse('approved'),
          () => void asistentApi.approvalResponse('cancelled'),
          () => {
            void asistentApi.approvalResponse('switch_to_guide');
            setModeState('guide');
          }
        );
      } else if (payload.type === 'hide_approval') {
        overlay.hideApproval();
      } else if (payload.type === 'wake_triggered') {
        setWakeSignal((n) => n + 1);
      }
    },
    [asistentApi, overlay]
  );

  const overlayEventRef = useRef(handleOverlayEvent);
  overlayEventRef.current = handleOverlayEvent;

  useEffect(() => {
    let unsubIpc: (() => void) | undefined;
    if (window.dukaanAPI?.onOverlayEvent) {
      unsubIpc = window.dukaanAPI.onOverlayEvent((payload) => overlayEventRef.current(payload));
    }

    try {
      const ws = new WebSocket(WS_BASE);
      wsRef.current = ws;
      ws.onmessage = (ev) => {
        try {
          overlayEventRef.current(JSON.parse(ev.data));
        } catch {
          // Ignore malformed frame
        }
      };
    } catch {
      // WebSocket optional when offline/dev
    }

    return () => {
      unsubIpc?.();
      wsRef.current?.close();
    };
  }, []);

  if (isOverlayWindow) {
    return (
      <SkydiveOverlay
        spotlights={overlay.spotlights}
        approvalRequest={overlay.approvalRequest}
        takeoverEvent={overlay.takeoverEvent}
        isVisible={overlay.isVisible}
        onDismissSpotlight={overlay.removeSpotlight}
        onApprove={overlay.handleApprove}
        onCancel={overlay.handleCancel}
        onGuide={overlay.handleGuide}
      />
    );
  }

  const handleSelectTable = (table: string) => {
    setSelectedTable(table);
    setSql('');
    setExecutionMs(null);
    setQueryRows([]);
    setChartSpec(null);
    setKpiCards([]);
    setInsights([]);
    setInterpretedAs(null);
    setDataPeriod(null);
    setPricingData(null);
    setExplainData(null);
  };

  const runQuestion = async (
    overrideQuestion?: string
  ): Promise<{ rows: Record<string, unknown>[]; insights: string[] } | null> => {
    const q = (overrideQuestion ?? question).trim();
    if (!q || tables.length === 0) return null;
    setLoading(true);
    setError(null);
    try {
      const orderedTables = selectedTable
        ? [selectedTable, ...tables.filter((t) => t !== selectedTable)]
        : tables;
      const res = await nlApi.generateSQL(q, orderedTables);
      setPricingData(null);
      setSql(res.sql);
      setExecutionMs(res.execution_ms);
      setQueryRows(res.rows);
      setInterpretedAs(res.interpreted_as ?? null);
      setDataPeriod(res.data_period ?? null);
      setExplainData(null);
      const ins = await insightsApi.generateInsights(res.rows, q, 'INR', 'none');
      setChartSpec(ins.chart_spec);
      setKpiCards(ins.kpi_cards);
      const finalInsights = res.ml_summary ? [res.ml_summary, ...ins.insights] : ins.insights;
      setInsights(finalInsights);
      return { rows: res.rows, insights: finalInsights };
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Query failed');
      setSql('');
      setExecutionMs(null);
      setQueryRows([]);
      setChartSpec(null);
      setKpiCards([]);
      setInsights([]);
      setInterpretedAs(null);
      setDataPeriod(null);
      return null;
    } finally {
      setLoading(false);
    }
  };

  const handleLoadSample = async (filename: string) => {
    setLoading(true);
    setError(null);
    try {
      const res = await ingestApi.loadSampleDataset(filename);
      await refreshTables();
      setSelectedTable(res.table_name);
      setTableSchema(res.columns);
      setSampleRows(res.sample_rows);
      setQueryRows(res.sample_rows);
      setHealthReport(res.health_report ?? null);
      const ins = await insightsApi.generateInsights(res.sample_rows, filename, 'INR', 'none');
      setChartSpec(ins.chart_spec);
      setKpiCards(ins.kpi_cards);
      setInsights(ins.insights);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sample load failed');
    } finally {
      setLoading(false);
    }
  };

  const handleUploadFile = async (file: File) => {
    setLoading(true);
    setError(null);
    try {
      const res = await ingestApi.ingestUpload(file);
      await refreshTables();
      setSelectedTable(res.table_name);
      setTableSchema(res.columns);
      setSampleRows(res.sample_rows);
      setQueryRows(res.sample_rows);
      setHealthReport(res.health_report ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'File upload failed');
    } finally {
      setLoading(false);
    }
  };

  const handleIngestLocalPath = async (filePath: string) => {
    setLoading(true);
    setError(null);
    try {
      const res = await ingestApi.ingestFile(filePath);
      await refreshTables();
      setSelectedTable(res.table_name);
      setTableSchema(res.columns);
      setSampleRows(res.sample_rows);
      setQueryRows(res.sample_rows);
      setHealthReport(res.health_report ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ingest failed');
    } finally {
      setLoading(false);
    }
  };

  const handleExport = async (format: 'pdf' | 'xlsx' | 'csv') => {
    const rows = queryRows.length > 0 ? queryRows : sampleRows;
    if (rows.length === 0) return;
    setLoading(true);
    setError(null);
    try {
      const res = await insightsApi.generateInsights(rows, question || selectedTable, 'INR', format);
      if (res.export_filename) {
        await exportsApi.downloadExport(res.export_filename);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Export failed');
    } finally {
      setLoading(false);
    }
  };

  const handleSamjhao = async () => {
    if (!sql || sql.trim().startsWith('--')) return;
    try {
      const res = await nlApi.explainSQL(sql);
      setExplainData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Explain failed');
    }
  };

  const handleRunForecast = async (targetMonth?: number) => {
    if (!selectedTable) return;
    setLoading(true);
    setError(null);
    try {
      const res = await mlApi.forecast(selectedTable, targetMonth, question || undefined, 10);
      const rows = res.predictions as unknown as Record<string, unknown>[];
      setPricingData(null);
      setSql(`-- Statistical Seasonal Demand Forecast (${res.target_month_name}, ${res.months_analyzed} months analyzed)`);
      setExecutionMs(5);
      setQueryRows(rows);
      const qLabel = `Forecast for ${res.target_month_name}`;
      setQuestion(qLabel);
      setInterpretedAs(`Seasonal demand forecast for ${res.target_month_name}`);
      const ins = await insightsApi.generateInsights(rows, qLabel, 'INR', 'none');
      setChartSpec(ins.chart_spec);
      setKpiCards(ins.kpi_cards);
      setInsights([res.summary, ...ins.insights]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Forecast failed');
    } finally {
      setLoading(false);
    }
  };

  const handleRunPricing = async () => {
    if (!selectedTable) return;
    setLoading(true);
    setError(null);
    try {
      const res = await mlApi.getPricing(selectedTable);
      setPricingData(res);
      const rows = res.suggestions as unknown as Record<string, unknown>[];
      setSql('-- Statistical Supply-Demand Dynamic Pricing Optimizer');
      setExecutionMs(5);
      setQueryRows(rows);
      setQuestion('Supply-demand price optimization');
      setInterpretedAs('Supply-demand dynamic pricing suggestions');
      const ins = await insightsApi.generateInsights(rows, 'Supply-demand price optimization', 'INR', 'none');
      setChartSpec(ins.chart_spec);
      setKpiCards(ins.kpi_cards);
      setInsights([res.summary, ...ins.insights]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Pricing analysis failed');
    } finally {
      setLoading(false);
    }
  };

  const handleRunSegments = async () => {
    if (!selectedTable) return;
    setLoading(true);
    setError(null);
    try {
      const res = await mlApi.getSegments(selectedTable);
      setPricingData(null);
      setSql('-- Statistical ABC-XYZ Inventory Segmentation');
      setExecutionMs(4);
      setQueryRows(res.segments);
      setQuestion('ABC-XYZ inventory segmentation');
      setInterpretedAs('ABC-XYZ value & demand-stability segmentation');
      const ins = await insightsApi.generateInsights(res.segments, 'ABC-XYZ inventory segmentation', 'INR', 'none');
      setChartSpec(ins.chart_spec);
      setKpiCards(ins.kpi_cards);
      setInsights([res.summary, ...ins.insights]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Segmentation failed');
    } finally {
      setLoading(false);
    }
  };

  const handleRunBasket = async () => {
    if (!selectedTable) return;
    setLoading(true);
    setError(null);
    try {
      const res = await mlApi.getBasket(selectedTable);
      setPricingData(null);
      setSql('-- Statistical Market Basket Combo Pairs');
      setExecutionMs(4);
      setQueryRows(res.pairs);
      setQuestion('Frequently bought together bundles');
      const ins = await insightsApi.generateInsights(res.pairs, 'Frequently bought together bundles', 'INR', 'none');
      setChartSpec(ins.chart_spec);
      setKpiCards(ins.kpi_cards);
      setInsights([res.summary, ...ins.insights]);
      setInterpretedAs(`Frequently bought together bundles (${selectedTable})`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Basket analysis failed');
    } finally {
      setLoading(false);
    }
  };

  const handleRunFestivals = async () => {
    if (!selectedTable) return;
    setLoading(true);
    setError(null);
    try {
      const res = await mlApi.getFestivals(selectedTable);
      setPricingData(null);
      setSql(`-- Statistical Indian Festival Demand Planner (${res.festival})`);
      setExecutionMs(5);
      setQueryRows(res.plans);
      const qLabel = `Festival demand plan: ${res.festival}`;
      setQuestion(qLabel);
      setInterpretedAs(qLabel);
      const ins = await insightsApi.generateInsights(res.plans, qLabel, 'INR', 'none');
      setChartSpec(ins.chart_spec);
      setKpiCards(ins.kpi_cards);
      setInsights([res.summary, ...ins.insights]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Festival planner failed');
    } finally {
      setLoading(false);
    }
  };

  const handleRunClearance = async () => {
    if (!selectedTable) return;
    setLoading(true);
    setError(null);
    try {
      const res = await mlApi.getClearance(selectedTable);
      setPricingData(null);
      setSql('-- Statistical Dead-Stock Clearance Combos');
      setExecutionMs(5);
      setQueryRows(res.combos);
      setQuestion('Dead-stock clearance combos');
      setInterpretedAs('Slow-moving stock + fast-anchor clearance combos');
      const ins = await insightsApi.generateInsights(res.combos, 'Dead-stock clearance combos', 'INR', 'none');
      setChartSpec(ins.chart_spec);
      setKpiCards(ins.kpi_cards);
      setInsights([res.summary, ...ins.insights]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Clearance analysis failed');
    } finally {
      setLoading(false);
    }
  };

  const handleRunGST = async () => {
    if (!selectedTable) return;
    setLoading(true);
    setError(null);
    try {
      const res = await mlApi.getGST(selectedTable);
      setPricingData(null);
      setSql('-- CA-Ready GSTR-1 / GSTR-3B Slab Summary');
      setExecutionMs(4);
      setQueryRows(res.slabs);
      setQuestion('GST slab summary (CGST + SGST)');
      setInterpretedAs('Slab-wise GST breakdown (Taxable + CGST + SGST)');
      const ins = await insightsApi.generateInsights(res.slabs, 'GST slab summary', 'INR', 'none');
      setChartSpec(ins.chart_spec);
      setKpiCards(ins.kpi_cards);
      setInsights([res.summary, ...ins.insights]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'GST report failed');
    } finally {
      setLoading(false);
    }
  };

  const handleRunUdhaar = async () => {
    if (!selectedTable) return;
    setLoading(true);
    setError(null);
    try {
      const res = await mlApi.getUdhaar(selectedTable);
      setPricingData(null);
      setSql('-- Customer Udhaar Risk & 30-Day Cash-In Estimate');
      setExecutionMs(5);
      setQueryRows(res.customers);
      setQuestion('Udhaar risk & overdue buckets');
      setInterpretedAs('Transparent Udhaar risk score (0-100) + overdue buckets');
      const ins = await insightsApi.generateInsights(res.customers, 'Udhaar risk score', 'INR', 'none');
      setChartSpec(ins.chart_spec);
      setKpiCards(ins.kpi_cards);
      setInsights([res.summary, res.scoring_note, ...ins.insights]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Udhaar risk analysis failed');
    } finally {
      setLoading(false);
    }
  };

  const appendMessage = (msg: ChatMessage) => setMessages((prev) => [...prev, msg]);

  const resetCursor = () => {
    pendingPlanRef.current = { steps: [], index: 0, downgradedFromAuto: false };
    setCursorState({
      active: false,
      phase: 'idle',
      mode,
      targetId: null,
      targetRect: null,
      label: '',
      hinglishLabel: '',
    });
  };

  const launchStepCursor = (steps: SarthiActionStep[], idx: number) => {
    if (idx >= steps.length) {
      resetCursor();
      return;
    }
    const step = steps[idx];
    if (!isRoleAllowedForAction(step.target_id, sessionRole, step.allowed_roles)) {
      resetCursor();
      appendMessage({
        id: `rbac-${Date.now()}`,
        sender: 'asistent',
        text: `RBAC Blocked: Staff mode mein "${step.label}" (Owner-only) allow nahi hai.`,
        tier: 'tier_1_in_app',
      });
      return;
    }

    // If this is step 0 of a multi-step pre-fill write (e.g. open nav.billing -> form.khata_add)
    // in Approve or Auto mode, navigate safely first so the target form mounts in the DOM.
    const nextStep = steps[idx + 1];
    if (
      (mode === 'approve' || mode === 'handsfree') &&
      step.risk === 'safe_read_nav' &&
      nextStep &&
      nextStep.risk === 'write_confirm'
    ) {
      const navEl = findSarthiElement(step.target_id);
      if (navEl) {
        SARTHI_ACTION_REGISTRY[step.target_id as SarthiDomId]?.execute(navEl, step.payload);
      }
      window.setTimeout(() => launchStepCursor(steps, idx + 1), 90);
      return;
    }

    const el = findSarthiElement(step.target_id);
    if (!el) {
      resetCursor();
      appendMessage({
        id: `a-missing-${Date.now()}`,
        sender: 'asistent',
        text: `"${step.label}" abhi screen par visible nahi hai. Pehle relevant tab kholein.`,
        tier: 'tier_1_in_app',
      });
      return;
    }

    el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
    const effectiveDowngrade = mode === 'handsfree' && step.risk === 'write_confirm';
    if (mode === 'approve' || effectiveDowngrade) {
      SARTHI_ACTION_REGISTRY[step.target_id as SarthiDomId]?.prefill?.(el, step.payload);
    }

    const rect = el.getBoundingClientRect();
    pendingPlanRef.current = { steps, index: idx, downgradedFromAuto: effectiveDowngrade };
    setCursorState({
      active: true,
      phase: 'animating',
      mode,
      downgradedFromAuto: effectiveDowngrade,
      targetId: step.target_id,
      targetRect: { left: rect.left, top: rect.top, width: rect.width, height: rect.height },
      label: step.label,
      hinglishLabel: step.hinglish_label,
      step,
    });
  };

  const handleCursorArrived = () => {
    const { steps, index, downgradedFromAuto } = pendingPlanRef.current;
    const step = steps[index];
    if (!step) {
      resetCursor();
      return;
    }
    const el = findSarthiElement(step.target_id);
    if (!el) {
      resetCursor();
      return;
    }

    if (mode === 'guide') {
      // Guide Mode: highlight with Hinglish tooltip ONLY — NEVER click or submit
      setCursorState((prev) => ({ ...prev, phase: 'guiding' }));
      appendMessage({
        id: `guide-${Date.now()}`,
        sender: 'asistent',
        text: `Guide Mode: "${step.hinglish_label}" (${step.target_id}) highlight kiya gaya hai. Khud click karein.`,
        tier: 'tier_1_in_app',
      });
      return;
    }

    if (mode === 'approve' || step.risk === 'write_confirm' || downgradedFromAuto) {
      // Approve Mode (or Auto->Approve safety downgrade on writes): wait for Confirm [Enter] / Cancel [Esc]
      setCursorState((prev) => ({ ...prev, phase: 'waiting_approval' }));
      return;
    }

    // Auto Mode + safe_read_nav: execute safe click / scroll / export / navigation automatically
    SARTHI_ACTION_REGISTRY[step.target_id as SarthiDomId]?.execute(el, step.payload);
    appendMessage({
      id: `auto-${Date.now()}`,
      sender: 'asistent',
      text: `Auto Mode: "${step.label}" safely execute ho gaya.`,
      tier: 'tier_1_in_app',
    });
    if (index + 1 < steps.length) {
      window.setTimeout(() => launchStepCursor(steps, index + 1), 120);
    } else {
      resetCursor();
    }
  };

  const handleCursorConfirm = () => {
    const { steps, index } = pendingPlanRef.current;
    const step = steps[index];
    if (!step) {
      resetCursor();
      return;
    }
    const el = findSarthiElement(step.target_id);
    if (el) {
      SARTHI_ACTION_REGISTRY[step.target_id as SarthiDomId]?.execute(el, step.payload);
      appendMessage({
        id: `confirm-${Date.now()}`,
        sender: 'asistent',
        text: `Confirmed: "${step.label}" execute ho gaya.`,
        tier: 'tier_1_in_app',
      });
    }
    if (index + 1 < steps.length) {
      window.setTimeout(() => launchStepCursor(steps, index + 1), 100);
    } else {
      resetCursor();
    }
  };

  const handleCursorCancel = () => {
    resetCursor();
    appendMessage({
      id: `cancel-${Date.now()}`,
      sender: 'asistent',
      text: 'Pending action cancel kar diya gaya hai.',
      tier: 'tier_1_in_app',
    });
  };

  const handleCursorKillSwitch = (reason: 'double_esc' | 'mouse_move' | 'typing') => {
    resetCursor();
    appendMessage({
      id: `kill-${Date.now()}`,
      sender: 'asistent',
      text: `Sarthi Kill Switch (${reason}): Sabhi animations aur pending actions turant rok diye gaye.`,
      tier: 'tier_1_in_app',
    });
  };

  const formatChatQuerySummary = (q: string, out: { rows: Record<string, unknown>[]; insights: string[] } | null): string => {
    if (!out || out.rows.length === 0) {
      return `"${q}" ke liye koi matching record nahi mila (0 rows).`;
    }
    const topLines = out.rows.slice(0, 5).map((row, i) => {
      const keys = Object.keys(row).filter((k) => sessionRole !== 'staff' || !/cost|profit|margin/i.test(k));
      const labelKey =
        keys.find((k) => /product_name|product|item|customer_name|customer|category|month|slab/i.test(k)) ||
        keys.find((k) => typeof row[k] === 'string') ||
        keys[0];
      const valKey =
        keys.find((k) => /^(total_sales|total_amount|sales|revenue|due_amount)$/i.test(k)) ||
        keys.find((k) => /^(units_sold|quantity|current_stock|unit_price)$/i.test(k));
      const lbl = labelKey ? String(row[labelKey] ?? 'Item') : `Item ${i + 1}`;
      if (valKey && row[valKey] !== undefined && row[valKey] !== null) {
        const isMoney = /sales|amount|revenue|price|due_amount/i.test(valKey);
        return `${i + 1}. ${lbl} (${isMoney ? '₹' : ''}${row[valKey]})`;
      }
      return `${i + 1}. ${lbl}`;
    });
    return `Result (${out.rows.length} rows):\n${topLines.join('\n')}`;
  };

  const runRoutedUtterance = async (text: string): Promise<boolean> => {
    try {
      const routed = await asistentApi.routeIntent(text);
      if ((routed as { fallback_to_local?: boolean; fallback_reason?: string }).fallback_to_local) {
        const reason = (routed as { fallback_reason?: string }).fallback_reason || 'Gemini unavailable — using Local Offline.';
        setFallbackToast(reason);
        window.setTimeout(() => setFallbackToast(null), 5000);
      }
      if (routed.intent_type === 'CONTROL' && routed.sub_intent === 'confirm_pending') {
        if (cursorPhaseRef.current === 'waiting_approval' && pendingPlanRef.current.steps.length > 0) {
          handleCursorConfirm();
        } else {
          appendMessage({
            id: `confirm-none-${Date.now()}`,
            sender: 'asistent',
            text: 'Abhi koi pending action confirm karne ke liye open nahi hai.',
            tier: 'tier_1_in_app',
          });
        }
        return true;
      }
      if (routed.intent_type === 'CONTROL' && routed.sub_intent === 'cancel_pending') {
        if (cursorPhaseRef.current !== 'idle') {
          handleCursorCancel();
        } else {
          appendMessage({
            id: `cancel-none-${Date.now()}`,
            sender: 'asistent',
            text: 'Abhi koi pending action active nahi hai.',
            tier: 'tier_1_in_app',
          });
        }
        return true;
      }
      if (routed.intent_type === 'CONTROL' && routed.sub_intent === 'update_khata_draft' && routed.patch) {
        if (activeView !== 'shop') {
          setActiveView('shop');
        }
        const p = routed.patch;
        window.setTimeout(() => {
          window.dispatchEvent(new CustomEvent('sarthi:khata-patch', { detail: p }));
        }, 40);
        const parts: string[] = [];
        if (p.customer) parts.push(`Name: ${p.customer}`);
        if (p.amount) parts.push(`Amount: ₹${p.amount}`);
        if (p.entry_type) parts.push(`Type: ${p.entry_type === 'credit' ? 'Credit (Jama/Lena)' : 'Debit (Udhaar/Dena)'}`);
        if (p.note) parts.push(`Description: ${p.note}`);
        if (p.replace_from && p.replace_to) parts.push(`Replace: ${p.replace_from} -> ${p.replace_to}`);
        appendMessage({
          id: `khata-patch-${Date.now()}`,
          sender: 'asistent',
          text: `Khata draft update kar diya (${parts.join(' · ')}). Save karne ke liye "Confirm kar do" bolein ya [Enter] dabayein.`,
          tier: 'tier_1_in_app',
        });
        return true;
      }
      if (routed.intent_type === 'CONTROL' && routed.sub_intent === 'wake_greeting') {
        appendMessage({
          id: `wake-hi-${Date.now()}`,
          sender: 'asistent',
          text: 'Haan ji! Main sun raha hoon — boliye kya check karna hai ya kaun sa bill/khata kholna hai?',
          tier: 'tier_1_in_app',
        });
        return true;
      }
      if (routed.ui_plan && routed.ui_plan.length > 0 && (routed.intent_type === 'CONTROL' || routed.intent_type === 'WRITE')) {
        launchStepCursor(routed.ui_plan as SarthiActionStep[], 0);
        return true;
      }
      if (routed.intent_type === 'READ') {
        if (tables.length === 0) {
          appendMessage({
            id: `a-nodata-${Date.now()}`,
            sender: 'asistent',
            text: 'Pehle left sidebar se "Reset Demo" dabayein ya Data Sources mein CSV/Excel load karein, phir main data sawal solve karunga.',
            tier: 'tier_1_in_app',
          });
          return true;
        }
        const q = routed.clean_text || text;
        if (activeView !== 'insights') {
          setActiveView('insights');
        }
        setQuestion(q);
        const out = await runQuestion(q);
        findSarthiElement('scroll.main')?.scrollTo({ top: 0, behavior: 'smooth' });
        appendMessage({
          id: `a-${Date.now()}`,
          sender: 'asistent',
          text: formatChatQuerySummary(q, out),
          tier: 'tier_1_in_app',
        });
        return true;
      }
      return false;
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Action blocked';
      if (/owner permission required|403/i.test(msg)) {
        appendMessage({
          id: `rbac-err-${Date.now()}`,
          sender: 'asistent',
          text: `RBAC Blocked: ${msg}`,
          tier: 'tier_1_in_app',
        });
        return true;
      }
      return false;
    }
  };

  const handleSendChat = async (message: string) => {
    appendMessage({ id: `u-${Date.now()}`, sender: 'user', text: message });
    const handledUnified = await runRoutedUtterance(message);
    if (handledUnified) return;
    try {
      const res = await asistentApi.chat(message);
      const action = String(res.result?.action || '');
      const params = (res.result?.params as Record<string, unknown> | undefined) || {};

      if (action === 'in_app_query' && tables.length > 0) {
        const q = String(params.question || message);
        setQuestion(q);
        await runQuestion(q);
        appendMessage({
          id: `a-${Date.now()}`,
          sender: 'asistent',
          text: `Ran BI query for "${q}" and updated your dashboard.`,
          tier: res.tier,
          executionMs: res.execution_ms,
        });
        return;
      }

      if (action === 'in_app_guide' && params.target_agent_id) {
        const target = String(params.target_agent_id);
        if (isValidAgentId(target)) {
          overlay.showSpotlight(
            target,
            String(params.step_title || 'Step Guide'),
            String(params.instruction || message),
            'circle'
          );
        }
      } else if (action === 'in_app_export') {
        const cmd = String(params.command || '');
        if (cmd.includes('pdf')) await handleExport('pdf');
        else if (cmd.includes('excel')) await handleExport('xlsx');
        else if (cmd.includes('csv')) await handleExport('csv');
      }

      appendMessage({
        id: `a-${Date.now()}`,
        sender: 'asistent',
        text: res.success
          ? `Handled via ${res.tier}: ${JSON.stringify(res.result)}`
          : res.error || 'Could not complete action.',
        tier: res.tier,
        executionMs: res.execution_ms,
      });
    } catch (err) {
      appendMessage({
        id: `a-${Date.now()}`,
        sender: 'asistent',
        text: err instanceof Error ? err.message : 'Error communicating with Assistant.',
      });
    }
  };

  const handleVoiceAudio = async (audioBase64: string, language: 'auto' | 'en' | 'hi' = 'auto') => {
    try {
      const res = await asistentApi.voice(audioBase64, language);
      if (res.transcript) {
        appendMessage({ id: `u-${Date.now()}`, sender: 'user', text: `[Voice] ${res.transcript}` });
        if (res.fast_path_action) {
          if (res.fast_path_action === 'export pdf') await handleExport('pdf');
          else if (res.fast_path_action === 'export excel') await handleExport('xlsx');
          else if (res.fast_path_action === 'export csv') await handleExport('csv');
          else if (res.fast_path_action === 'refresh') await refreshTables();
          else if (res.fast_path_action === 'home') setActiveView('dashboard');
          else if (res.fast_path_action === 'samjhao') await handleSamjhao();
          appendMessage({
            id: `a-${Date.now()}`,
            sender: 'asistent',
            text: `Fast-path voice action executed: ${res.fast_path_action}`,
            tier: 'tier_1_in_app',
          });
        } else {
          const handledVoicePlan = await runRoutedUtterance(res.transcript);
          if (!handledVoicePlan) {
            appendMessage({
              id: `a-unk-v-${Date.now()}`,
              sender: 'asistent',
              text: `"${res.transcript}" samajh nahi aaya — 'top 5 products batao', 'billing kholo', ya 'Sharma ji ke 500 udhaar likh do' bolkar try karein.`,
              tier: 'tier_1_in_app',
            });
          }
        }
      } else {
        appendMessage({
          id: `a-${Date.now()}`,
          sender: 'asistent',
          text: 'No speech detected in that recording. Please check your microphone and speak clearly.',
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Voice processing failed');
    }
  };

  const handleModeChange = async (newMode: 'guide' | 'approve' | 'handsfree') => {
    setModeState(newMode);
    try {
      window.localStorage.setItem(MODE_STORAGE_KEY, newMode);
    } catch {
      // ignore storage error
    }
    if (submissionMode) {
      setTakeoverTriggered(false);
    }
    try {
      await asistentApi.setMode(newMode);
      // In SUBMISSION_MODE (Option A), Auto stays strictly in-app; VirtualCursor owns the kill switch
      // so moving the real mouse around the dashboard never triggers "Human Takeover Active".
      window.dukaanAPI?.setAutomating?.(!submissionMode && newMode === 'handsfree');
    } catch {
      // Ignore offline toggle failure
    }
  };

  const handleSwitchRole = async (nextRole: 'owner' | 'staff') => {
    try {
      const res = await fetch(`${(await import('./hooks/useApi')).API_BASE}/api/auth/role`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(new URLSearchParams(window.location.search).get('launch_token')
            ? { 'X-Dukaan-Token': new URLSearchParams(window.location.search).get('launch_token') || '' }
            : {}),
          ...(sessionStorage.getItem('dukaan_session_id')
            ? { 'X-Dukaan-Session': sessionStorage.getItem('dukaan_session_id') || '' }
            : {}),
        },
        body: JSON.stringify({ role: nextRole, pin: nextRole === 'owner' ? '1234' : undefined }),
      });
      if (res.ok) {
        const data = (await res.json()) as { role: 'owner' | 'staff'; session_id?: string };
        if (data.session_id) sessionStorage.setItem('dukaan_session_id', data.session_id);
        setSessionRole(data.role);
        if (data.role === 'staff') {
          setKpiCards((cards) => cards.filter((k) => !/cost|profit|margin/i.test(k.title)));
          setInsights((ins) => ins.filter((line) => !/margin|profit|cost/i.test(line)));
          setQueryRows((rows) =>
            rows.map((r) => {
              const copy = { ...r };
              Object.keys(copy).forEach((k) => {
                if (/cost|profit|margin/i.test(k)) delete copy[k];
              });
              return copy;
            })
          );
          setPricingData(null);
        }
      }
    } catch {
      // ignore if backend offline
    }
  };

  const handleLocalModeToggle = async (enabled: boolean) => {
    setLocalModeState(enabled);
    try {
      await privacyApi.setLocalMode(enabled);
    } catch {
      // Ignore
    }
  };

  const handleTestApprovalBar = () => {
    overlay.showApproval(
      'Demo Approval Gate: Export business PDF report',
      undefined,
      'medium',
      () =>
        appendMessage({
          id: `a-${Date.now()}`,
          sender: 'asistent',
          text: 'Action approved via Approval Gate.',
          tier: 'tier_1_in_app',
        }),
      () =>
        appendMessage({
          id: `a-${Date.now()}`,
          sender: 'asistent',
          text: 'Action cancelled via Approval Gate.',
          tier: 'tier_1_in_app',
        }),
      () => void handleModeChange('guide')
    );
  };

  return (
    <div className="relative min-h-screen bg-gradient-to-br from-sky-100/90 via-blue-50 to-indigo-100/80 dark:from-black dark:via-slate-950 dark:to-blue-950/40 text-slate-900 dark:text-surface-50 transition-colors duration-300">
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 overflow-hidden"
      >
        <div className="absolute -top-24 left-1/4 h-96 w-96 rounded-full bg-sky-300/35 dark:bg-blue-600/15 blur-3xl" />
        <div className="absolute top-1/3 right-1/4 h-80 w-80 rounded-full bg-blue-300/30 dark:bg-indigo-600/15 blur-3xl" />
        <div className="absolute bottom-0 left-1/3 h-80 w-80 rounded-full bg-cyan-200/35 dark:bg-cyan-600/10 blur-3xl" />
      </div>
      {/* Left Navigation Sidebar */}
      <aside className="sidebar p-4 justify-between">
        <div className="space-y-4">
          <div>
            <h1 className="text-lg font-bold text-brand-600 dark:text-brand-400">Dukaan Sarthi</h1>
            <p className="text-xs text-slate-500 dark:text-surface-400">Zero-Setup Local BI + Assistant</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <span className={backendOnline ? 'badge-success' : 'badge-danger'}>
                {backendOnline ? 'Engine Online' : 'Engine Offline'}
              </span>
              {(!selectedTable || selectedTable.includes('supermart') || selectedTable.includes('general_store')) && (
                <span className="badge bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-200">
                  {UI_STRINGS[uiLang].demoBadge}
                </span>
              )}
              <span
                data-testid="role-badge"
                className={`badge ${sessionRole === 'staff' ? 'bg-purple-100 text-purple-900 dark:bg-purple-900/40 dark:text-purple-200' : 'bg-blue-100 text-blue-900 dark:bg-blue-900/40 dark:text-blue-200'}`}
              >
                Role: {sessionRole === 'staff' ? 'Staff (Cost/Profit Hidden)' : 'Owner'}
              </span>
            </div>
          </div>

          <nav className="space-y-1">
            {[
              { id: 'dashboard', label: UI_STRINGS[uiLang].navDashboard, icon: FiHome, agent: 'nav-dashboard', sarthi: 'nav.dashboard' as SarthiDomId },
              { id: 'billing', label: 'Billing POS', icon: FiShoppingBag, agent: 'nav-billing', sarthi: 'nav.billing' as SarthiDomId },
              { id: 'shop', label: 'Khata & Udhaar', icon: FiBookOpen, agent: 'nav-shop', sarthi: 'nav.khata' as SarthiDomId },
              { id: 'data', label: UI_STRINGS[uiLang].navData, icon: FiDatabase, agent: 'nav-data', sarthi: 'nav.data_sources' as SarthiDomId },
              { id: 'insights', label: UI_STRINGS[uiLang].navInsights, icon: FiBarChart2, agent: 'nav-insights', sarthi: 'nav.insights' as SarthiDomId },
              { id: 'settings', label: UI_STRINGS[uiLang].navSetup, icon: FiSettings, agent: 'nav-settings', sarthi: 'nav.settings' as SarthiDomId },
              { id: 'help', label: UI_STRINGS[uiLang].navHelp, icon: FiHelpCircle, agent: 'nav-help', sarthi: 'nav.help' as SarthiDomId },
            ].map((item) => {
              const Icon = item.icon;
              const active = activeView === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  data-agent-id={item.agent}
                  data-sarthi-id={item.sarthi}
                  onClick={() => setActiveView(item.id as NavView)}
                  className={`w-full flex items-center gap-2.5 px-3 py-2.5 rounded-xl text-sm font-medium transition-colors ${
                    active
                      ? 'bg-blue-50 text-blue-700 border border-blue-200 dark:bg-brand-600/20 dark:text-brand-400 dark:border-brand-500/30'
                      : 'text-slate-600 hover:bg-blue-50/70 hover:text-blue-700 dark:text-surface-400 dark:hover:bg-surface-900 dark:hover:text-surface-100'
                  }`}
                >
                  <Icon />
                  {item.label}
                </button>
              );
            })}
          </nav>

          {/* Phase 17 I2-I5: Devanagari UI Toggle, Font Size, Reset Demo & Guided Tour */}
          <div className="space-y-1.5 border-t border-slate-200/70 pt-3 dark:border-slate-800">
            <div className="grid grid-cols-2 gap-1.5">
              <button
                type="button"
                onClick={() => void handleLoadSample('supermart_2yr_sales.csv')}
                className="btn-secondary px-2 py-1.5 text-[11px]"
              >
                <FiRefreshCw className="h-3 w-3" /> {UI_STRINGS[uiLang].resetDemoBtn}
              </button>
              <button
                type="button"
                onClick={() => { setTourStep(0); setShowTour(true); }}
                className="btn-secondary px-2 py-1.5 text-[11px]"
              >
                <FiBookOpen className="h-3 w-3" /> {UI_STRINGS[uiLang].guidedTourBtn}
              </button>
            </div>
            <div className="grid grid-cols-2 gap-1.5">
              <button
                type="button"
                onClick={() => setUiLang((l) => (l === 'hinglish' ? 'hi' : 'hinglish'))}
                className="btn-ghost border border-slate-200/80 dark:border-slate-800 px-2 py-1 text-[11px]"
              >
                {UI_STRINGS[uiLang].scriptToggleLabel}
              </button>
              <button
                type="button"
                onClick={() => {
                  const next = fontScale === 'normal' ? 'large' : 'normal';
                  setFontScale(next);
                  document.documentElement.style.fontSize = next === 'large' ? '115%' : '100%';
                }}
                className="btn-ghost border border-slate-200/80 dark:border-slate-800 px-2 py-1 text-[11px]"
              >
                {UI_STRINGS[uiLang].fontSizeLabel}: {fontScale === 'normal' ? 'A' : 'A+'}
              </button>
              <button
                type="button"
                data-testid="role-toggle-btn"
                onClick={() => void handleSwitchRole(sessionRole === 'owner' ? 'staff' : 'owner')}
                className="btn-ghost border border-slate-200/80 dark:border-slate-800 px-2 py-1 text-[11px] col-span-2"
              >
                Switch Role: {sessionRole === 'owner' ? 'Owner -> Staff' : 'Staff -> Owner'}
              </button>
            </div>
          </div>
        </div>

        <button
          type="button"
          data-agent-id="settings-theme"
          onClick={() => setDark((d) => !d)}
          className="btn-secondary w-full justify-between text-xs px-3 py-2"
        >
          <span className="inline-flex items-center gap-2">
            {dark ? <FiMoon className="text-brand-400" /> : <FiSun className="text-amber-500" />}
            {dark ? 'Dark Glass' : 'Light Glass'}
          </span>
          <span className="relative inline-flex h-5 w-10 items-center rounded-full bg-blue-100 dark:bg-blue-950/80 border border-blue-200 dark:border-blue-500/40 p-0.5 transition-colors duration-300">
            <span
              className={`toggle-thumb-squash h-3.5 w-3.5 rounded-full bg-brand-600 dark:bg-brand-400 shadow-sm ${
                dark ? 'translate-x-5' : 'translate-x-0'
              }`}
            />
          </span>
        </button>
      </aside>

      {/* Main Content Workspace */}
      <main data-sarthi-id="scroll.main" className="main-content mr-96 p-6">
        {showTour && (
          <div
            role="dialog"
            aria-modal="true"
            aria-label={UI_STRINGS[uiLang].tourTitle}
            className="mb-4 rounded-2xl border border-blue-200 bg-white/95 p-4 shadow-lg dark:border-blue-800 dark:bg-slate-900"
          >
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-blue-700 dark:text-blue-300">{UI_STRINGS[uiLang].tourTitle}</h2>
              <button type="button" onClick={() => setShowTour(false)} className="btn-ghost text-xs px-2 py-1">
                {UI_STRINGS[uiLang].tourClose}
              </button>
            </div>
            <div className="mt-2 space-y-1 text-xs text-slate-700 dark:text-slate-200">
              <div className="font-semibold">{UI_STRINGS[uiLang].tourSteps[tourStep]?.title}</div>
              <p>{UI_STRINGS[uiLang].tourSteps[tourStep]?.body}</p>
            </div>
            <div className="mt-3 flex justify-between items-center text-xs">
              <span>Step {tourStep + 1} / {UI_STRINGS[uiLang].tourSteps.length}</span>
              <button
                type="button"
                onClick={() =>
                  tourStep + 1 < UI_STRINGS[uiLang].tourSteps.length
                    ? setTourStep(tourStep + 1)
                    : setShowTour(false)
                }
                className="btn-primary px-3 py-1 text-xs"
              >
                {tourStep + 1 < UI_STRINGS[uiLang].tourSteps.length ? UI_STRINGS[uiLang].tourNext : UI_STRINGS[uiLang].tourClose}
              </button>
            </div>
          </div>
        )}
        {(activeView === 'dashboard' || activeView === 'data' || activeView === 'insights') && (
          <Dashboard
            activeView={activeView}
            tables={tables}
            selectedTable={selectedTable}
            onSelectTable={handleSelectTable}
            tableSchema={tableSchema}
            sampleRows={sampleRows}
            sampleDatasets={sampleDatasets}
            onLoadSample={handleLoadSample}
            onUploadFile={handleUploadFile}
            onIngestLocalPath={handleIngestLocalPath}
            question={question}
            onQuestionChange={setQuestion}
            onRunQuestion={async (q) => {
              await runQuestion(q);
            }}
            sql={sql}
            executionMs={executionMs}
            queryRows={queryRows}
            chartSpec={chartSpec}
            kpiCards={kpiCards}
            insights={insights}
            onExport={handleExport}
            loading={loading}
            error={error ? sanitizeUiError(error, uiLang) : null}
            alertsData={alertsData}
            pricingData={pricingData}
            interpretedAs={interpretedAs}
            dataPeriod={dataPeriod}
            healthReport={healthReport}
            explainData={explainData}
            onSamjhao={handleSamjhao}
            onRunForecast={handleRunForecast}
            onRunPricing={submissionMode ? undefined : handleRunPricing}
            onRunSegments={handleRunSegments}
            onRunBasket={handleRunBasket}
            onRunFestivals={submissionMode ? undefined : handleRunFestivals}
            onRunClearance={submissionMode ? undefined : handleRunClearance}
            onRunGST={handleRunGST}
            onRunUdhaar={handleRunUdhaar}
            isStaff={sessionRole === 'staff'}
            submissionMode={submissionMode}
            dashboardSummary={dashboardSummary}
            onQuickNavigate={(target) => {
              if (target === 'billing') setActiveView('billing');
              else if (target === 'insights') setActiveView('insights');
              else if (target === 'khata' || target === 'daybook') {
                setActiveView('shop');
                window.setTimeout(() => {
                  window.dispatchEvent(new CustomEvent('sarthi:shop-tab', { detail: { tab: target } }));
                }, 40);
              }
            }}
          />
        )}

        {activeView === 'billing' && (
          <BillingPOS activeTable={selectedTable} role={sessionRole} uiLang={uiLang} />
        )}

        {activeView === 'shop' && (
          <ShopOperations
            activeTable={selectedTable}
            submissionMode={submissionMode}
            onNavigateScreen={(scr) => {
              if (scr === 'dashboard' || scr === 'billing' || scr === 'data' || scr === 'settings' || scr === 'insights') {
                setActiveView(scr);
              }
            }}
          />
        )}

        {activeView === 'settings' && (
          <div className="space-y-6">
            <SetupAssistant
              submissionMode={submissionMode}
              onCapabilitiesUpdated={(caps) =>
                setWakeWordEnabled(
                  Boolean(caps.resolved?.effective_features?.voice_pc && caps.owner_switches?.wake_word_enabled)
                )
              }
              onAiConfigUpdated={() => {
                void aiConfigApi.getAiConfig().then((cfg) => setAiProvider(cfg.effective_provider || 'local')).catch(() => {});
              }}
            />
            <section className="glass-card rounded-2xl p-6 space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-base font-semibold flex items-center gap-2">
                    <FiLock className="text-brand-400" />
                    Offline Privacy Lock (Local Mode)
                  </h2>
                  <p className="text-xs text-surface-400 mt-1">
                    {submissionMode
                      ? 'Prototype v1.0 runs 100% offline locally using DuckDB, SQLite WAL, and local Faster-Whisper. Cloud/hybrid LLM options are disabled.'
                      : 'When enabled (default), all outbound cloud calls are blocked — DuckDB and Faster-Whisper run locally.'}
                  </p>
                </div>
                {!submissionMode ? (
                  <button
                    type="button"
                    data-agent-id="settings-local-mode"
                    onClick={() => void handleLocalModeToggle(!localMode)}
                    className={localMode ? 'btn-primary text-xs' : 'btn-secondary text-xs'}
                  >
                    {localMode ? 'Local Mode: ON' : 'Local Mode: OFF'}
                  </button>
                ) : (
                  <span className="badge-success text-xs px-3 py-1">100% Offline Active</span>
                )}
              </div>
              {!submissionMode && (
                <div>
                  <label className="input-label">Optional Cloud API Key (Disabled in Local Mode)</label>
                  <input
                    type="password"
                    data-agent-id="settings-api-key"
                    disabled={localMode}
                    placeholder={localMode ? 'Blocked by Privacy Router (Local Mode active)' : 'Enter optional API key...'}
                    className="input-field"
                  />
                </div>
              )}
            </section>

            <section className="glass-card rounded-2xl p-6 space-y-3">
              <h3 className="text-sm font-semibold">Modular Agent Skills ({skillsInfo.length} Registered)</h3>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {skillsInfo.map((s) => (
                  <div key={s.name} className="rounded-xl border border-blue-100 bg-slate-50 p-3 dark:border-surface-800 dark:bg-surface-900/80">
                    <div className="font-mono text-xs font-semibold text-brand-600 dark:text-brand-400">{s.name}</div>
                    <p className="mt-1 text-xs text-slate-600 dark:text-surface-400">{s.description}</p>
                  </div>
                ))}
              </div>
            </section>
          </div>
        )}

        {activeView === 'help' && (
          <section className="glass-card rounded-2xl p-6 space-y-4">
            <h2 className="text-base font-semibold">Beginner Guide & Safety Shortcuts</h2>
            <ul className="space-y-2 text-sm text-slate-700 dark:text-surface-300">
              <li><strong>Guide Mode (Default):</strong> Assistant circles buttons and guides you visually without clicking.</li>
              <li><strong>Approve Mode:</strong> Assistant pauses at the bottom confirmation bar before external actions.</li>
              {!submissionMode && <li><strong>Hands-Free Mode:</strong> Runs workflows automatically with hardware takeover armed.</li>}
              <li><strong>Emergency Stop:</strong> Press <kbd className="px-1.5 py-0.5 rounded bg-blue-100 text-blue-900 dark:bg-surface-800 dark:text-surface-100">Esc</kbd> twice within 500ms or move your mouse &gt;6px to halt immediately.</li>
            </ul>
          </section>
        )}
      </main>

      {/* Right Docked Asistent Panel */}
      <AsistentPanel
        mode={mode}
        submissionMode={submissionMode}
        onModeChange={handleModeChange}
        localMode={localMode}
        aiProvider={aiProvider}
        commandCategories={commandCategories}
        takeoverTriggered={takeoverTriggered}
        onResetTakeover={async () => {
          await asistentApi.takeoverReset();
          setTakeoverTriggered(false);
        }}
        messages={messages}
        onSendMessage={handleSendChat}
        onClearChat={() => setMessages([])}
        onVoiceTranscriptAudio={handleVoiceAudio}
        onSpotlightGuide={(id, title, inst) => overlay.showSpotlight(id, title, inst, 'circle')}
        onTestApprovalBar={handleTestApprovalBar}
        busy={loading}
        wakeSignal={wakeSignal}
        wakeWordEnabled={wakeWordEnabled}
        onListeningChange={setVoiceListening}
        onWakeSpot={asistentApi.wakeSpot}
        onWakeCommandText={async (cmd) => {
          appendMessage({ id: `u-wake-${Date.now()}`, sender: 'user', text: `[Voice] Sarthi ${cmd}` });
          const ok = await runRoutedUtterance(cmd);
          if (!ok) {
            appendMessage({
              id: `a-wake-unk-${Date.now()}`,
              sender: 'asistent',
              text: `"${cmd}" samajh nahi aaya — 'top 5 products batao', 'billing kholo', ya 'Sharma ji ke 500 udhaar likh do' bolein.`,
              tier: 'tier_1_in_app',
            });
          }
        }}
      />

      {fallbackToast && (
        <div
          role="status"
          className="fixed bottom-4 left-4 z-50 rounded-xl border border-amber-300 bg-amber-50 px-4 py-2.5 text-xs font-semibold text-amber-900 shadow-lg"
        >
          {fallbackToast}
        </div>
      )}

      {voiceListening && (
        <>
          <div data-testid="sarthi-listening-border" className="sarthi-listening-border" aria-hidden="true" />
          <div className="pointer-events-none fixed top-3 left-1/2 -translate-x-1/2 z-[61] inline-flex items-center gap-2 rounded-full border border-blue-400/45 bg-blue-500/15 px-3.5 py-1 text-xs font-semibold text-blue-800 backdrop-blur-md shadow-sm dark:text-blue-200">
            <span className="h-2 w-2 rounded-full bg-blue-500 animate-ping" />
            Sarthi sun raha hai — ab bolein...
          </div>
        </>
      )}

      {/* In-App Virtual Cursor + Skydive Overlay */}
      <VirtualCursor
        cursor={cursorState}
        onAnimationArrived={handleCursorArrived}
        onConfirmApproval={handleCursorConfirm}
        onCancelApproval={handleCursorCancel}
        onKillSwitch={handleCursorKillSwitch}
      />
      <SkydiveOverlay
        spotlights={overlay.spotlights}
        approvalRequest={overlay.approvalRequest}
        takeoverEvent={overlay.takeoverEvent}
        isVisible={overlay.isVisible}
        onDismissSpotlight={overlay.removeSpotlight}
        onApprove={overlay.handleApprove}
        onCancel={overlay.handleCancel}
        onGuide={overlay.handleGuide}
      />
    </div>
  );
}

export default App;
