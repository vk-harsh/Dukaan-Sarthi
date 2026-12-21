import { useMemo, useState } from 'react';
import { sanitizeUiError, type UILanguage } from '../../i18n/strings';
import { EChart } from '../../screens/hisaab/EChart';
import { Button, Card, Input, Notice, pick, rupees } from '../../ui/kit';
import { RowTable } from './RowTable';
import { type Analysis, type Answer, type ReportKind, withoutCostFields } from './useAnalysis';

const EXAMPLES = [
  { ask: 'sabse zyada kya bika', hi: 'सबसे ज़्यादा क्या बिका', en: 'What sold the most?' },
  { ask: 'aaj ki bikri kitni hui', hi: 'आज की बिक्री कितनी हुई', en: "What are today's sales?" },
  { ask: 'jinka stock kam hai unki list dikhao', hi: 'जिनका स्टॉक कम है उनकी लिस्ट', en: 'List low-stock items' },
  { ask: 'GST kitna bana', hi: 'GST कितना बना', en: 'How much GST was collected?' },
];

const REPORTS: Array<{ kind: ReportKind; label: string; hi: string; en: string; unverified?: boolean }> = [
  { kind: 'forecast', label: 'Agle mahine ka andaza', hi: 'अगले महीने का अंदाज़ा', en: 'Next month forecast' },
  { kind: 'segments', label: 'Kaunsa maal zaroori hai', hi: 'कौन सा माल ज़रूरी है', en: 'Key inventory items' },
  { kind: 'basket', label: 'Saath mein bikne wala maal', hi: 'साथ में बिकने वाला माल', en: 'Bought together' },
  { kind: 'gst', label: 'GST ka hisaab', hi: 'GST का हिसाब', en: 'GST summary' },
  { kind: 'udhaar', label: 'Udhaar ka khatra', hi: 'उधार का ख़तरा', en: 'Credit risk' },
  { kind: 'pricing', label: 'Price Optimizer', hi: 'दाम के सुझाव', en: 'Price suggestions', unverified: true },
  { kind: 'festivals', label: 'Festival Planner', hi: 'त्योहार की तैयारी', en: 'Festival planner', unverified: true },
  { kind: 'clearance', label: 'Dead-Stock Combos', hi: 'रुका माल निकालो', en: 'Slow-stock combos', unverified: true },
];

interface AdvancedAnalysisProps {
  analysis: Analysis;
  isStaff: boolean;
  submissionMode: boolean;
  uiLang: UILanguage;
}

