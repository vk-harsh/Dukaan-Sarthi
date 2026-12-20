import { useCallback, useEffect, useRef, useState } from 'react';
import {
  type ImportHealthReport,
  type MLAlertsResponse,
  type MLPricingResponse,
  useExports,
  useIngest,
  useInsights,
  useML,
  useNLToSQL,
} from '../../hooks/useApi';

type Row = Record<string, unknown>;
type Insights = Awaited<ReturnType<ReturnType<typeof useInsights>['generateInsights']>>;
type Explanation = Awaited<ReturnType<ReturnType<typeof useNLToSQL>['explainSQL']>>;
export type ReportKind = 'forecast' | 'pricing' | 'segments' | 'basket' | 'festivals' | 'clearance' | 'gst' | 'udhaar';

export interface Answer {
  title: string;
  rows: Row[];
  insights: string[];
  kpiCards: Insights['kpi_cards'];
  chartSpec: Insights['chart_spec'];
  sql?: string; // only for a typed question
  dataPeriod?: string;
  interpretedAs?: string;
  pricing?: MLPricingResponse;
}

const isCostField = (name: string) => /cost|profit|margin/i.test(name);

export function withoutCostFields(row: Row): Row {
  return Object.fromEntries(Object.entries(row).filter(([key]) => !isCostField(key)));
}

