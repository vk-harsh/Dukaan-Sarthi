import { useEffect, useMemo, useState, type ReactNode } from 'react';
import {
  FiAlertTriangle,
  FiArrowRight,
  FiBookOpen,
  FiCreditCard,
  FiFileText,
  FiMic,
  FiPackage,
  FiShoppingBag,
  FiTrendingUp,
} from 'react-icons/fi';
import type {
  Bill,
  Hisaab,
  HomeSummary,
  JobAction,
  KhataBalance,
  Product,
  SalesForecast,
  StockStatus,
  TodayJobs,
} from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import { localeFor, sanitizeUiError, type UILanguage } from '../../i18n/strings';
import { Badge, Button, Card, KpiCard, Notice, PageHeader, pick, plural, rupees, Skeleton } from '../../ui/kit';
import { formatINRCompact } from '../../utils/formatters';
import { bestDayTitle, dateLabel, daysSinceOpening, paymentName, share, weekdayName, weekdayOf } from '../hisaab/conclusions';
import { PaymentBreakdown } from '../hisaab/PaymentBreakdown';
import { SalesChart } from '../hisaab/SalesChart';
import {
  avgBillAmount,
  barHeightPct,
  compareToLastWeek,
  type HomeViewMode,
  periodDeltaPct,
  readHomeViewMode,
  sumDaysRupees,
  writeHomeViewMode,
} from './homeView';

interface HomeScreenProps {
  role: 'owner' | 'staff';
  uiLang: UILanguage;
  dark?: boolean;
  onOpen: (target: Omit<JobAction, 'label'>) => void;
  onOpenDaybook: () => void;
  onSpeak: () => void;
  onReady: () => void;
  onLoadDemo?: () => void;
}

/** What a shop without a single bill still has to do, or null once it is running. */
type NewShop = { hasProducts: boolean } | null;

const PRO_PERIODS = [7, 30, 90] as const;

