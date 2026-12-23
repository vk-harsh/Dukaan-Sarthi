import { useEffect, useState } from 'react';
import { FiAlertTriangle, FiInfo, FiPackage, FiTrendingUp } from 'react-icons/fi';
import type { ForecastWeek, JobAction } from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import type { UILanguage } from '../../i18n/strings';
import { Badge, Button, Card, pick, plural, rupees, Skeleton } from '../../ui/kit';
import { dateLabel } from './conclusions';

interface EvalSummary {
  evaluation_set: string;
  n_obs: number;
  n_windows: number;
  mae: number | null;
  rmse: number | null;
  wape: number | null;
  bias: number | null;
  mase: number | null;
}

interface CandidateRow {
  model: string;
  display_name: string;
  is_baseline: boolean;
  n_obs: number;
  mae: number | null;
  rmse: number | null;
  wape: number | null;
  runtime_ms: number;
}

interface ForecastEvalResponse {
  enough_data: boolean;
  basis_days: number;
  undated_cancellations?: number;
  history_days?: number;
  low_confidence: boolean;
  horizon: number;
  selected_model: string | null;
  display_name: string | null;
  selection_reason: string;
  interval_method?: string;
  interval_coverage_pct: number | null;
  evaluation: EvalSummary | null;
  baseline_comparison: { best_baseline: string; best_baseline_name: string; best_baseline_mae: number; best_baseline_wape: number | null } | null;
  evaluated_at: string;
  tomorrow: { business_date: string; expected: number; low: number | null; high: number | null } | null;
  week: ForecastWeek | null;
  days: Array<{ business_date: string; expected: number; low: number | null; high: number | null }>;
  candidates: CandidateRow[];
}

interface DemandItem {
  product_id: number;
  product_name: string;
  category: string;
  unit: string;
  stock: number | null;
  demand_pattern: 'regular' | 'intermittent' | 'insufficient' | 'none';
  method: string;
  demand_trend: 'rising' | 'falling' | 'stable' | 'unknown';
  days_of_stock_left: number | null;
  expected_depletion_date: string | null;
  suggested_order_qty: number;
  needs_reorder: boolean;
  is_slow_moving: boolean;
  is_dead_stock_candidate: boolean;
  explanation: string;
}

interface DemandResponse {
  as_of_date: string;
  lead_time_note: string;
  counts: { reorder: number; slow_moving: number; dead_stock: number; rising: number; intermittent: number; regular: number };
  items: DemandItem[];
}

interface InsightItem {
  id: string;
  kind: string;
  severity: 'info' | 'good' | 'warning';
  title: string;
  evidence: string;
  date_range: string;
  limitation: string;
  action_screen: 'bill' | 'maal' | 'khata' | 'hisaab' | 'settings';
}