/** Imported files, typed questions and ready-made reports. Lives above the screens so the assistant can ask too. */
export function useAnalysis() {
  const ingest = useIngest();
  const { generateSQL, executeQuery, explainSQL } = useNLToSQL();
  const { generateInsights } = useInsights();
  const { downloadExport } = useExports();
  const ml = useML();

  const [tables, setTables] = useState<string[]>([]);
  const [selectedTable, setSelectedTable] = useState('');
  const [sampleRows, setSampleRows] = useState<Row[]>([]);
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [explanation, setExplanation] = useState<Explanation | null>(null);
  const [alerts, setAlerts] = useState<MLAlertsResponse | null>(null);
  const [healthReport, setHealthReport] = useState<ImportHealthReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const show = (next: Answer | null) => {
    setAnswer(next);
    setExplanation(null);
  };

  const refreshTables = useCallback(async () => {
    try {
      const { tables: found } = await ingest.listTables();
      setTables(found);
      // Own bills lead once the shop has its own product list. Before that, a practice bill must not hide the
      // imported or demo data.
      const imported = found.find((t) => t !== 'shop_sales' && t !== 'shop_stock');
      const ownShop = found.includes('shop_sales') && found.includes('shop_stock');
      setSelectedTable((current) => (found.includes(current) ? current : ownShop ? 'shop_sales' : imported ?? found[0] ?? ''));
    } catch {
      // Backend might still be warming up
    }
  }, [ingest.listTables]);

  const latestTable = useRef(selectedTable);
  latestTable.current = selectedTable;
  useEffect(() => {
    setAlerts(null);
    setSampleRows([]);
    if (!selectedTable) return;
    const stillSelected = () => latestTable.current === selectedTable;
    executeQuery(`SELECT * FROM "${selectedTable}" LIMIT 50`)
      .then((r) => stillSelected() && setSampleRows(r.rows))
      .catch(() => undefined); // an imported file can be removed while its preview loads
    ml.getAlerts(selectedTable)
      .then((a) => stillSelected() && setAlerts(a))
      .catch(() => undefined); // files without stock or dues have no alerts
  }, [selectedTable]);

  const work = async <T,>(task: () => Promise<T>): Promise<T | null> => {
    setLoading(true);
    setError(null);
    try {
      return await task();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      return null;
    } finally {
      setLoading(false);
    }
  };

  const selectTable = (table: string) => {
    setSelectedTable(table);
    show(null);
  };

  const runQuestion = async (text: string = question): Promise<Answer | null> => {
    const q = text.trim();
    if (!q || tables.length === 0) return null;
    show(null);
    return work(async () => {
      const ordered = selectedTable ? [selectedTable, ...tables.filter((t) => t !== selectedTable)] : tables;
      const res = await generateSQL(q, ordered);
      const ins = await generateInsights(res.rows, q);
      const next: Answer = {
        title: q,
        rows: res.rows,
        insights: res.ml_summary ? [res.ml_summary, ...ins.insights] : ins.insights,
        kpiCards: ins.kpi_cards,
        chartSpec: ins.chart_spec,
        sql: res.sql,
        dataPeriod: res.data_period,
        interpretedAs: res.interpreted_as,
      };
      show(next);
      return next;
    });
  };

  const runReport = (kind: ReportKind, title: string) =>
    work(async () => {
      const reports: Record<ReportKind, () => Promise<{ rows: Row[]; notes: string[]; pricing?: MLPricingResponse }>> = {
        forecast: () => ml.forecast(selectedTable).then((r) => ({ rows: r.predictions as unknown as Row[], notes: [r.summary] })),
        pricing: () => ml.getPricing(selectedTable).then((r) => ({ rows: r.suggestions as unknown as Row[], notes: [r.summary], pricing: r })),
        segments: () => ml.getSegments(selectedTable).then((r) => ({ rows: r.segments, notes: [r.summary] })),
        basket: () => ml.getBasket(selectedTable).then((r) => ({ rows: r.pairs, notes: [r.summary] })),
        festivals: () => ml.getFestivals(selectedTable).then((r) => ({ rows: r.plans, notes: [r.summary] })),
        clearance: () => ml.getClearance(selectedTable).then((r) => ({ rows: r.combos, notes: [r.summary] })),
        gst: () => ml.getGST(selectedTable).then((r) => ({ rows: r.slabs, notes: [r.summary] })),
        udhaar: () => ml.getUdhaar(selectedTable).then((r) => ({ rows: r.customers, notes: [r.summary, r.scoring_note] })),
      };
      const { rows, notes, pricing } = await reports[kind]();
      const ins = await generateInsights(rows, title);
      show({ title, rows, insights: [...notes, ...ins.insights], kpiCards: ins.kpi_cards, chartSpec: ins.chart_spec, pricing });
    });

  const openImport = (load: () => ReturnType<typeof ingest.ingestFile>) =>
    work(async () => {
      const res = await load();
      await refreshTables();
      selectTable(res.table_name);
      setHealthReport(res.health_report ?? null);
    });

  const rows = answer?.rows ?? sampleRows;
  const exportRows = async (format: 'pdf' | 'xlsx' | 'csv') => {
    if (rows.length === 0) return;
    await work(async () => {
      const res = await generateInsights(rows, answer?.title || selectedTable, 'INR', format);
      if (res.export_filename) await downloadExport(res.export_filename);
    });
  };

  const explain = async () => {
    const sql = answer?.sql;
    if (sql) await work(async () => setExplanation(await explainSQL(sql)));
  };

  /** The server already redacts for staff; this clears what the owner had left on the screen. */
  const hideCosts = () =>
    setAnswer(
      (a) =>
        a && {
          ...a,
          rows: a.rows.map(withoutCostFields),
          insights: a.insights.filter((line) => !isCostField(line)),
          kpiCards: a.kpiCards.filter((k) => !isCostField(k.title)),
          pricing: undefined,
        }
    );

  return {
    tables,
    selectedTable,
    selectTable,
    refreshTables,
    rows,
    question,
    setQuestion,
    answer,
    explanation,
    explain,
    alerts,
    healthReport,
    loading,
    error,
    setError,
    runQuestion,
    runReport,
    exportRows,
    hideCosts,
    loadSample: (filename: string) => openImport(() => ingest.loadSampleDataset(filename)),
    uploadFile: (file: File) => openImport(() => ingest.ingestUpload(file)),
    importPath: (path: string) => openImport(() => ingest.ingestFile(path)),
    listSamples: ingest.listSampleDatasets,
  };
}

export type Analysis = ReturnType<typeof useAnalysis>;
