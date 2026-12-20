import { useEffect, useState, type ReactNode } from 'react';
import { FiBookOpen, FiMic, FiPackage, FiShoppingBag } from 'react-icons/fi';
import type { Bill, HomeSummary, JobAction, Product, TodayJobs } from '../../api/contract';
import { useApi } from '../../hooks/useApi';
import { sanitizeUiError, type UILanguage } from '../../i18n/strings';
import { Button, Card, Notice, pick, rupees } from '../../ui/kit';
import { formatINRCompact } from '../../utils/formatters';
import { bestDayTitle, weekdayName, weekdayOf } from '../hisaab/conclusions';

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
    <div className="space-y-4" data-sarthi-id="section.dashboard_kpis">
      <h1 className="sr-only">{pick(uiLang, 'Aaj ki dukaan', 'आज की दुकान')}</h1>
      {error && (
        <Notice kind="error">
          <span className="mr-3">{pick(uiLang, 'Aaj ka hisaab nahi khul paaya.', 'आज का हिसाब नहीं खुल पाया।')} {error}</span>
          <Button onClick={() => setAttempt(attempt + 1)}>{pick(uiLang, 'Dobara koshish', 'दोबारा कोशिश')}</Button>
        </Notice>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {newShop ? (
          <FirstSteps hasProducts={newShop.hasProducts} role={role} uiLang={uiLang} onOpen={onOpen} />
        ) : (
          <TodaySales home={home} uiLang={uiLang} />
        )}
        <div className="grid grid-cols-2 gap-3">
          <BigButton id="home.new_bill" icon={<FiShoppingBag />} primary={!newShop} onClick={() => onOpen({ screen: 'bill' })}>
            {pick(uiLang, 'Naya bill', 'नया बिल')}
          </BigButton>
          <BigButton id="home.add_udhaar" icon={<FiBookOpen />} onClick={() => onOpen({ screen: 'khata' })}>
            {pick(uiLang, 'Udhaar likho', 'उधार लिखो')}
          </BigButton>
          {role === 'owner' ? (
            <BigButton id="home.stock_in" icon={<FiPackage />} onClick={() => onOpen({ screen: 'maal', maal: { tab: 'purchase' } })}>
              {pick(uiLang, 'Maal aaya', 'माल आया')}
            </BigButton>
          ) : (
            <BigButton id="home.stock" icon={<FiPackage />} onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}>
              {pick(uiLang, 'Maal dekho', 'माल देखो')}
            </BigButton>
          )}
          <BigButton id="home.speak" icon={<FiMic />} onClick={onSpeak}>
            {pick(uiLang, 'Bolkar karo', 'बोलकर करो')}
          </BigButton>
        </div>
      </div>

      {!newShop && (
        <>
          <div className="grid gap-4 lg:grid-cols-3">
            <Jobs jobs={jobs} failed={jobsFailed} uiLang={uiLang} onAction={onOpen} />
            {home && (
              <div className="grid content-start gap-3 sm:grid-cols-3 lg:grid-cols-1">
                <Fact
                  id="home.cash"
                  label={pick(uiLang, 'Galle mein aaj ka cash', 'गल्ले में आज का नकद')}
                  value={rupees(home.cash_in_drawer)}
                  onClick={onOpenDaybook}
                />
                <Fact
                  id="home.khata"
                  label={pick(uiLang, 'Udhaar lena baaki', 'उधार लेना बाकी')}
                  value={rupees(home.khata_due)}
                  onClick={() => onOpen({ screen: 'khata' })}
                />
                <Fact
                  id="home.low_stock"
                  label={pick(uiLang, 'Maal khatam ya kam', 'माल ख़त्म या कम')}
                  value={pick(uiLang, `${home.low_stock_count} cheez`, `${home.low_stock_count} चीज़`)}
                  onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}
                />
              </div>
            )}
          </div>
          {home && <WeekStrip home={home} uiLang={uiLang} onOpen={() => onOpen({ screen: 'hisaab' })} />}
        </>
      )}
    </div>
  );
}

function TodaySales({ home, uiLang }: { home: HomeSummary | null; uiLang: UILanguage }) {
  const until =
    home && new Date(home.as_of_at * 1000).toLocaleTimeString(uiLang === 'hi' ? 'hi-IN' : 'en-IN', { hour: 'numeric', minute: '2-digit' });
  return (
    <Card>
      <p className="text-base text-slate-600 dark:text-slate-400">{pick(uiLang, 'Aaj ki bikri', 'आज की बिक्री')}</p>
      <p className="text-5xl font-bold" data-testid="home-sales">
        {rupees(home?.sales)}
      </p>
      {home && (
        <>
          <p className="mt-1 text-base text-slate-600 dark:text-slate-400">
            {pick(uiLang, `${home.bills} bill, ${until} tak`, `${home.bills} बिल, ${until} तक`)}
          </p>
          <p className="mt-3 text-base" data-testid="home-comparison">
            {comparison(home, uiLang)}
          </p>
        </>
      )}
    </Card>
  );
}

function comparison(home: HomeSummary, uiLang: UILanguage): string {
  const day = weekdayName(uiLang, weekdayOf(home.last_week_date));
  const before = home.last_week_sales;
  if (before === null) return pick(uiLang, `Pichhle ${day} koi bill nahi tha.`, `पिछले ${day} कोई बिल नहीं था।`);
  const amount = rupees(Math.abs(Math.round((home.sales - before) * 100) / 100));
  if (home.sales === before) {
    return pick(uiLang, `Pichhle ${day} isi samay tak bhi itni hi bikri thi.`, `पिछले ${day} इसी समय तक भी इतनी ही बिक्री थी।`);
  }
  return home.sales > before
    ? pick(uiLang, `▲ Pichhle ${day} ke isi samay se ${amount} zyada`, `▲ पिछले ${day} के इसी समय से ${amount} ज़्यादा`)
    : pick(uiLang, `▼ Pichhle ${day} ke isi samay se ${amount} kam`, `▼ पिछले ${day} के इसी समय से ${amount} कम`);
}