/** Typed questions, ready-made reports and exports, on the shop's own bills or an imported file. */
export function AdvancedAnalysis({ analysis, isStaff, submissionMode, uiLang }: AdvancedAnalysisProps) {
  const { question, setQuestion, runQuestion, loading, answer, explanation, rows, tables } = analysis;
  const [showSql, setShowSql] = useState(false);
  const ready = !loading && tables.length > 0;

  return (
    <div className="space-y-4">
      {analysis.error && <Notice kind="error">{sanitizeUiError(analysis.error, uiLang)}</Notice>}
      {tables.length === 0 && (
        <Notice kind="info">
          {pick(
            uiLang,
            'Pehle bill banaiye ya file laaiye, phir yahan sawaal poochiye.',
            'पहले बिल बनाइए या फ़ाइल लाइए, फिर यहाँ सवाल पूछिए।',
            'Create a bill or import a file first, then ask questions here.'
          )}
        </Notice>
      )}

      <Card title={pick(uiLang, 'Apne data se poochiye', 'अपने डेटा से पूछिए', 'Ask your data')}>
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (ready) void runQuestion();
          }}
        >
          <Input
            label={pick(uiLang, 'Aapka sawaal', 'आपका सवाल', 'Your question')}
            data-agent-id="nl-query-input"
            data-sarthi-id="input.ask_business"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            className="min-w-64 flex-1"
          />
          <Button type="submit" tone="primary" data-agent-id="nl-query-btn" data-sarthi-id="hisaab.ask" disabled={!ready}>
            {loading ? pick(uiLang, 'Dekh rahe hain…', 'देख रहे हैं…', 'Checking…') : pick(uiLang, 'Poochho', 'पूछो', 'Ask')}
          </Button>
        </form>
        <div className="mt-3 flex flex-wrap gap-2" data-agent-id="nl-query-examples">
          {EXAMPLES.map(({ ask, hi, en }) => (
            <Button
              key={ask}
              disabled={!ready}
              onClick={() => {
                setQuestion(ask);
                void runQuestion(ask);
              }}
            >
              {pick(uiLang, ask, hi, en)}
            </Button>
          ))}
        </div>
        <h3 className="mb-2 mt-4 text-base font-semibold">{pick(uiLang, 'Taiyaar report', 'तैयार रिपोर्ट', 'Ready-made reports')}</h3>
        <div className="flex flex-wrap gap-2" data-agent-id="ml-quick-actions">
          {REPORTS.filter((r) => !(submissionMode && r.unverified) && !(isStaff && r.kind === 'pricing')).map(({ kind, label, hi, en }) => (
            <Button
              key={kind}
              data-sarthi-id={`hisaab.report.${kind}`}
              disabled={loading || !analysis.selectedTable}
              onClick={() => void analysis.runReport(kind, pick(uiLang, label, hi, en))}
            >
              {pick(uiLang, label, hi, en)}
            </Button>
          ))}
        </div>
      </Card>

      {answer && (
        <Card title={answer.title} data-agent-id="inline-direct-answer">
          <AnswerText answer={answer} isStaff={isStaff} uiLang={uiLang} />
          {answer.sql && (
            <div className="mt-4 flex flex-wrap gap-2">
              <Button data-agent-id="samjhao-btn" data-sarthi-id="hisaab.explain" onClick={() => void analysis.explain()}>
                {pick(uiLang, 'Samjhao', 'समझाओ', 'Explain')}
              </Button>
              <Button aria-expanded={showSql} onClick={() => setShowSql(!showSql)}>
                {showSql ? pick(uiLang, 'SQL chhupao', 'SQL छुपाओ', 'Hide SQL') : pick(uiLang, 'SQL dikhao', 'SQL दिखाओ', 'Show SQL')}
              </Button>
            </div>
          )}
          {showSql && answer.sql && <code className="mt-3 block break-all font-mono text-sm">{answer.sql}</code>}
          {explanation && (
            <div data-agent-id="samjhao-panel" className="mt-3">
              <Notice kind="info">
                <ul className="list-disc space-y-1 pl-5">
                  {explanation.line_explanations.map((line, i) => (
                    <li key={i}>{uiLang === 'en' ? (line.english || line.hinglish) : line.hinglish}</li>
                  ))}
                </ul>
              </Notice>
            </div>
          )}
        </Card>
      )}

      {answer && <AnswerChart spec={answer.chartSpec} title={answer.title} />}
      {!submissionMode && answer?.pricing && <PriceReasons pricing={answer.pricing} uiLang={uiLang} />}

      {rows.length > 0 && (
        <Card
          title={
            answer
              ? pick(uiLang, `Poori list (${rows.length})`, `पूरी लिस्ट (${rows.length})`, `Full list (${rows.length})`)
              : pick(uiLang, 'Data ki jhalak', 'डेटा की झलक', 'Data preview')
          }
          action={
            <div className="flex flex-wrap gap-2">
              <Button data-agent-id="export-pdf" data-sarthi-id="btn.export_pdf" disabled={loading} onClick={() => void analysis.exportRows('pdf')}>
                PDF
              </Button>
              <Button data-agent-id="export-excel" data-sarthi-id="btn.export_excel" disabled={loading} onClick={() => void analysis.exportRows('xlsx')}>
                Excel
              </Button>
              <Button data-agent-id="export-csv" data-sarthi-id="btn.export_csv" disabled={loading} onClick={() => void analysis.exportRows('csv')}>
                CSV
              </Button>
            </div>
          }
        >
          <RowTable rows={rows} isStaff={isStaff} label={pick(uiLang, 'Data', 'डेटा', 'Data')} />
        </Card>
      )}

      <Alerts analysis={analysis} uiLang={uiLang} />
    </div>
  );
}

function AnswerText({ answer, isStaff, uiLang }: { answer: Answer; isStaff: boolean; uiLang: UILanguage }) {
  if (answer.rows.length === 0) return <p>{pick(uiLang, 'Iska koi record nahi mila.', 'इसका कोई रिकॉर्ड नहीं मिला।', 'No matching records found.')}</p>;
  return (
    <div className="space-y-3">
      <ol className="space-y-1" data-testid="shopkeeper-numbered-results">
        {answer.rows.slice(0, 5).map((row, i) => (
          <li key={i}>
            {i + 1}. {summariseRow(isStaff ? withoutCostFields(row) : row)}
          </li>
        ))}
      </ol>
      <ul className="list-disc space-y-1 pl-5" data-agent-id="insight-item">
        {answer.insights.map((line, i) => (
          <li key={i}>{line.replace(/\*\*/g, '')}</li>
        ))}
      </ul>
      {answer.kpiCards.length > 0 && (
        <dl className="flex flex-wrap gap-x-8 gap-y-2" data-agent-id="kpi-card">
          {answer.kpiCards.map((k) => (
            <div key={k.id}>
              <dt className="text-sm text-slate-600 dark:text-slate-400">{k.title}</dt>
              <dd className="text-xl font-semibold">{k.value}</dd>
            </div>
          ))}
        </dl>
      )}
      {answer.dataPeriod && (
        <p className="text-sm text-slate-600 dark:text-slate-400" data-agent-id="data-period-badge">
          {pick(uiLang, 'Kis samay ka data:', 'किस समय का डेटा:', 'Data period:')} {answer.dataPeriod}
        </p>
      )}
      {answer.interpretedAs && (
        <p className="text-sm text-slate-600 dark:text-slate-400" data-agent-id="did-you-mean">
          {pick(uiLang, 'Maine yeh samjha:', 'मैंने यह समझा:', 'Understood as:')} {answer.interpretedAs}
        </p>
      )}
    </div>
  );
}