export function HomeScreen({ role, uiLang, dark = false, onOpen, onOpenDaybook, onSpeak, onReady, onLoadDemo }: HomeScreenProps) {
  const { request } = useApi();
  const [home, setHome] = useState<HomeSummary | null>(null);
  const [newShop, setNewShop] = useState<NewShop>(null);
  const [error, setError] = useState<string | null>(null);
  const [jobs, setJobs] = useState<TodayJobs | null>(null);
  const [jobsFailed, setJobsFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [viewMode, setViewMode] = useState<HomeViewMode>(readHomeViewMode);

  // Detailed / Professional mode analytics state (loaded only when pro mode is active and shop has data)
  const [proPeriod, setProPeriod] = useState<number>(30);
  const [hisaab, setHisaab] = useState<Hisaab | null>(null);
  const [forecast, setForecast] = useState<SalesForecast | null>(null);
  const [stockStatus, setStockStatus] = useState<StockStatus | null>(null);
  const [balances, setBalances] = useState<KhataBalance[]>([]);
  const [recentBills, setRecentBills] = useState<Bill[]>([]);
  const [proLoading, setProLoading] = useState(false);

  const owner = role === 'owner';

  const changeViewMode = (next: HomeViewMode) => {
    setViewMode(next);
    writeHomeViewMode(next);
  };

  useEffect(() => {
    let current = true;
    const load = async () => {
      const summary = await request<HomeSummary>('get', '/api/home');
      const quiet = summary.khata_due === 0 && summary.last_week_sales === null && summary.last_7_days.every((d) => d.total === 0);
      let fresh: NewShop = null;
      if (quiet) {
        // A week's holiday looks the same from the summary, so ask whether any bill exists at all.
        const [{ bills }, { products }] = await Promise.all([
          request<{ bills: Bill[] }>('get', '/api/bills?limit=1'),
          request<{ products: Product[] }>('get', '/api/products?limit=1'),
        ]);
        if (bills.length === 0) fresh = { hasProducts: products.length > 0 };
      }
      if (!current) return;
      setNewShop(fresh);
      setHome(summary);
      setError(null);
    };
    load().catch((e) => current && setError(sanitizeUiError(e, uiLang)));
    return () => {
      current = false;
    };
  }, [attempt, role]);

  useEffect(() => {
    let current = true;
    request<TodayJobs>('get', `/api/home/jobs?lang=${uiLang}`)
      .then((j) => {
        if (!current) return;
        setJobs(j);
        setJobsFailed(false);
      })
      .catch(() => current && setJobsFailed(true));
    return () => {
      current = false;
    };
  }, [uiLang, role, attempt]);

  // Detailed dashboard fetches real reports, stock status, dues, and recent bills (never blocks Simple Home or staff auth).
  useEffect(() => {
    if (viewMode !== 'pro' || newShop !== null || !home) return;
    let current = true;
    setProLoading(true);
    Promise.allSettled([
      request<Hisaab>('get', `/api/hisaab?days=${proPeriod}`),
      request<SalesForecast>('get', `/api/forecast/sales?days=7&lang=${uiLang}`),
      request<StockStatus>('get', '/api/stock/status'),
      request<{ balances: KhataBalance[] }>('get', '/api/khata/balances'),
      request<{ bills: Bill[] }>('get', '/api/bills?limit=6'),
    ])
      .then(([hRes, fRes, sRes, kRes, bRes]) => {
        if (!current) return;
        if (hRes.status === 'fulfilled') setHisaab(hRes.value);
        if (fRes.status === 'fulfilled') setForecast(fRes.value);
        if (sRes.status === 'fulfilled') setStockStatus(sRes.value);
        if (kRes.status === 'fulfilled') setBalances(kRes.value.balances ?? []);
        if (bRes.status === 'fulfilled') setRecentBills(bRes.value.bills ?? []);
      })
      .finally(() => {
        if (current) setProLoading(false);
      });
    return () => {
      current = false;
    };
  }, [viewMode, proPeriod, uiLang, role, attempt, newShop, Boolean(home)]);

  const ready = Boolean((home || error) && (jobs || jobsFailed));
  useEffect(() => {
    if (ready) onReady();
  }, [ready]);

  const todayDisplay = home
    ? `${weekdayName(uiLang, weekdayOf(home.business_date))}, ${dateLabel(uiLang, home.business_date)}`
    : undefined;

  const modeSwitcher = (
    <div
      role="group"
      aria-label={pick(uiLang, 'Home dikhane ka tareeka', 'होम दिखाने का तरीका', 'Home view style')}
      className="inline-flex rounded-lg border border-slate-300 bg-white p-0.5 shadow-sm dark:border-slate-700 dark:bg-slate-900"
    >
      <ViewModeButton id="home.mode.simple" active={viewMode === 'simple'} onClick={() => changeViewMode('simple')}>
        {pick(uiLang, 'Seedha', 'सरल', 'Simple')}
      </ViewModeButton>
      <ViewModeButton id="home.mode.pro" active={viewMode === 'pro'} onClick={() => changeViewMode('pro')}>
        {pick(uiLang, 'Vistaar', 'विस्तार', 'Detailed')}
      </ViewModeButton>
    </div>
  );

  return (
    <div className="space-y-5 min-w-0" data-sarthi-id="section.dashboard_kpis">
      <PageHeader
        title={
          viewMode === 'pro'
            ? pick(uiLang, 'Vyapaar ka vistaar', 'व्यापार का विस्तार', 'Business Overview')
            : pick(uiLang, 'Aaj ki dukaan', 'आज की दुकान', "Today's Shop")
        }
        subtitle={todayDisplay}
        actions={
          <>
            {viewMode === 'pro' && !newShop && (
              <div
                role="group"
                aria-label={pick(uiLang, 'Report ki avadhi', 'रिपोर्ट की अवधि', 'Overview period')}
                className="inline-flex rounded-lg border border-slate-300 bg-white p-0.5 dark:border-slate-700 dark:bg-slate-900"
              >
                {PRO_PERIODS.map((n) => (
                  <button
                    key={n}
                    type="button"
                    data-sarthi-id={`home.period.${n}`}
                    aria-pressed={proPeriod === n}
                    onClick={() => setProPeriod(n)}
                    className={`min-h-[38px] rounded-md px-2.5 text-sm font-semibold whitespace-nowrap transition-colors ${
                      proPeriod === n
                        ? 'bg-brand-600 text-white'
                        : 'text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800'
                    }`}
                  >
                    {pick(uiLang, `${n}d`, `${n} दिन`, `${n}d`)}
                  </button>
                ))}
              </div>
            )}
            {modeSwitcher}
          </>
        }
      />

      {error && (
        <Notice kind="error">
          <div className="flex flex-wrap items-center gap-3">
            <span>
              {pick(uiLang, 'Aaj ka hisaab nahi khul paaya.', 'आज का हिसाब नहीं खुल पाया।', "Could not load today's summary.")} {error}
            </span>
            <Button onClick={() => setAttempt(attempt + 1)}>
              {pick(uiLang, 'Dobara koshish', 'दोबारा कोशिश', 'Try again')}
            </Button>
          </div>
        </Notice>
      )}

      {newShop ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <FirstSteps
            hasProducts={newShop.hasProducts}
            role={role}
            uiLang={uiLang}
            onOpen={onOpen}
            onLoadDemo={onLoadDemo}
          />
          <QuickActionsGrid role={role} uiLang={uiLang} onOpen={onOpen} onSpeak={onSpeak} emphasizeBill={false} />
        </div>
      ) : viewMode === 'simple' ? (
        <SimpleHomeBody
          home={home}
          jobs={jobs}
          jobsFailed={jobsFailed}
          role={role}
          uiLang={uiLang}
          onOpen={onOpen}
          onOpenDaybook={onOpenDaybook}
          onSpeak={onSpeak}
        />
      ) : (
        <DetailedHomeBody
          home={home}
          hisaab={hisaab}
          forecast={forecast}
          stockStatus={stockStatus}
          balances={balances}
          recentBills={recentBills}
          jobs={jobs}
          jobsFailed={jobsFailed}
          proPeriod={proPeriod}
          proLoading={proLoading}
          owner={owner}
          role={role}
          uiLang={uiLang}
          dark={dark}
          onOpen={onOpen}
          onOpenDaybook={onOpenDaybook}
          onSpeak={onSpeak}
        />
      )}
    </div>
  );
}

function SimpleHomeBody({
  home,
  jobs,
  jobsFailed,
  role,
  uiLang,
  onOpen,
  onOpenDaybook,
  onSpeak,
}: {
  home: HomeSummary | null;
  jobs: TodayJobs | null;
  jobsFailed: boolean;
  role: 'owner' | 'staff';
  uiLang: UILanguage;
  onOpen: (target: Omit<JobAction, 'label'>) => void;
  onOpenDaybook: () => void;
  onSpeak: () => void;
}) {
  return (
    <>
      <div className="grid gap-4 lg:grid-cols-2">
        <TodaySalesHero home={home} uiLang={uiLang} />
        <QuickActionsGrid role={role} uiLang={uiLang} onOpen={onOpen} onSpeak={onSpeak} emphasizeBill />
      </div>

      {home ? (
        <div className="grid gap-3 sm:grid-cols-3">
          <KpiCard
            id="home.cash"
            label={pick(uiLang, 'Galle mein aaj ka cash', 'गल्ले में आज का नकद', 'Cash in drawer')}
            value={rupees(home.cash_in_drawer)}
            hint={pick(uiLang, 'Daybook dekhein', 'रोज़नामचा देखें', 'Open daybook')}
            icon={<FiCreditCard className="h-4 w-4" />}
            accent="emerald"
            onClick={onOpenDaybook}
          />
          <KpiCard
            id="home.khata"
            label={pick(uiLang, 'Udhaar lena baaki', 'उधार लेना बाकी', 'Outstanding dues')}
            value={rupees(home.khata_due)}
            hint={pick(uiLang, 'Khata kholein', 'खाता खोलें', 'View customer credit')}
            icon={<FiBookOpen className="h-4 w-4" />}
            accent={home.khata_due > 0 ? 'amber' : undefined}
            onClick={() => onOpen({ screen: 'khata' })}
          />
          <KpiCard
            id="home.low_stock"
            label={pick(uiLang, 'Maal khatam ya kam', 'माल ख़त्म या कम', 'Low or out of stock')}
            value={pick(
              uiLang,
              `${home.low_stock_count} cheez`,
              `${home.low_stock_count} चीज़`,
              plural(home.low_stock_count, 'item')
            )}
            hint={pick(uiLang, 'Stock list dekhein', 'स्टॉक सूची देखें', 'Review inventory')}
            icon={<FiPackage className="h-4 w-4" />}
            accent={home.low_stock_count > 0 ? 'amber' : 'emerald'}
            onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}
          />
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-3">
          <Skeleton className="h-28" />
          <Skeleton className="h-28" />
          <Skeleton className="h-28" />
        </div>
      )}

      <Jobs jobs={jobs} failed={jobsFailed} uiLang={uiLang} onAction={onOpen} />
      {home && <WeekStrip home={home} uiLang={uiLang} pro={false} onOpen={() => onOpen({ screen: 'hisaab' })} />}
    </>
  );
}