function FirstSteps({
  hasProducts,
  role,
  uiLang,
  onOpen,
}: { hasProducts: boolean } & Pick<HomeScreenProps, 'role' | 'uiLang' | 'onOpen'>) {
  const addFirst = !hasProducts && role === 'owner';
  return (
    <Card data-testid="first-steps" title={pick(uiLang, 'Namaste! Yahan se shuru karein', 'नमस्ते! यहाँ से शुरू करें')}>
      <ol className="space-y-4 text-base">
        {addFirst && (
          <li className="space-y-2">
            <p>{pick(uiLang, '1. Apni 5-10 sabse zyada bikne wali cheezein likhein.', '1. अपनी 5-10 सबसे ज़्यादा बिकने वाली चीज़ें लिखें।')}</p>
            <Button tone="primary" data-sarthi-id="home.first.maal" onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}>
              {pick(uiLang, 'Maal jodo', 'माल जोड़ो')}
            </Button>
          </li>
        )}
        <li className="space-y-2">
          <p>
            {addFirst ? '2. ' : ''}
            {pick(uiLang, 'Pehla bill banaiye. Bikri yahin dikhne lagegi.', 'पहला बिल बनाइए। बिक्री यहीं दिखने लगेगी।')}
          </p>
          <Button tone={addFirst ? 'secondary' : 'primary'} data-sarthi-id="home.first.bill" onClick={() => onOpen({ screen: 'bill' })}>
            {pick(uiLang, 'Pehla bill banao', 'पहला बिल बनाओ')}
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
    <Button tone={primary ? 'primary' : 'secondary'} data-sarthi-id={id} onClick={onClick} className="min-h-[88px] text-lg">
      <span aria-hidden="true" className="text-2xl">
        {icon}
      </span>
      {children}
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
      ? pick(uiLang, `Aaj ${count === 1 ? 'ka' : 'ke'} ${count} kaam`, `आज ${count === 1 ? 'का' : 'के'} ${count} काम`)
      : pick(uiLang, 'Aaj ke kaam', 'आज के काम');
  return (
    <Card title={title} className="lg:col-span-2" data-testid="home-jobs">
      {failed ? (
        <p data-testid="jobs-missing">
          {pick(uiLang, 'Aaj ke kaam ki list abhi nahi mil paayi. Baaki sab chalu hai.', 'आज के काम की सूची अभी नहीं मिल पाई। बाकी सब चालू है।')}
        </p>
      ) : !jobs ? (
        <p>{pick(uiLang, 'Dekh rahe hain…', 'देख रहे हैं…')}</p>
      ) : count === 0 ? (
        <p>{pick(uiLang, 'Aaj koi zaroori kaam baaki nahi hai.', 'आज कोई ज़रूरी काम बाकी नहीं है।')}</p>
      ) : (
        <>
          <ol className="divide-y divide-slate-200 dark:divide-slate-700">
            {jobs.jobs.map((job) => (
              <li key={job.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                <div className="min-w-0 flex-1 basis-64">
                  <p className="text-base font-semibold">
                    {job.urgent && (
                      <span className="mr-2 rounded bg-red-700 px-2 py-0.5 text-sm text-white">{pick(uiLang, 'Aaj hi', 'आज ही')}</span>
                    )}
                    {job.title}
                  </p>
                  <p className="text-base text-slate-600 dark:text-slate-400">
                    {pick(uiLang, 'Kyun?', 'क्यों?')} {job.reason}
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
                `अभी सिर्फ़ ${jobs.basis_days} दिन के बिल हैं, इसलिए यह कच्चा अंदाज़ा है।`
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
    <Button data-sarthi-id={id} onClick={onClick} className="flex-wrap justify-between py-2 text-left">
      <span className="font-normal">{label}</span>
      <span className="text-lg">{value}</span>
    </Button>
  );
}

function WeekStrip({ home, uiLang, onOpen }: { home: HomeSummary; uiLang: UILanguage; onOpen: () => void }) {
  const top = Math.max(...home.last_7_days.map((d) => d.total));
  return (
    <Card
      title={`${pick(uiLang, '7 din:', '7 दिन:')} ${bestDayTitle(uiLang, home.last_7_days)}`}
      action={
        <Button data-sarthi-id="home.open_hisaab" onClick={onOpen}>
          {pick(uiLang, 'Poora hisaab dekho', 'पूरा हिसाब देखो')}
        </Button>
      }
    >
      <ol className="grid grid-cols-7 gap-2 text-center text-sm">
        {home.last_7_days.map((d, i) => (
          <li key={d.business_date} className="flex flex-col">
            <div className="flex h-14 items-end justify-center" aria-hidden="true">
              <div
                className={`w-6 rounded-t ${i === 6 ? 'bg-brand-600 dark:bg-brand-500' : 'bg-slate-300 dark:bg-slate-600'}`}
                style={{ height: `${top ? (100 * d.total) / top : 0}%` }}
              />
            </div>
            <span className="mt-1 border-t border-slate-300 pt-1 font-semibold dark:border-slate-600">{formatINRCompact(Math.round(d.total))}</span>
            <span className="text-slate-600 dark:text-slate-400">
              {i === 6 ? pick(uiLang, 'Aaj', 'आज') : weekdayName(uiLang, weekdayOf(d.business_date), true)}
            </span>
          </li>
        ))}
      </ol>
    </Card>
  );
}