const MONEY = /sales|amount|revenue|price/i;
const LABEL = /product|item|customer|category|month|slab|store/i;

/** "Amul Butter · total sales ₹1,200 · units sold 12" */
function summariseRow(row: Record<string, unknown>): string {
  const entries = Object.entries(row).filter(([, v]) => v !== null && v !== '');
  const name = entries.find(([k]) => LABEL.test(k)) ?? entries.find(([, v]) => typeof v === 'string');
  const details = entries
    .filter(([k]) => k !== name?.[0])
    .slice(0, 3)
    .map(([k, v]) => `${k.replace(/_/g, ' ')} ${typeof v === 'number' && MONEY.test(k) ? rupees(v) : String(v)}`);
  return [...(name ? [String(name[1])] : []), ...details].join(' · ');
}

type Series = { type?: string; data?: unknown[] };

/** The server may suggest a pie or a gauge. Pies become sorted bars; a gauge only repeats a number already shown. */
function AnswerChart({ spec, title }: { spec: Record<string, unknown>; title: string }) {
  const option = useMemo(() => {
    const series = (spec.series ?? []) as Series[];
    if (series.length === 0 || series[0].type === 'gauge') return null;
    if (series[0].type !== 'pie') return spec;
    const slices = [...(series[0].data as Array<{ name: string; value: number }>)].sort((a, b) => a.value - b.value);
    return {
      grid: { left: 8, right: 24, top: 8, bottom: 8, containLabel: true },
      tooltip: { trigger: 'axis', confine: true },
      xAxis: { type: 'value' },
      yAxis: { type: 'category', data: slices.map((s) => s.name), axisLabel: { fontSize: 14 } },
      series: [{ type: 'bar', barMaxWidth: 24, itemStyle: { color: '#3b82f6' }, data: slices.map((s) => s.value) }],
    };
  }, [spec]);
  return (
    option && (
      <Card>
        <EChart option={option} height={320} label={title} />
      </Card>
    )
  );
}

function PriceReasons({ pricing, uiLang }: { pricing: NonNullable<Answer['pricing']>; uiLang: UILanguage }) {
  return (
    <Card title={pick(uiLang, 'Daam badalne ki wajah', 'दाम बदलने की वजह', 'Reasons for price suggestions')} data-agent-id="pricing-optimizer-panel">
      <ul className="space-y-2">
        {pricing.suggestions.slice(0, 15).map((s) => (
          <li key={s.product_name}>
            <strong>{s.product_name}</strong>: {rupees(s.current_price)} → {rupees(s.suggested_price)}. {s.reason}
            {s.mrp_note && ` ${s.mrp_note}`}
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** Stock and payment warnings found in the chosen data, which can be an imported file. */
function Alerts({ analysis, uiLang }: { analysis: Analysis; uiLang: UILanguage }) {
  const { alerts } = analysis;
  if (!alerts || alerts.alerts.length + alerts.overdue_payments.length === 0) return null;
  const link = 'inline-flex min-h-[44px] items-center font-semibold text-brand-700 underline dark:text-brand-300';
  return (
    <Card
      title={pick(uiLang, 'Is data mein dhyan dene wali baatein', 'इस डेटा में ध्यान देने वाली बातें', 'Alerts from this data')}
      data-agent-id="smart-alerts-panel"
    >
      <ul className="space-y-2">
        {alerts.alerts.slice(0, 6).map((a, i) => (
          <li key={i}>
            <strong>{a.title}</strong>: {a.detail}
          </li>
        ))}
        {alerts.overdue_payments.slice(0, 6).map((p, i) => (
          <li key={`due-${i}`} className="flex flex-wrap items-center gap-x-3">
            <span>
              <strong>{p.party}</strong>: {rupees(p.due_amount)}, {pick(uiLang, `${p.due_days} din se baaki`, `${p.due_days} दिन से बाकी`, `overdue ${p.due_days} days`)}
            </span>
            {p.whatsapp_url && (
              <a href={p.whatsapp_url} target="_blank" rel="noreferrer" className={link}>
                WhatsApp
              </a>
            )}
          </li>
        ))}
      </ul>
      {alerts.morning_briefing && (
        <a href={alerts.morning_briefing.whatsapp_url} target="_blank" rel="noreferrer" className={link}>
          {pick(uiLang, 'Yeh WhatsApp par bhejo', 'यह WhatsApp पर भेजो', 'Send on WhatsApp')}
        </a>
      )}
    </Card>
  );
}