function DetailedHomeBody({
  home,
  hisaab,
  forecast,
  stockStatus,
  balances,
  recentBills,
  jobs,
  jobsFailed,
  proPeriod,
  proLoading,
  owner,
  role,
  uiLang,
  dark,
  onOpen,
  onOpenDaybook,
  onSpeak,
}: {
  home: HomeSummary | null;
  hisaab: Hisaab | null;
  forecast: SalesForecast | null;
  stockStatus: StockStatus | null;
  balances: KhataBalance[];
  recentBills: Bill[];
  jobs: TodayJobs | null;
  jobsFailed: boolean;
  proPeriod: number;
  proLoading: boolean;
  owner: boolean;
  role: 'owner' | 'staff';
  uiLang: UILanguage;
  dark: boolean;
  onOpen: (target: Omit<JobAction, 'label'>) => void;
  onOpenDaybook: () => void;
  onSpeak: () => void;
}) {
  const chartDays = useMemo(() => (hisaab ? daysSinceOpening(hisaab) : []), [hisaab]);
  const delta = hisaab ? periodDeltaPct(hisaab.total, hisaab.previous_total) : null;
  const cmp = home ? compareToLastWeek(home.sales, home.last_week_sales) : { kind: 'missing' as const };
  const lastWeekLabel = home ? `${weekdayName(uiLang, weekdayOf(home.last_week_date), true)}, ${dateLabel(uiLang, home.last_week_date)}` : '';
  const lowItems = (stockStatus?.items ?? []).filter((i) => i.status === 'out' || i.status === 'low').slice(0, 5);
  const topDues = [...balances].filter((b) => b.balance > 0).sort((a, b) => b.oldest_due_days - a.oldest_due_days || b.balance - a.balance).slice(0, 5);
  const coveredPct = Math.floor(hisaab?.profit_covers_pct ?? 0);

  return (
    <>
      {/* ROW 1 — Compact Quick Actions Bar */}
      <div className="flex flex-wrap items-center gap-2">
        <Button tone="primary" data-sarthi-id="home.new_bill" onClick={() => onOpen({ screen: 'bill' })}>
          <FiShoppingBag aria-hidden="true" className="h-4 w-4" />
          {pick(uiLang, 'Naya bill', 'नया बिल', 'New Bill')}
        </Button>
        <Button data-sarthi-id="home.add_udhaar" onClick={() => onOpen({ screen: 'khata' })}>
          <FiBookOpen aria-hidden="true" className="h-4 w-4" />
          {pick(uiLang, 'Udhaar likho', 'उधार लिखो', 'Record Credit')}
        </Button>
        {role === 'owner' ? (
          <Button data-sarthi-id="home.stock_in" onClick={() => onOpen({ screen: 'maal', maal: { tab: 'purchase' } })}>
            <FiPackage aria-hidden="true" className="h-4 w-4" />
            {pick(uiLang, 'Maal aaya', 'माल आया', 'Record Purchase')}
          </Button>
        ) : (
          <Button data-sarthi-id="home.stock" onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}>
            <FiPackage aria-hidden="true" className="h-4 w-4" />
            {pick(uiLang, 'Maal dekho', 'माल देखो', 'View Inventory')}
          </Button>
        )}
        <Button data-sarthi-id="home.speak" onClick={onSpeak}>
          <FiMic aria-hidden="true" className="h-4 w-4" />
          {pick(uiLang, 'Bolkar karo', 'बोलकर करो', 'Use Voice')}
        </Button>
      </div>

      {/* ROW 2 — Key Performance Indicators (balanced two-tier grid: financial summary + live balances) */}
      <div className="space-y-3">
        <div className={`grid gap-3 sm:grid-cols-2 ${owner ? 'xl:grid-cols-4' : 'lg:grid-cols-3'}`}>
          <KpiCard
            id="home.sales_card"
            testId="home-sales"
            label={pick(uiLang, 'Aaj ki bikri (wapsi ghatakar)', 'आज की बिक्री (वापसी घटाकर)', "Today's sales (net)")}
            value={rupees(home?.sales)}
            accent="blue"
            icon={<FiTrendingUp className="h-4 w-4" />}
            delta={
              cmp.kind === 'up'
                ? `▲ ${rupees(cmp.amount)}`
                : cmp.kind === 'down'
                  ? `▼ ${rupees(cmp.amount)}`
                  : cmp.kind === 'same'
                    ? pick(uiLang, 'Barabar', 'बराबर', 'Unchanged')
                    : undefined
            }
            deltaTone={cmp.kind === 'up' ? 'good' : cmp.kind === 'down' ? 'danger' : 'neutral'}
            hint={
              <span data-testid="home-comparison">
                {home ? comparison(home, uiLang, true) : ''}
              </span>
            }
          />

          <KpiCard
            id="home.period_sales"
            label={pick(uiLang, `Kul bikri (${proPeriod} din)`, `कुल बिक्री (${proPeriod} दिन)`, `Net sales (${proPeriod}d)`)}
            value={hisaab ? rupees(hisaab.total) : proLoading ? '…' : '—'}
            icon={<FiFileText className="h-4 w-4" />}
            delta={
              delta !== null
                ? `${delta > 0 ? '▲ +' : delta < 0 ? '▼ ' : ''}${delta}%`
                : undefined
            }
            deltaTone={delta !== null ? (delta > 0 ? 'good' : delta < 0 ? 'danger' : 'neutral') : 'neutral'}
            hint={
              hisaab
                ? delta !== null
                  ? pick(uiLang, `pichhle ${proPeriod} din se`, `पिछले ${proPeriod} दिन से`, `vs prior ${proPeriod}d`)
                  : pick(uiLang, `${hisaab.bills.toLocaleString('en-IN')} bill`, `${hisaab.bills.toLocaleString('en-IN')} बिल`, plural(hisaab.bills, 'bill'))
                : undefined
            }
            onClick={() => onOpen({ screen: 'hisaab' })}
          />

          {owner && (
            <KpiCard
              id="home.gross_profit"
              testId="home-profit"
              label={pick(uiLang, `Kul munafa (${proPeriod} din)`, `कुल मुनाफ़ा (${proPeriod} दिन)`, `Gross profit (${proPeriod}d)`)}
              value={hisaab ? rupees(hisaab.profit) : proLoading ? '…' : '—'}
              accent={hisaab && coveredPct < 100 ? 'amber' : 'emerald'}
              delta={
                hisaab && hisaab.bills > 0 && coveredPct < 100
                  ? pick(uiLang, `${coveredPct}% cost known`, `${coveredPct}% ख़रीद दाम`, `${coveredPct}% cost known`)
                  : undefined
              }
              deltaTone="warning"
              hint={
                hisaab && hisaab.bills > 0
                  ? hisaab.profit == null
                    ? pick(uiLang, 'Kharid daam daalein', 'ख़रीद दाम डालें', 'Add purchase costs to compute')
                    : coveredPct < 100
                      ? pick(uiLang, 'Adhoora andaza — baaki cost daalein', 'अधूरा अनुमान — बाकी दाम डालें', 'Partial estimate — add missing costs')
                      : pick(uiLang, 'Poori cost shamil', 'पूरी लागत शामिल', '100% cost coverage')
                  : undefined
              }
              onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}
            />
          )}

          <KpiCard
            id="home.avg_bill_card"
            testId="home-avg-bill"
            label={pick(uiLang, 'Aaj ka ausat bill', 'आज का औसत बिल', 'Avg bill today')}
            value={home ? rupees(avgBillAmount(home.sales, home.bills)) : '—'}
            hint={
              home && (
                <span data-testid="home-last-week">
                  {pick(
                    uiLang,
                    `${home.bills} bill · Pichhle ${lastWeekLabel}: ${home.last_week_sales === null ? '—' : rupees(home.last_week_sales)}`,
                    `${home.bills} बिल · पिछले ${lastWeekLabel}: ${home.last_week_sales === null ? '—' : rupees(home.last_week_sales)}`,
                    `${plural(home.bills, 'bill')} · Last ${lastWeekLabel}: ${home.last_week_sales === null ? '—' : rupees(home.last_week_sales)}`
                  )}
                </span>
              )
            }
            onClick={() => onOpen({ screen: 'bill' })}
          />
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          <KpiCard
            id="home.cash"
            label={pick(uiLang, 'Galle mein aaj ka cash', 'गल्ले में आज का नकद', 'Cash in drawer')}
            value={rupees(home?.cash_in_drawer)}
            accent="emerald"
            icon={<FiCreditCard className="h-4 w-4" />}
            hint={pick(uiLang, 'Sirf cash · Daybook dekhein', 'सिर्फ़ नकद · रोज़नामचा देखें', 'Cash only · Open daybook')}
            onClick={onOpenDaybook}
          />

          <KpiCard
            id="home.khata"
            label={pick(uiLang, 'Udhaar lena baaki', 'उधार लेना बाकी', 'Outstanding credit')}
            value={rupees(home?.khata_due)}
            accent={home && home.khata_due > 0 ? 'amber' : undefined}
            icon={<FiBookOpen className="h-4 w-4" />}
            hint={pick(
              uiLang,
              `${balances.filter((b) => b.balance > 0).length} grahak`,
              `${balances.filter((b) => b.balance > 0).length} ग्राहक`,
              plural(balances.filter((b) => b.balance > 0).length, 'customer')
            )}
            onClick={() => onOpen({ screen: 'khata' })}
          />

          <KpiCard
            id="home.low_stock"
            label={pick(uiLang, 'Maal khatam ya kam', 'माल ख़त्म या कम', 'Low or out of stock')}
            value={home ? pick(uiLang, `${home.low_stock_count} cheez`, `${home.low_stock_count} चीज़`, plural(home.low_stock_count, 'item')) : '—'}
            accent={home && home.low_stock_count > 0 ? 'amber' : 'emerald'}
            icon={<FiPackage className="h-4 w-4" />}
            hint={pick(uiLang, 'Stock list dekhein', 'स्टॉक सूची देखें', 'Review inventory')}
            onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}
          />
        </div>
      </div>

      {/* ROW 3 — Business Performance (Sales Trend + Payment Breakdown) */}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card
          className="lg:col-span-2 min-w-0"
          title={pick(uiLang, `Bikri ka rujhaan (${proPeriod} din)`, `बिक्री का रुझान (${proPeriod} दिन)`, `Sales trend (${proPeriod} days)`)}
          subtitle={
            forecast?.enough_data
              ? forecast.message
              : pick(uiLang, 'Asli bikri (wapsi ghatakar)', 'असली बिक्री (वापसी घटाकर)', 'Actual daily net sales (after returns)')
          }
          action={
            <Button data-sarthi-id="home.open_hisaab" onClick={() => onOpen({ screen: 'hisaab' })}>
              {pick(uiLang, 'Poora hisaab', 'पूरा हिसाब', 'Full reports')}
              <FiArrowRight aria-hidden="true" className="h-4 w-4" />
            </Button>
          }
        >
          {hisaab ? (
            <SalesChart
              days={chartDays}
              forecast={forecast}
              title={pick(uiLang, `Bikri ka rujhaan (${proPeriod} din)`, `बिक्री का रुझान (${proPeriod} दिन)`, `Sales trend (${proPeriod} days)`)}
              uiLang={uiLang}
              dark={dark}
              height={240}
            />
          ) : (
            <Skeleton className="h-[240px]" />
          )}
        </Card>

        <Card
          className="min-w-0"
          title={pick(uiLang, 'Payment kaise aaya', 'भुगतान कैसे आया', 'Payment mix')}
          subtitle={pick(uiLang, `Pichhle ${proPeriod} din`, `पिछले ${proPeriod} दिन`, `Last ${proPeriod} days`)}
        >
          {hisaab ? (
            <PaymentBreakdown rows={hisaab.by_payment} total={hisaab.total} uiLang={uiLang} dark={dark} compact />
          ) : (
            <Skeleton className="h-[200px]" />
          )}
        </Card>
      </div>

      {/* ROW 4 — Business Health (Tasks, Top Products, Inventory & Credit Attention) */}
      <div className="grid gap-4 lg:grid-cols-3">
        <Jobs jobs={jobs} failed={jobsFailed} uiLang={uiLang} onAction={onOpen} />

        <Card
          className="min-w-0"
          title={pick(uiLang, 'Sabse zyada bikne wala maal', 'सबसे ज़्यादा बिकने वाला माल', 'Top-selling items')}
          subtitle={pick(uiLang, `Pichhle ${proPeriod} din`, `पिछले ${proPeriod} दिन`, `Last ${proPeriod} days`)}
          action={
            <Button onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}>
              {pick(uiLang, 'Stock', 'स्टॉक', 'Stock')}
            </Button>
          }
        >
          {!hisaab ? (
            <Skeleton className="h-40" />
          ) : hisaab.top_products.length === 0 ? (
            <p className="text-sm text-slate-600 dark:text-slate-400">
              {pick(uiLang, 'Abhi koi product sale nahi hai.', 'अभी कोई उत्पाद बिक्री नहीं है।', 'No product sales in this period.')}
            </p>
          ) : (
            <ul className="divide-y divide-slate-100 dark:divide-slate-800">
              {hisaab.top_products.slice(0, 5).map((p) => (
                <li key={p.product_name} className="flex items-center justify-between gap-2 py-2 text-sm">
                  <div className="min-w-0">
                    <p className="truncate font-medium text-slate-900 dark:text-slate-100">{p.product_name}</p>
                    <p className="text-xs text-slate-500 dark:text-slate-400 tabular-nums">
                      {p.quantity} {pick(uiLang, 'bika', 'बिका', 'sold')} · {hisaab.total > 0 ? share(p.total, hisaab.total) : '0%'}
                    </p>
                  </div>
                  <span className="shrink-0 font-semibold tabular-nums text-slate-900 dark:text-slate-50">{rupees(p.total)}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card
          className="min-w-0"
          title={pick(uiLang, 'Dhyan dene wali baatein', 'ध्यान देने वाली बातें', 'Needs attention')}
          action={
            <Button onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}>
              {pick(uiLang, 'Dekhein', 'देखें', 'Review')}
            </Button>
          }
        >
          <div className="space-y-4">
            <div>
              <p className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                <FiAlertTriangle aria-hidden="true" className="h-3.5 w-3.5 text-amber-600" />
                {pick(uiLang, 'Kam / khatam stock', 'कम / ख़त्म स्टॉक', 'Low & out of stock')}
              </p>
              {lowItems.length === 0 ? (
                <p className="text-sm text-emerald-700 dark:text-emerald-300">
                  {pick(uiLang, 'Saara stock theek hai.', 'सारा स्टॉक ठीक है।', 'All tracked items are well stocked.')}
                </p>
              ) : (
                <ul className="space-y-1.5 text-sm">
                  {lowItems.map((i) => (
                    <li key={i.id} className="flex items-center justify-between gap-2">
                      <span className="truncate text-slate-800 dark:text-slate-100">{i.product_name}</span>
                      <Badge tone={i.status === 'out' ? 'danger' : 'warning'}>
                        {i.stock ?? 0} {i.unit}
                      </Badge>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="border-t border-slate-100 pt-3 dark:border-slate-800">
              <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                {pick(uiLang, 'Purana udhaar', 'पुराना उधार', 'Oldest credit dues')}
              </p>
              {topDues.length === 0 ? (
                <p className="text-sm text-emerald-700 dark:text-emerald-300">
                  {pick(uiLang, 'Sabhi payment chukta hain.', 'सभी भुगतान चुकता हैं।', 'All customer payments are settled.')}
                </p>
              ) : (
                <ul className="space-y-1.5 text-sm">
                  {topDues.slice(0, 3).map((b) => (
                    <li key={b.customer} className="flex items-center justify-between gap-2">
                      <span className="truncate text-slate-800 dark:text-slate-100">
                        {b.customer} <span className="text-xs text-slate-500">({plural(b.oldest_due_days, 'day')})</span>
                      </span>
                      <span className="shrink-0 font-semibold tabular-nums text-amber-800 dark:text-amber-300">{rupees(b.balance)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </Card>
      </div>

      {/* ROW 5 — Recent Bills + 7-Day Detailed Ledger */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card
          className="min-w-0"
          title={pick(uiLang, 'Haal ke bill', 'हाल के बिल', 'Recent bills')}
          action={
            <Button onClick={() => onOpen({ screen: 'bill' })}>
              {pick(uiLang, 'Saare bill', 'सारे बिल', 'Billing')}
            </Button>
          }
        >
          {recentBills.length === 0 ? (
            <p className="text-sm text-slate-600 dark:text-slate-400">
              {pick(uiLang, 'Abhi koi bill nahi bana hai.', 'अभी कोई बिल नहीं बना है।', 'No bills yet.')}
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs font-semibold text-slate-500 dark:border-slate-700 dark:text-slate-400">
                    <th className="py-2 pr-3">{pick(uiLang, 'Bill', 'बिल', 'Invoice')}</th>
                    <th className="py-2 pr-3">{pick(uiLang, 'Grahak', 'ग्राहक', 'Customer')}</th>
                    <th className="py-2 pr-3">{pick(uiLang, 'Mode', 'तरीका', 'Mode')}</th>
                    <th className="py-2 text-right">{pick(uiLang, 'Rakam', 'रकम', 'Amount')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {recentBills.map((b) => (
                    <tr key={b.id} className={b.is_cancelled ? 'line-through opacity-60' : ''}>
                      <td className="py-2 pr-3 font-medium tabular-nums whitespace-nowrap">{b.invoice_no}</td>
                      <td className="max-w-[140px] truncate py-2 pr-3">{b.customer_name || pick(uiLang, 'Walk-in', 'वॉक-इन', 'Walk-in')}</td>
                      <td className="py-2 pr-3">
                        <Badge tone={b.payment_mode === 'udhaar' ? 'warning' : 'neutral'}>
                          {paymentName(uiLang, b.payment_mode)}
                        </Badge>
                      </td>
                      <td className="py-2 text-right font-semibold tabular-nums whitespace-nowrap">
                        {rupees(b.total - b.returned)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        {home && <WeekStrip home={home} uiLang={uiLang} pro onOpen={() => onOpen({ screen: 'hisaab' })} />}
      </div>
    </>
  );
}

function ViewModeButton({
  id,
  active,
  onClick,
  children,
}: {
  id: string;
  active: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      data-sarthi-id={id}
      aria-pressed={active}
      onClick={onClick}
      className={`inline-flex min-h-[38px] items-center justify-center rounded-md px-3.5 text-sm font-semibold whitespace-nowrap transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 ${
        active
          ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900'
          : 'text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800'
      }`}
    >
      {children}
    </button>
  );
}

function TodaySalesHero({ home, uiLang }: { home: HomeSummary | null; uiLang: UILanguage }) {
  const until =
    home && new Date(home.as_of_at * 1000).toLocaleTimeString(localeFor(uiLang), { hour: 'numeric', minute: '2-digit' });
  const cmp = home ? compareToLastWeek(home.sales, home.last_week_sales) : { kind: 'missing' as const };
  return (
    <Card className="min-w-0 flex flex-col justify-center border-l-4 border-l-brand-600">
      <p className="text-sm font-medium text-slate-600 dark:text-slate-400">
        {pick(uiLang, 'Aaj ki bikri', 'आज की बिक्री', "Today's Sales")}
      </p>
      <p className="mt-1 text-4xl font-bold tracking-tight tabular-nums whitespace-nowrap text-slate-900 dark:text-slate-50" data-testid="home-sales">
        {rupees(home?.sales)}
      </p>
      {home ? (
        <div className="mt-2.5 flex flex-wrap items-center gap-2">
          <Badge tone="neutral">
            {pick(
              uiLang,
              `${home.bills} bill · ${until} tak`,
              `${home.bills} बिल · ${until} तक`,
              `${plural(home.bills, 'bill')} · as of ${until}`
            )}
          </Badge>
          <span
            data-testid="home-comparison"
            className={`text-sm font-medium ${
              cmp.kind === 'up'
                ? 'text-emerald-700 dark:text-emerald-300'
                : cmp.kind === 'down'
                  ? 'text-red-700 dark:text-red-300'
                  : 'text-slate-600 dark:text-slate-400'
            }`}
          >
            {comparison(home, uiLang, false)}
          </span>
        </div>
      ) : (
        <Skeleton className="mt-3 h-6 w-48" />
      )}
    </Card>
  );
}

function QuickActionsGrid({
  role,
  uiLang,
  onOpen,
  onSpeak,
  emphasizeBill,
}: {
  role: 'owner' | 'staff';
  uiLang: UILanguage;
  onOpen: (target: Omit<JobAction, 'label'>) => void;
  onSpeak: () => void;
  emphasizeBill: boolean;
}) {
  return (
    <div className="grid grid-cols-2 gap-3 min-w-0">
      <BigButton id="home.new_bill" icon={<FiShoppingBag />} primary={emphasizeBill} onClick={() => onOpen({ screen: 'bill' })}>
        {pick(uiLang, 'Naya bill', 'नया बिल', 'New Bill')}
      </BigButton>
      <BigButton id="home.add_udhaar" icon={<FiBookOpen />} onClick={() => onOpen({ screen: 'khata' })}>
        {pick(uiLang, 'Udhaar likho', 'उधार लिखो', 'Record Credit')}
      </BigButton>
      {role === 'owner' ? (
        <BigButton id="home.stock_in" icon={<FiPackage />} onClick={() => onOpen({ screen: 'maal', maal: { tab: 'purchase' } })}>
          {pick(uiLang, 'Maal aaya', 'माल आया', 'Record Purchase')}
        </BigButton>
      ) : (
        <BigButton id="home.stock" icon={<FiPackage />} onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}>
          {pick(uiLang, 'Maal dekho', 'माल देखो', 'View Inventory')}
        </BigButton>
      )}
      <BigButton id="home.speak" icon={<FiMic />} onClick={onSpeak}>
        {pick(uiLang, 'Bolkar karo', 'बोलकर करो', 'Use Voice')}
      </BigButton>
    </div>
  );
}

function comparison(home: HomeSummary, uiLang: UILanguage, includeDate: boolean): string {
  const day = weekdayName(uiLang, weekdayOf(home.last_week_date));
  const when = includeDate ? `${day} (${dateLabel(uiLang, home.last_week_date)})` : day;
  const result = compareToLastWeek(home.sales, home.last_week_sales);
  if (result.kind === 'missing') {
    return includeDate
      ? pick(uiLang, `Pichhle ${when} se milan uplabdh nahi hai.`, `पिछले ${when} से मिलान उपलब्ध नहीं है।`, `No comparison available for ${when}.`)
      : pick(uiLang, `Pichhle ${day} koi bill nahi tha.`, `पिछले ${day} कोई बिल नहीं था।`, `No bills last ${day}.`);
  }
  if (result.kind === 'same') {
    return pick(
      uiLang,
      `Pichhle ${when} isi samay tak bhi itni hi bikri thi.`,
      `पिछले ${when} इसी समय तक भी इतनी ही बिक्री थी।`,
      `Same sales as ${when} by this time.`
    );
  }
  const amount = rupees(result.amount);
  return result.kind === 'up'
    ? pick(uiLang, `▲ Pichhle ${when} ke isi samay se ${amount} zyada`, `▲ पिछले ${when} के इसी समय से ${amount} ज़्यादा`, `▲ ${amount} more than ${when} by this time`)
    : pick(uiLang, `▼ Pichhle ${when} ke isi samay se ${amount} kam`, `▼ पिछले ${when} के इसी समय से ${amount} कम`, `▼ ${amount} less than ${when} by this time`);
}

function FirstSteps({
  hasProducts,
  role,
  uiLang,
  onOpen,
  onLoadDemo,
}: { hasProducts: boolean } & Pick<HomeScreenProps, 'role' | 'uiLang' | 'onOpen' | 'onLoadDemo'>) {
  const addFirst = !hasProducts && role === 'owner';
  return (
    <Card
      data-testid="first-steps"
      title={pick(uiLang, 'Namaste! Yahan se shuru karein', 'नमस्ते! यहाँ से शुरू करें', 'Welcome! Start here')}
      subtitle={pick(
        uiLang,
        'Bill banate hi aaj ki bikri, stock aur reports yahan dikhne lagenge.',
        'बिल बनते ही आज की बिक्री, स्टॉक और रिपोर्ट यहाँ दिखने लगेंगे।',
        'Once you save your first bill, daily sales, stock alerts, and reports will appear here.'
      )}
    >
      <ol className="space-y-4 text-base">
        {addFirst && (
          <li className="space-y-2">
            <p>
              {pick(
                uiLang,
                '1. Apni 5-10 sabse zyada bikne wali cheezein likhein.',
                '1. अपनी 5-10 सबसे ज़्यादा बिकने वाली चीज़ें लिखें।',
                '1. Add your 5–10 best-selling items.'
              )}
            </p>
            <Button tone="primary" data-sarthi-id="home.first.maal" onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}>
              {pick(uiLang, 'Maal jodo', 'माल जोड़ो', 'Add Inventory')}
            </Button>
          </li>
        )}
        <li className="space-y-2">
          <p>
            {addFirst ? '2. ' : ''}
            {pick(
              uiLang,
              'Pehla bill banaiye. Bikri yahin dikhne lagegi.',
              'पहला बिल बनाइए। बिक्री यहीं दिखने लगेगी।',
              'Create your first bill. Sales will appear here right away.'
            )}
          </p>
          <div className="flex flex-wrap gap-2">
            <Button tone={addFirst ? 'secondary' : 'primary'} data-sarthi-id="home.first.bill" onClick={() => onOpen({ screen: 'bill' })}>
              {pick(uiLang, 'Pehla bill banao', 'पहला बिल बनाओ', 'Create First Bill')}
            </Button>
            {onLoadDemo && (
              <Button data-sarthi-id="home.first.demo" onClick={onLoadDemo}>
                {pick(uiLang, 'Sample data try karein', 'सैंपल डेटा आज़माएँ', 'Try sample data')}
              </Button>
            )}
          </div>
        </li>
      </ol>
    </Card>
  );
}

function BigButton({
  id,
  icon,
  primary,
  onClick,
  children,
}: {
  id: string;
  icon: ReactNode;
  primary?: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <Button
      tone={primary ? 'primary' : 'secondary'}
      data-sarthi-id={id}
      onClick={onClick}
      className="min-h-[84px] min-w-0 flex-col gap-1.5 px-3 py-3 text-center text-base"
    >
      <span aria-hidden="true" className="text-2xl shrink-0">
        {icon}
      </span>
      <span className="min-w-0 leading-tight">{children}</span>
    </Button>
  );
}

function Jobs({
  jobs,
  failed,
  uiLang,
  onAction,
}: {
  jobs: TodayJobs | null;
  failed: boolean;
  uiLang: UILanguage;
  onAction: (action: JobAction) => void;
}) {
  const count = jobs?.jobs.length ?? 0;
  const title =
    count > 0 && !failed
      ? pick(
          uiLang,
          `Aaj ${count === 1 ? 'ka' : 'ke'} ${count} kaam`,
          `आज ${count === 1 ? 'का' : 'के'} ${count} काम`,
          `${plural(count, 'task')} for today`
        )
      : pick(uiLang, 'Aaj ke kaam', 'आज के काम', "Today's Tasks");
  return (
    <Card title={title} data-testid="home-jobs">
      {failed ? (
        <p data-testid="jobs-missing" className="text-sm text-slate-600 dark:text-slate-400">
          {pick(
            uiLang,
            'Aaj ke kaam ki list abhi nahi mil paayi. Baaki sab chalu hai.',
            'आज के काम की सूची अभी नहीं मिल पाई। बाकी सब चालू है।',
            "Today's task list is unavailable right now. Everything else still works."
          )}
        </p>
      ) : !jobs ? (
        <div className="space-y-2">
          <Skeleton className="h-12" />
          <Skeleton className="h-12" />
        </div>
      ) : count === 0 ? (
        <p className="text-sm text-emerald-700 dark:text-emerald-300">
          {pick(uiLang, 'Aaj koi zaroori kaam baaki nahi hai.', 'आज कोई ज़रूरी काम बाकी नहीं है।', 'No urgent tasks left today.')}
        </p>
      ) : (
        <>
          <ol className="divide-y divide-slate-100 dark:divide-slate-800">
            {jobs.jobs.map((job) => (
              <li key={job.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                <div className="min-w-0 flex-1 basis-52">
                  <p className="text-sm sm:text-base font-semibold text-slate-900 dark:text-slate-100">
                    {job.urgent && (
                      <Badge tone="danger" className="mr-2">
                        {pick(uiLang, 'Aaj hi', 'आज ही', 'Urgent')}
                      </Badge>
                    )}
                    {job.title}
                  </p>
                  <p className="mt-0.5 text-sm text-slate-600 dark:text-slate-400">
                    {pick(uiLang, 'Kyun?', 'क्यों?', 'Why?')} {job.reason}
                  </p>
                </div>
                <Button data-sarthi-id={`home.job.${job.kind}`} onClick={() => onAction(job.action)}>
                  {job.action.label}
                </Button>
              </li>
            ))}
          </ol>
          {jobs.low_confidence && (
            <p className="mt-3 text-xs text-slate-500 dark:text-slate-400">
              {pick(
                uiLang,
                `Abhi sirf ${jobs.basis_days} din ke bill hain, isliye yeh kaccha andaza hai.`,
                `अभी सिर्फ़ ${jobs.basis_days} दिन के बिल हैं, इसलिए यह कच्चा अंदाज़ा है।`,
                `Based on ${plural(jobs.basis_days, 'day')} of bills so far — rough estimate.`
              )}
            </p>
          )}
        </>
      )}
    </Card>
  );
}

function WeekStrip({ home, uiLang, pro, onOpen }: { home: HomeSummary; uiLang: UILanguage; pro: boolean; onOpen: () => void }) {
  const maxPositive = Math.max(0, ...home.last_7_days.map((d) => Math.max(0, d.total)));
  const weekTotal = sumDaysRupees(home.last_7_days);
  return (
    <Card
      title={`${pick(uiLang, '7 din:', '7 दिन:', '7 days:')} ${bestDayTitle(uiLang, home.last_7_days)}`}
      data-testid="home-week"
      action={
        <Button data-sarthi-id="home.open_hisaab" onClick={onOpen}>
          {pick(uiLang, 'Poora hisaab dekho', 'पूरा हिसाब देखो', 'View Reports')}
        </Button>
      }
    >
      <ol
        className="grid grid-cols-7 gap-2 text-center text-xs sm:text-sm"
        aria-label={pick(uiLang, 'Pichhle 7 din ki bikri', 'पिछले 7 दिन की बिक्री', 'Sales over the last 7 days')}
      >
        {home.last_7_days.map((d) => {
          const isToday = d.business_date === home.business_date;
          const height = barHeightPct(d.total, maxPositive);
          return (
            <li
              key={d.business_date}
              className="flex min-w-0 flex-col"
              title={`${dateLabel(uiLang, d.business_date)}${isToday ? ` (${pick(uiLang, 'abhi tak', 'अभी तक', 'so far')})` : ''}: ${rupees(d.total)}`}
            >
              <div className="flex h-16 items-end justify-center" aria-hidden="true">
                <div
                  className={`w-full max-w-[2.25rem] rounded-t-md ${isToday ? 'bg-brand-600 dark:bg-brand-500' : 'bg-slate-300 dark:bg-slate-600'}`}
                  style={{ height: `${height}%` }}
                />
              </div>
              <span className="mt-1.5 border-t border-slate-200 pt-1 font-semibold tabular-nums whitespace-nowrap dark:border-slate-700">
                {formatINRCompact(Math.round(d.total))}
              </span>
              <span className={isToday ? 'font-semibold text-brand-700 dark:text-brand-300' : 'text-slate-600 dark:text-slate-400'}>
                {isToday ? pick(uiLang, 'Aaj', 'आज', 'Today') : weekdayName(uiLang, weekdayOf(d.business_date), true)}
              </span>
            </li>
          );
        })}
      </ol>
      {pro && (
        <div className="mt-4 border-t border-slate-200 pt-3 dark:border-slate-700">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-sm">
            <span className="font-semibold text-slate-700 dark:text-slate-300">
              {pick(uiLang, 'Har din ka kul (aaj ka din abhi poora nahi)', 'हर दिन का कुल (आज का दिन अभी पूरा नहीं)', 'Daily totals (today is still in progress)')}
            </span>
            <span className="font-semibold tabular-nums whitespace-nowrap text-slate-900 dark:text-slate-100" data-testid="home-week-total">
              {pick(uiLang, `7 din kul: ${rupees(weekTotal)}`, `7 दिन कुल: ${rupees(weekTotal)}`, `7-day total: ${rupees(weekTotal)}`)}
            </span>
          </div>
          <ul className="grid gap-2 sm:grid-cols-2" data-testid="home-week-list">
            {home.last_7_days.map((d) => {
              const isToday = d.business_date === home.business_date;
              return (
                <li
                  key={d.business_date}
                  className="flex min-w-0 flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm dark:border-slate-700"
                >
                  <span className="min-w-0 text-slate-600 dark:text-slate-400">
                    {weekdayName(uiLang, weekdayOf(d.business_date), true)}, {dateLabel(uiLang, d.business_date)}
                    {isToday ? pick(uiLang, ' (abhi tak)', ' (अभी तक)', ' (so far)') : ''}
                  </span>
                  <span className="font-semibold tabular-nums whitespace-nowrap text-slate-900 dark:text-slate-100">
                    {rupees(d.total)}
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </Card>
  );
}
