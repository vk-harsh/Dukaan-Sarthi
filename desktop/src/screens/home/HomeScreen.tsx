import { useEffect, useState, type ReactNode } from 'react';
import { FiBookOpen, FiMic, FiPackage, FiShoppingBag } from 'react-icons/fi';
import type { Bill, HomeSummary, JobAction, Product, TodayJobs } from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import { sanitizeUiError, type UILanguage } from '../../i18n/strings';
import { Button, Card, Notice, pick, rupees } from '../../ui/kit';
import { formatINRCompact } from '../../utils/formatters';
import { bestDayTitle, dateLabel, weekdayName, weekdayOf } from '../hisaab/conclusions';
import {
  avgBillAmount,
  barHeightPct,
  compareToLastWeek,
  type HomeViewMode,
  readHomeViewMode,
  sumDaysRupees,
  writeHomeViewMode,
} from './homeView';

interface HomeScreenProps {
  role: 'owner' | 'staff';
  uiLang: UILanguage;
  onOpen: (target: Omit<JobAction, 'label'>) => void;
  onOpenDaybook: () => void;
  onSpeak: () => void;
  onReady: () => void;
}

/** What a shop without a single bill still has to do, or null once it is running. */
type NewShop = { hasProducts: boolean } | null;

export function HomeScreen({ role, uiLang, onOpen, onOpenDaybook, onSpeak, onReady }: HomeScreenProps) {
  const { request } = useApi();
  const [home, setHome] = useState<HomeSummary | null>(null);
  const [newShop, setNewShop] = useState<NewShop>(null);
  const [error, setError] = useState<string | null>(null);
  const [jobs, setJobs] = useState<TodayJobs | null>(null);
  const [jobsFailed, setJobsFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [viewMode, setViewMode] = useState<HomeViewMode>(readHomeViewMode);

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
  }, [attempt]);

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

  const ready = Boolean((home || error) && (jobs || jobsFailed));
  useEffect(() => {
    if (ready) onReady();
  }, [ready]);

  return (
    <div className="space-y-4 min-w-0" data-sarthi-id="section.dashboard_kpis">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="min-w-0 text-xl font-bold text-slate-900 dark:text-slate-100">
          {pick(uiLang, 'Aaj ki dukaan', 'आज की दुकान', "Today's Shop")}
        </h1>
        <div
          role="group"
          aria-label={pick(uiLang, 'Home dikhane ka tareeka', 'होम दिखाने का तरीका', 'Home view style')}
          className="inline-flex rounded-lg border border-slate-300 bg-white p-1 dark:border-slate-600 dark:bg-slate-900"
        >
          <ViewModeButton
            id="home.mode.simple"
            active={viewMode === 'simple'}
            onClick={() => changeViewMode('simple')}
          >
            {pick(uiLang, 'Seedha', 'सरल', 'Simple')}
          </ViewModeButton>
          <ViewModeButton
            id="home.mode.pro"
            active={viewMode === 'pro'}
            onClick={() => changeViewMode('pro')}
          >
            {pick(uiLang, 'Vistaar', 'विस्तार', 'Detailed')}
          </ViewModeButton>
        </div>
      </div>

      {error && (
        <Notice kind="error">
          <span className="mr-3">{pick(uiLang, 'Aaj ka hisaab nahi khul paaya.', 'आज का हिसाब नहीं खुल पाया।', "Could not load today's summary.")} {error}</span>
          <Button onClick={() => setAttempt(attempt + 1)}>{pick(uiLang, 'Dobara koshish', 'दोबारा कोशिश', 'Try again')}</Button>
        </Notice>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {newShop ? (
          <FirstSteps hasProducts={newShop.hasProducts} role={role} uiLang={uiLang} onOpen={onOpen} />
        ) : (
          <TodaySales home={home} uiLang={uiLang} pro={viewMode === 'pro'} />
        )}
        <div className="grid grid-cols-2 gap-3 min-w-0">
          <BigButton id="home.new_bill" icon={<FiShoppingBag />} primary={!newShop} onClick={() => onOpen({ screen: 'bill' })}>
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
      </div>

      {!newShop && (
        <>
          {home && (
            <div className="grid gap-3 sm:grid-cols-3">
              <Fact
                id="home.cash"
                label={pick(uiLang, 'Galle mein aaj ka cash', 'गल्ले में आज का नकद', 'Cash in drawer')}
                value={rupees(home.cash_in_drawer)}
                onClick={onOpenDaybook}
              />
              <Fact
                id="home.khata"
                label={pick(uiLang, 'Udhaar lena baaki', 'उधार लेना बाकी', 'Outstanding dues')}
                value={rupees(home.khata_due)}
                onClick={() => onOpen({ screen: 'khata' })}
              />
              <Fact
                id="home.low_stock"
                label={pick(uiLang, 'Maal khatam ya kam', 'माल ख़त्म या कम', 'Low or out of stock')}
                value={pick(
                  uiLang,
                  `${home.low_stock_count} cheez`,
                  `${home.low_stock_count} चीज़`,
                  `${home.low_stock_count} ${home.low_stock_count === 1 ? 'item' : 'items'}`
                )}
                onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}
              />
            </div>
          )}
          <Jobs jobs={jobs} failed={jobsFailed} uiLang={uiLang} onAction={onOpen} />
          {home && <WeekStrip home={home} uiLang={uiLang} pro={viewMode === 'pro'} onOpen={() => onOpen({ screen: 'hisaab' })} />}
        </>
      )}
    </div>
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
      className={`inline-flex min-h-[44px] items-center justify-center rounded-md px-4 text-base font-semibold whitespace-nowrap focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 ${
        active
          ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900'
          : 'text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800'
      }`}
    >
      {children}
    </button>
  );
}