export function PredictiveInsights({
  uiLang,
  role,
  onOpen,
  reloadKey = 0,
}: {
  uiLang: UILanguage;
  role: 'owner' | 'staff';
  onOpen: (target: Omit<JobAction, 'label'>) => void;
  reloadKey?: number;
}) {
  const { request } = useApi();
  const [evalData, setEvalData] = useState<ForecastEvalResponse | null>(null);
  const [demand, setDemand] = useState<DemandResponse | null>(null);
  const [insights, setInsights] = useState<InsightItem[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    setFailed(false);
    // Avoid displaying stale text from a previous language while fetching the newly selected language.
    setEvalData(null);
    setDemand(null);
    setInsights(null);
    Promise.allSettled([
      request<ForecastEvalResponse>('get', `/api/forecast/evaluate?horizon=7&lang=${uiLang}`),
      request<DemandResponse>('get', `/api/demand/products?window_days=90&lang=${uiLang}`),
      request<{ insights: InsightItem[] }>('get', `/api/insights/business?lang=${uiLang}`),
    ]).then(([eRes, dRes, iRes]) => {
      if (!active) return;
      if (eRes.status === 'fulfilled') setEvalData(eRes.value);
      if (dRes.status === 'fulfilled') setDemand(dRes.value);
      if (iRes.status === 'fulfilled') setInsights(iRes.value.insights ?? []);
      if (eRes.status === 'rejected' && dRes.status === 'rejected' && iRes.status === 'rejected') setFailed(true);
    });
    return () => {
      active = false;
    };
  }, [uiLang, role, reloadKey]);

  const t = (hg: string, hi: string, en: string) => pick(uiLang, hg, hi, en);

  if (failed) return null;
  if (!evalData && !demand && !insights) {
    return (
      <div className="grid gap-4 lg:grid-cols-2">
        <Skeleton className="h-44" />
        <Skeleton className="h-44" />
      </div>
    );
  }

  const reorderItems = (demand?.items ?? []).filter((i) => i.needs_reorder && i.suggested_order_qty > 0).slice(0, 5);
  const week = evalData?.week;

  return (
    <div className="space-y-4" data-sarthi-id="hisaab.predictions">
      <div className="grid gap-4 lg:grid-cols-2">
        {/* Tomorrow + 7-day forecast summary with plain-language explanation & technical metrics */}
        <Card
          data-testid="forecast-eval-card"
          title={t('Bikri ka smart andaza', 'बिक्री का स्मार्ट अनुमान', 'Forecast & reliability')}
          subtitle={
            evalData?.enough_data
              ? t(
                  `${evalData.basis_days} din ke bill ke aadhar par`,
                  `${evalData.basis_days} दिन के बिलों के आधार पर`,
                  `Based on ${plural(evalData.basis_days, 'day')} of sales history`
                )
              : t('Kam data — pehle aur bill jodein', 'कम डेटा — पहले और बिल जोड़ें', 'Preliminary — more sales history needed')
          }
          action={
            evalData?.enough_data ? (
              <Badge tone={evalData.low_confidence ? 'warning' : 'info'}>
                {evalData.low_confidence ? t('Kaccha andaza', 'कच्चा अनुमान', 'Preliminary') : t('Jaancha hua', 'परखा हुआ', 'Backtested')}
              </Badge>
            ) : undefined
          }
        >
          {!evalData ? (
            <Skeleton className="h-28" />
          ) : !evalData.enough_data ? (
            <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-4 text-sm text-slate-700 dark:border-slate-700 dark:bg-slate-800/40 dark:text-slate-300">
              <p className="font-medium">{evalData.selection_reason}</p>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                {t(
                  'Kam se kam 7 alag din ke bill chahiye taaki andaza sahi tareeke se ban sake.',
                  'सही अनुमान के लिए कम से कम 7 अलग दिनों के बिल आवश्यक हैं।',
                  'At least 7 separate days of completed bills are required before generating sales predictions.'
                )}
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-700 dark:bg-slate-800/40">
                  <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
                    {t('Kal ki sambhavit bikri', 'कल की संभावित बिक्री', 'Expected sales tomorrow')}
                    {evalData.tomorrow && ` · ${dateLabel(uiLang, evalData.tomorrow.business_date)}`}
                  </p>
                  <p className="mt-1 text-2xl font-bold tabular-nums text-slate-900 dark:text-slate-50" data-testid="tomorrow-forecast">
                    {rupees(evalData.tomorrow?.expected)}
                  </p>
                  {evalData.tomorrow?.low != null && evalData.tomorrow?.high != null && (
                    <p className="mt-0.5 text-xs tabular-nums text-slate-600 dark:text-slate-400">
                      {t('Range:', 'रेंज:', 'Likely range:')} {rupees(evalData.tomorrow.low)} – {rupees(evalData.tomorrow.high)}
                    </p>
                  )}
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-700 dark:bg-slate-800/40">
                  <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
                    {t('Kal se 7 din ka kul', 'कल से 7 दिन का कुल', 'Total for 7 days from tomorrow')}
                    {week && ` · ${dateLabel(uiLang, week.from)} – ${dateLabel(uiLang, week.to)}`}
                  </p>
                  <p className="mt-1 text-2xl font-bold tabular-nums text-slate-900 dark:text-slate-50" data-testid="week-forecast">
                    {rupees(week?.expected)}
                  </p>
                  {week && (
                    <p className="mt-0.5 text-xs tabular-nums text-slate-600 dark:text-slate-400" data-testid="week-daily-mean">
                      {t(`Roz ka ausat ${rupees(week.daily_mean)}`, `रोज़ का औसत ${rupees(week.daily_mean)}`, `${rupees(week.daily_mean)} a day on average`)}
                    </p>
                  )}
                  {evalData.evaluation?.mae != null && (
                    <p className="mt-0.5 text-xs tabular-nums text-slate-600 dark:text-slate-400">
                      {t(
                        `Ausat farq: ${rupees(evalData.evaluation.mae)}/din`,
                        `औसत अंतर: ${rupees(evalData.evaluation.mae)}/दिन`,
                        `Avg past miss: ${rupees(evalData.evaluation.mae)}/day`
                      )}
                    </p>
                  )}
                </div>
              </div>

              {(evalData.undated_cancellations ?? 0) > 0 && (
                <p className="text-xs text-amber-700 dark:text-amber-300" data-testid="forecast-undated-note">
                  {t(
                    `Purane ${evalData.undated_cancellations} cancel bill mein cancel tareekh nahi thi, isliye unhein is itihas se chhoda gaya hai.`,
                    `पुराने ${evalData.undated_cancellations} रद्द बिलों में रद्द तारीख़ दर्ज नहीं थी, इसलिए उन्हें इस इतिहास से छोड़ा गया है।`,
                    `${plural(evalData.undated_cancellations ?? 0, 'older cancelled bill')} without a recorded cancellation date ${(evalData.undated_cancellations ?? 0) === 1 ? 'was' : 'were'} excluded from forecast history.`
                  )}
                </p>
              )}
              <details className="rounded-lg border border-slate-200 px-3 py-2 text-sm dark:border-slate-700" data-testid="how-calculated">
                <summary className="flex min-h-[36px] cursor-pointer items-center gap-2 font-semibold text-slate-800 dark:text-slate-100">
                  <FiInfo aria-hidden="true" className="h-4 w-4 text-brand-600" />
                  {t('Yeh kaise nikala gaya?', 'यह कैसे निकाला गया?', 'How was this calculated?')}
                </summary>
                <div className="mt-2 space-y-2 text-sm text-slate-600 dark:text-slate-400">
                  <p>
                    {t(
                      'App aapke pichhle dinon ki bikri (cancel bill aur wapsi hatakar) par kai tareeke test karta hai aur pichhle hafton mein jo teen sabse sahi rahe, unka ausat dikhata hai. Internet ki zaroorat nahi.',
                      'यह ऐप आपके पिछले दिनों की बिक्री (रद्द बिल व वापसी हटाकर) पर कई तरीके जाँचता है और पिछले हफ़्तों में जो तीन सबसे सही रहे, उनका औसत दिखाता है। इंटरनेट की ज़रूरत नहीं।',
                      'Dukaan Sarthi tests several offline methods on your finished past days (without cancelled bills, less returns) and shows the average of the three that were closest in recent weeks.'
                    )}
                  </p>
                  <p className="text-xs text-slate-500 dark:text-slate-400" data-testid="forecast-refund-date-note">
                    {t(
                      'Hisaab (Reports) baad ki wapsi ko asli bikri wale din se ghatata hai, jabki yahan andaza wapsi ko uske asli din par ghatata hai—isliye kisi pichhle din ka number dono jagah alag ho sakta hai.',
                      'हिसाब (रिपोर्ट) बाद की वापसी को असली बिक्री वाले दिन से घटाता है, जबकि यहाँ अंदाज़ा वापसी को वापसी वाले दिन घटाता है—इसलिए किसी पिछले दिन का नंबर दोनों जगह अलग हो सकता है।',
                      'Reports adjust the original sale date for later refunds, while forecasts subtract refunds on the actual refund business date—so the two views can differ for the same past day.'
                    )}
                  </p>
                  {evalData.evaluation?.wape != null && (
                    <p>
                      {t(
                        `Pichhle ${evalData.evaluation.n_obs} test dinon mein ausat farq ${rupees(evalData.evaluation.mae)} raha (WAPE ${evalData.evaluation.wape}%).`,
                        `पिछले ${evalData.evaluation.n_obs} परीक्षण दिनों में औसत अंतर ${rupees(evalData.evaluation.mae)} रहा (WAPE ${evalData.evaluation.wape}%)।`,
                        `Across ${plural(evalData.evaluation.n_obs, 'historical test day')}, the forecast differed from actual sales by ${rupees(evalData.evaluation.mae)}/day on average (WAPE ${evalData.evaluation.wape}%).`
                      )}
                    </p>
                  )}
                  <details className="pt-1">
                    <summary className="cursor-pointer text-xs font-semibold uppercase tracking-wide text-brand-700 dark:text-brand-300">
                      {t('Technical jaankari', 'तकनीकी जानकारी', 'Technical details')}
                    </summary>
                    <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
                      <dt>{t('Model', 'मॉडल', 'Selected algorithm')}</dt>
                      <dd className="font-mono font-semibold text-slate-800 dark:text-slate-200">{evalData.display_name}</dd>
                      <dt>{t('Evaluation', 'मूल्यांकन', 'Evaluation split')}</dt>
                      <dd className="tabular-nums">{evalData.evaluation?.evaluation_set} ({evalData.evaluation?.n_obs ?? 0} obs)</dd>
                      <dt>MAE / RMSE</dt>
                      <dd className="tabular-nums">
                        {evalData.evaluation?.mae != null ? `${rupees(evalData.evaluation.mae)} / ${rupees(evalData.evaluation.rmse)}` : '—'}
                      </dd>
                      <dt>WAPE / MASE</dt>
                      <dd className="tabular-nums">
                        {evalData.evaluation?.wape != null ? `${evalData.evaluation.wape}%` : '—'} / {evalData.evaluation?.mase ?? '—'}
                      </dd>
                      <dt>{t('Bias', 'पूर्वाग्रह', 'Bias (pred − actual)')}</dt>
                      <dd className="tabular-nums">{evalData.evaluation?.bias != null ? rupees(evalData.evaluation.bias) : '—'}</dd>
                      <dt>{t('Range coverage', 'रेंज कवरेज', 'Measured interval coverage')}</dt>
                      <dd className="tabular-nums">{evalData.interval_coverage_pct != null ? `${evalData.interval_coverage_pct}%` : '—'}</dd>
                    </dl>
                    {evalData.baseline_comparison && (
                      <p className="mt-2 text-xs text-slate-500">
                        {t(
                          `Baseline, unhi dinon par sabse achha simple tareeka (${evalData.baseline_comparison.best_baseline_name}): MAE ${rupees(evalData.baseline_comparison.best_baseline_mae)}`,
                          `Baseline, उन्हीं दिनों पर सबसे अच्छा सरल तरीका (${evalData.baseline_comparison.best_baseline_name}): MAE ${rupees(evalData.baseline_comparison.best_baseline_mae)}`,
                          `Baseline, the best simple method on the same days (${evalData.baseline_comparison.best_baseline_name}): MAE ${rupees(evalData.baseline_comparison.best_baseline_mae)}`
                        )}
                      </p>
                    )}
                    <p className="mt-1 text-xs text-slate-500">{evalData.selection_reason}</p>
                  </details>
                </div>
              </details>
            </div>
          )}
        </Card>

        {/* Evidence-backed BI Insights */}
        <Card
          data-testid="bi-insights-card"
          title={t('Vyapaar ke kaam ke sanket', 'व्यापार के उपयोगी संकेत', 'Business insights')}
          subtitle={t('Sirf asli data par aadharit', 'केवल वास्तविक डेटा पर आधारित', 'Evidence-backed signals from your records')}
        >
          {!insights ? (
            <Skeleton className="h-28" />
          ) : insights.length === 0 ? (
            <p className="text-sm text-slate-600 dark:text-slate-400">
              {t('Aur bill banne par yahan kaam ke sanket dikhenge.', 'और बिल बनने पर यहाँ उपयोगी संकेत दिखेंगे।', 'More actionable insights will appear as sales history grows.')}
            </p>
          ) : (
            <ul className="divide-y divide-slate-100 dark:divide-slate-800">
              {insights.map((ins) => (
                <li key={ins.id} className="flex flex-wrap items-start justify-between gap-2 py-2.5 first:pt-0 last:pb-0">
                  <div className="min-w-0 flex-1">
                    <p className="flex flex-wrap items-center gap-1.5 text-sm font-semibold text-slate-900 dark:text-slate-100">
                      {ins.severity === 'warning' ? (
                        <FiAlertTriangle aria-hidden="true" className="h-4 w-4 shrink-0 text-amber-600" />
                      ) : (
                        <FiTrendingUp aria-hidden="true" className="h-4 w-4 shrink-0 text-emerald-600" />
                      )}
                      {ins.title}
                    </p>
                    <p className="mt-0.5 text-xs text-slate-600 dark:text-slate-400">
                      {ins.evidence} · {ins.date_range}
                    </p>
                    <p className="text-xs text-slate-500 dark:text-slate-500">{ins.limitation}</p>
                  </div>
                  <Button
                    className="px-3 text-sm"
                    onClick={() => onOpen({ screen: ins.action_screen })}
                  >
                    {t('Dekhein', 'देखें', 'Open')}
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {/* Product demand & smart reorder recommendations */}
      {demand && (reorderItems.length > 0 || demand.counts.slow_moving > 0 || demand.counts.dead_stock > 0) && (
        <Card
          data-testid="demand-reorder-card"
          title={t('Maal mangwane ki salah', 'माल मँगवाने की सलाह', 'Demand & reorder recommendations')}
          subtitle={demand.lead_time_note}
          action={
            <Button onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}>
              <FiPackage aria-hidden="true" className="h-4 w-4" />
              {t('Maal kholein', 'माल खोलें', 'Open inventory')}
            </Button>
          }
        >
          <div className="mb-3 flex flex-wrap gap-2 text-xs">
            <Badge tone={demand.counts.reorder > 0 ? 'warning' : 'good'}>
              {t(`${demand.counts.reorder} mangwana hai`, `${demand.counts.reorder} मँगवाना है`, `${plural(demand.counts.reorder, 'item')} to reorder`)}
            </Badge>
            <Badge tone="neutral">
              {t(`${demand.counts.regular} roz bikte`, `${demand.counts.regular} नियमित`, `${demand.counts.regular} regular`)}
            </Badge>
            <Badge tone="neutral">
              {t(`${demand.counts.intermittent} ruk-rukkar`, `${demand.counts.intermittent} कभी-कभार`, `${demand.counts.intermittent} intermittent (SBA)`)}
            </Badge>
            {demand.counts.dead_stock > 0 && (
              <Badge tone="danger">
                {t(`${demand.counts.dead_stock} 60+ din se band`, `${demand.counts.dead_stock} 60+ दिन बंद`, `${demand.counts.dead_stock} idle 60+ days`)}
              </Badge>
            )}
          </div>
          {reorderItems.length > 0 && (
            <ul className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
              {reorderItems.map((it) => (
                <li key={it.product_id} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-slate-900 dark:text-slate-100">{it.product_name}</span>
                      <Badge tone={it.demand_pattern === 'intermittent' ? 'info' : 'neutral'}>
                        {it.demand_pattern === 'intermittent' ? 'Croston/SBA' : 'EWMA'}
                      </Badge>
                      {it.demand_trend === 'rising' && (
                        <Badge tone="good">{t('Badh rahi hai', 'माँग बढ़ रही', 'Rising')}</Badge>
                      )}
                    </div>
                    <p className="mt-0.5 text-xs text-slate-600 dark:text-slate-400">{it.explanation}</p>
                    {it.expected_depletion_date && (
                      <p className="text-xs text-slate-500 dark:text-slate-400">
                        {t('Sambhavit khatam tareekh:', 'संभावित समाप्ति:', 'Est. depletion:')} ~{dateLabel(uiLang, it.expected_depletion_date)}
                      </p>
                    )}
                  </div>
                  <div className="shrink-0 text-right tabular-nums">
                    <p className="text-xs text-slate-500 dark:text-slate-400">{t('Order sujhav', 'ऑर्डर सुझाव', 'Suggested order')}</p>
                    <p className="text-base font-bold text-brand-700 dark:text-brand-300">
                      {it.suggested_order_qty} {it.unit}
                    </p>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}
    </div>
  );
}