function TodaySales({ home, uiLang, pro }: { home: HomeSummary | null; uiLang: UILanguage; pro: boolean }) {
  const until =
    home && new Date(home.as_of_at * 1000).toLocaleTimeString(uiLang === 'hi' ? 'hi-IN' : 'en-IN', { hour: 'numeric', minute: '2-digit' });
  const lastWeekLabel = home ? `${weekdayName(uiLang, weekdayOf(home.last_week_date))} (${dateLabel(uiLang, home.last_week_date)})` : '';
  return (
    <Card className="min-w-0 flex flex-col justify-center">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-base text-slate-600 dark:text-slate-400">{pick(uiLang, 'Aaj ki bikri', 'आज की बिक्री', "Today's Sales")}</p>
        {home && pro && (
          <span className="text-sm text-slate-600 dark:text-slate-400">
            {pick(uiLang, 'Wapsi ghatakar', 'वापसी घटाकर', 'Net of returns')}
          </span>
        )}
      </div>
      <p className="text-3xl font-bold tabular-nums whitespace-nowrap text-slate-900 dark:text-slate-100" data-testid="home-sales">
        {rupees(home?.sales)}
      </p>
      {home && (
        <>
          <p className="mt-2 text-base tabular-nums text-slate-600 dark:text-slate-400">
            {pick(
              uiLang,
              `${home.bills} bill, ${until} tak`,
              `${home.bills} बिल, ${until} तक`,
              `${home.bills} ${home.bills === 1 ? 'bill' : 'bills'}, as of ${until}`
            )}
          </p>
          <p className="mt-2 text-base text-slate-700 dark:text-slate-300" data-testid="home-comparison">
            {comparison(home, uiLang, pro)}
          </p>
          {pro && (
            <dl className="mt-3 grid grid-cols-[repeat(auto-fit,minmax(140px,1fr))] gap-3 border-t border-slate-200 pt-3 dark:border-slate-700">
              <div className="min-w-0">
                <dt className="text-sm text-slate-600 dark:text-slate-400">{pick(uiLang, 'Ausat bill', 'औसत बिल', 'Average bill')}</dt>
                <dd className="text-lg font-semibold tabular-nums whitespace-nowrap text-slate-900 dark:text-slate-100" data-testid="home-avg-bill">
                  {rupees(avgBillAmount(home.sales, home.bills))}
                </dd>
              </div>
              <div className="min-w-0">
                <dt className="text-sm text-slate-600 dark:text-slate-400">
                  {pick(uiLang, `Pichhle ${lastWeekLabel}`, `पिछले ${lastWeekLabel}`, `Last ${lastWeekLabel}`)}
                </dt>
                <dd className="text-lg font-semibold tabular-nums whitespace-nowrap text-slate-900 dark:text-slate-100" data-testid="home-last-week">
                  {home.last_week_sales === null ? '—' : rupees(home.last_week_sales)}
                </dd>
              </div>
            </dl>
          )}
        </>
      )}
    </Card>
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
}: { hasProducts: boolean } & Pick<HomeScreenProps, 'role' | 'uiLang' | 'onOpen'>) {
  const addFirst = !hasProducts && role === 'owner';
  return (
    <Card data-testid="first-steps" title={pick(uiLang, 'Namaste! Yahan se shuru karein', 'नमस्ते! यहाँ से शुरू करें', 'Welcome! Start here')}>
      <ol className="space-y-4 text-base">
        {addFirst && (
          <li className="space-y-2">
            <p>{pick(uiLang, '1. Apni 5-10 sabse zyada bikne wali cheezein likhein.', '1. अपनी 5-10 सबसे ज़्यादा बिकने वाली चीज़ें लिखें।', '1. Add your 5–10 best-selling items.')}</p>
            <Button tone="primary" data-sarthi-id="home.first.maal" onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}>
              {pick(uiLang, 'Maal jodo', 'माल जोड़ो', 'Add Inventory')}
            </Button>
          </li>
        )}
        <li className="space-y-2">
          <p>
            {addFirst ? '2. ' : ''}
            {pick(uiLang, 'Pehla bill banaiye. Bikri yahin dikhne lagegi.', 'पहला बिल बनाइए। बिक्री यहीं दिखने लगेगी।', 'Create your first bill. Sales will appear here.')}
          </p>
          <Button tone={addFirst ? 'secondary' : 'primary'} data-sarthi-id="home.first.bill" onClick={() => onOpen({ screen: 'bill' })}>
            {pick(uiLang, 'Pehla bill banao', 'पहला बिल बनाओ', 'Create First Bill')}
          </Button>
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
      className="min-h-[88px] min-w-0 flex-wrap px-3 py-2 text-center text-base sm:text-lg"
    >
      <span aria-hidden="true" className="text-2xl shrink-0">
        {icon}
      </span>
      <span className="min-w-0">{children}</span>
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
          `${count} ${count === 1 ? 'task' : 'tasks'} for today`
        )
      : pick(uiLang, 'Aaj ke kaam', 'आज के काम', "Today's Tasks");
  return (
    <Card title={title} data-testid="home-jobs">
      {failed ? (
        <p data-testid="jobs-missing">
          {pick(
            uiLang,
            'Aaj ke kaam ki list abhi nahi mil paayi. Baaki sab chalu hai.',
            'आज के काम की सूची अभी नहीं मिल पाई। बाकी सब चालू है।',
            "Today's task list is unavailable right now. Everything else still works."
          )}
        </p>
      ) : !jobs ? (
        <p>{pick(uiLang, 'Dekh rahe hain…', 'देख रहे हैं…', 'Checking…')}</p>
      ) : count === 0 ? (
        <p>{pick(uiLang, 'Aaj koi zaroori kaam baaki nahi hai.', 'आज कोई ज़रूरी काम बाकी नहीं है।', 'No urgent tasks left today.')}</p>
      ) : (
        <>
          <ol className="divide-y divide-slate-200 dark:divide-slate-700">
            {jobs.jobs.map((job) => (
              <li key={job.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                <div className="min-w-0 flex-1 basis-64">
                  <p className="text-base font-semibold">
                    {job.urgent && (
                      <span className="mr-2 rounded bg-red-700 px-2 py-0.5 text-sm text-white">{pick(uiLang, 'Aaj hi', 'आज ही', 'Today')}</span>
                    )}
                    {job.title}
                  </p>
                  <p className="text-base text-slate-600 dark:text-slate-400">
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
            <p className="mt-3 text-sm text-slate-600 dark:text-slate-400">
              {pick(
                uiLang,
                `Abhi sirf ${jobs.basis_days} din ke bill hain, isliye yeh kaccha andaza hai.`,
                `अभी सिर्फ़ ${jobs.basis_days} दिन के बिल हैं, इसलिए यह कच्चा अंदाज़ा है।`,
                `Only ${jobs.basis_days} ${jobs.basis_days === 1 ? 'day' : 'days'} of bills so far, so this is a rough estimate.`
              )}
            </p>
          )}
        </>
      )}
    </Card>
  );
}

function Fact({ id, label, value, onClick }: { id: string; label: string; value: string; onClick: () => void }) {
  return (
    <Button data-sarthi-id={id} onClick={onClick} className="min-w-0 flex-wrap justify-between py-2 text-left">
      <span className="min-w-0 font-normal">{label}</span>
      <span className="text-lg tabular-nums whitespace-nowrap">{value}</span>
    </Button>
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
      <ol className="grid grid-cols-7 gap-2 text-center text-xs sm:text-sm" aria-label={pick(uiLang, 'Pichhle 7 din ki bikri', 'पिछले 7 दिन की बिक्री', 'Sales over the last 7 days')}>
        {home.last_7_days.map((d) => {
          const isToday = d.business_date === home.business_date;
          const height = barHeightPct(d.total, maxPositive);
          return (
            <li
              key={d.business_date}
              className="flex min-w-0 flex-col"
              title={`${dateLabel(uiLang, d.business_date)}${isToday ? ` (${pick(uiLang, 'abhi tak', 'अभी तक', 'so far')})` : ''}: ${rupees(d.total)}`}
            >
              <div className="flex h-14 items-end justify-center" aria-hidden="true">
                <div
                  className={`w-6 rounded-t ${isToday ? 'bg-brand-600 dark:bg-brand-500' : 'bg-slate-300 dark:bg-slate-600'}`}
                  style={{ height: `${height}%` }}
                />
              </div>
              <span className="mt-1 border-t border-slate-300 pt-1 font-semibold tabular-nums whitespace-nowrap dark:border-slate-600">
                {formatINRCompact(Math.round(d.total))}
              </span>
              <span className="text-slate-600 dark:text-slate-400">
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
