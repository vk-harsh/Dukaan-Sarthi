import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { FiBookOpen, FiFileText, FiPackage, FiShoppingBag, FiTrendingUp } from 'react-icons/fi';
import type { Hisaab, JobAction, KhataBalance, Product, SalesForecast, StockStatus } from '../../api/contract';
import type { Analysis } from '../../components/Dashboard/useAnalysis';
import { AdvancedAnalysis } from '../../components/Dashboard/AdvancedAnalysis';
import { useApi } from '../../hooks/useApi';
import { sanitizeUiError, type UILanguage } from '../../i18n/strings';
import { Badge, Button, Card, Empty, KpiCard, Notice, PageHeader, pick, plural, rupees, Skeleton } from '../../ui/kit';
import { byAttention } from '../maal/stockWords';
import { avgBillAmount, periodDeltaPct } from '../home/homeView';
import {
  categoryName,
  categoryTitle,
  dateLabel,
  daysSinceOpening,
  hourTitle,
  paymentTitle,
  productTitle,
  salesTitle,
  share,
  weekdayName,
  weekdayOf,
} from './conclusions';
import { CloseDay } from './CloseDay';
import { HeatGrid } from './HeatGrid';
import { PaymentBreakdown } from './PaymentBreakdown';
import { PredictiveInsights } from './PredictiveInsights';
import { SalesChart } from './SalesChart';

const MOST_BARS = 8;

type PeriodKey = '1' | '7' | '30' | '90' | 'month';

function daysForPeriod(key: PeriodKey): number {
  if (key === 'month') {
    const now = new Date();
    return Math.max(1, now.getDate());
  }
  return Number(key);
}

interface HisaabScreenProps {
  role: 'owner' | 'staff';
  uiLang: UILanguage;
  dark: boolean;
  submissionMode: boolean;
  analysis: Analysis;
  advanced: boolean;
  onAdvancedChange: (open: boolean) => void;
  onOpen: (target: Omit<JobAction, 'label'>) => void;
  onOpenDaybook: () => void;
}

export function HisaabScreen(props: HisaabScreenProps) {
  const { uiLang, advanced, onAdvancedChange } = props;
  return (
    <div className="space-y-5" data-sarthi-id="section.insights_charts">
      {advanced ? (
        <>
          <Button data-sarthi-id="hisaab.back" onClick={() => onAdvancedChange(false)}>
            ← {pick(uiLang, 'Hisaab par wapas', 'हिसाब पर वापस', 'Back to reports')}
          </Button>
          <AdvancedAnalysis
            analysis={props.analysis}
            isStaff={props.role === 'staff'}
            submissionMode={props.submissionMode}
            uiLang={uiLang}
          />
        </>
      ) : (
        <Report {...props} />
      )}
    </div>
  );
}

function Report({ role, uiLang, dark, onAdvancedChange, onOpen, onOpenDaybook }: HisaabScreenProps) {
  const { request } = useApi();
  const [periodKey, setPeriodKey] = useState<PeriodKey>('30');
  const days = daysForPeriod(periodKey);
  const [data, setData] = useState<Hisaab | null>(null);
  const [forecast, setForecast] = useState<SalesForecast | null>(null);
  const [forecastFailed, setForecastFailed] = useState(false);
  const [stock, setStock] = useState<StockStatus | null>(null);
  const [balances, setBalances] = useState<KhataBalance[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [numbers, setNumbers] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const chartDays = useMemo(() => (data ? daysSinceOpening(data) : []), [data]);

  useEffect(() => {
    let current = true;
    setLoading(true);
    request<Hisaab>('get', `/api/hisaab?days=${days}`)
      .then((h) => {
        if (!current) return;
        setData(h);
        setError(null);
      })
      .catch((e) => current && setError(sanitizeUiError(e, uiLang)))
      .finally(() => current && setLoading(false));
    return () => {
      current = false;
    };
  }, [days, role, attempt]);

  useEffect(() => {
    let current = true;
    request<SalesForecast>('get', `/api/forecast/sales?days=7&lang=${uiLang}`)
      .then((f) => {
        if (!current) return;
        setForecast(f);
        setForecastFailed(false);
      })
      .catch(() => current && setForecastFailed(true));
    Promise.allSettled([
      request<StockStatus>('get', '/api/stock/status'),
      request<{ balances: KhataBalance[] }>('get', '/api/khata/balances'),
    ]).then(([sRes, kRes]) => {
      if (!current) return;
      if (sRes.status === 'fulfilled') setStock(sRes.value);
      if (kRes.status === 'fulfilled') setBalances(kRes.value.balances ?? []);
    });
    return () => {
      current = false;
    };
  }, [uiLang, attempt]);

  const owner = role === 'owner';
  const openTopStock = async () => {
    const names = new Set(data?.top_products.map((p) => p.product_name));
    const products = await request<{ products: Product[] }>('get', '/api/products')
      .then((r) => r.products)
      .catch(() => []);
    const ids = products.filter((p) => names.has(p.product_name)).map((p) => p.id);
    onOpen({ screen: 'maal', maal: { tab: 'stock', product_ids: ids } });
  };

  const periodOptions: Array<{ key: PeriodKey; label: string }> = [
    { key: '1', label: pick(uiLang, 'Aaj', 'आज', 'Today') },
    { key: '7', label: pick(uiLang, '7 din', '7 दिन', '7 days') },
    { key: '30', label: pick(uiLang, '30 din', '30 दिन', '30 days') },
    { key: '90', label: pick(uiLang, '90 din', '90 दिन', '90 days') },
    { key: 'month', label: pick(uiLang, 'Is mahine', 'इस महीने', 'This month') },
  ];

  const subtitle = data
    ? `${dateLabel(uiLang, data.from_date)} – ${dateLabel(uiLang, data.to_date)} · ${pick(uiLang, 'Wapsi ghatakar, cancel bill chhodkar', 'वापसी घटाकर, रद्द बिल छोड़कर', 'Net of returns, excluding cancelled bills')}`
    : undefined;

  return (
    <>
      <PageHeader
        title={pick(uiLang, 'Hisaab aur reports', 'हिसाब और रिपोर्ट', 'Reports & Analytics')}
        subtitle={subtitle}
        actions={
          <>
            <Button data-sarthi-id="hisaab.numbers" aria-pressed={numbers} onClick={() => setNumbers(!numbers)}>
              {numbers ? pick(uiLang, 'Number chhupao', 'नंबर छुपाओ', 'Hide numbers') : pick(uiLang, 'Number dikhao', 'नंबर दिखाओ', 'Show numbers')}
            </Button>
            <Button data-sarthi-id="hisaab.more" onClick={() => onAdvancedChange(true)}>
              {pick(uiLang, 'Aur jaankari', 'और जानकारी', 'More analysis')}
            </Button>
          </>
        }
      />

      <div className="flex flex-wrap items-center gap-2" role="group" aria-label={pick(uiLang, 'Kitne din ka hisaab', 'कितने दिन का हिसाब', 'Report period')}>
        {periodOptions.map((opt) => (
          <Button
            key={opt.key}
            data-sarthi-id={`hisaab.days.${opt.key}`}
            aria-pressed={periodKey === opt.key}
            tone={periodKey === opt.key ? 'primary' : 'secondary'}
            onClick={() => setPeriodKey(opt.key)}
          >
            {opt.label}
          </Button>
        ))}
      </div>

      {error && (
        <Notice kind="error">
          <div className="flex flex-wrap items-center gap-3">
            <span>{pick(uiLang, 'Hisaab nahi khul paaya.', 'हिसाब नहीं खुल पाया।', 'Could not load reports.')} {error}</span>
            <Button onClick={() => setAttempt(attempt + 1)}>{pick(uiLang, 'Dobara koshish', 'दोबारा कोशिश', 'Try again')}</Button>
          </div>
        </Notice>
      )}

      {!data && loading && (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Skeleton className="h-28" />
            <Skeleton className="h-28" />
            <Skeleton className="h-28" />
            <Skeleton className="h-28" />
          </div>
          <Skeleton className="h-72" />
        </div>
      )}

      {data && (
        <div className={`space-y-5 ${loading ? 'opacity-60' : ''}`} aria-busy={loading}>
          {owner && <CloseDay days={data.by_day} uiLang={uiLang} />}
          <Totals data={data} owner={owner} uiLang={uiLang} onAddCost={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })} />

          {data.total <= 0 ? (
            <Card>
              <Empty
                icon={<FiShoppingBag />}
                title={pick(uiLang, 'Abhi koi bikri nahi hai', 'अभी कोई बिक्री नहीं है', 'No net sales in this period')}
                action={
                  <Button tone="primary" data-sarthi-id="hisaab.first_bill" onClick={() => onOpen({ screen: 'bill' })}>
                    {pick(uiLang, 'Naya bill banao', 'नया बिल बनाओ', 'New Bill')}
                  </Button>
                }
              >
                {data.bills === 0
                  ? pick(
                      uiLang,
                      `Pichhle ${data.by_day.length} din mein koi bill nahi hai. Bill banate hi yahan hisaab dikhega.`,
                      `पिछले ${data.by_day.length} दिन में कोई बिल नहीं है। बिल बनाते ही यहाँ हिसाब दिखेगा।`,
                      `No bills in the last ${plural(data.by_day.length, 'day')}. Reports will appear after your first bill.`
                    )
                  : pick(uiLang, 'Is dauraan jo bika, sab wapas aa gaya.', 'इस दौरान जो बिका, सब वापस आ गया।', 'Everything sold in this period was returned.')}
              </Empty>
            </Card>
          ) : (
            <>
              <Card
                data-sarthi-id="hisaab.sales"
                title={salesTitle(uiLang, data)}
                subtitle={pick(uiLang, 'Asli bikri aur agle 7 din ka andaza', 'असली बिक्री और अगले 7 दिन का अंदाज़ा', 'Actual net sales and 7-day forecast when enough history exists')}
                action={
                  <Button data-sarthi-id="hisaab.sales.action" onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}>
                    {pick(uiLang, 'Aage ke liye maal dekho', 'आगे के लिए माल देखो', 'Check stock ahead')}
                  </Button>
                }
              >
                <SalesChart days={chartDays} forecast={forecast} title={salesTitle(uiLang, data)} uiLang={uiLang} dark={dark} />
                <ForecastNote forecast={forecast} failed={forecastFailed} today={data.to_date} uiLang={uiLang} />
                {numbers && <DayNumbers data={data} forecast={forecast} uiLang={uiLang} />}
              </Card>

              <div className="grid gap-4 lg:grid-cols-2">
                {data.top_products.length > 0 && (
                  <Card
                    data-sarthi-id="hisaab.products"
                    title={productTitle(uiLang, data.top_products, data.total)}
                    subtitle={pick(uiLang, 'Sabse zyada bikri ke hisaab se', 'सबसे ज़्यादा बिक्री के हिसाब से', 'Ranked by net sales contribution')}
                    action={
                      <Button data-sarthi-id="hisaab.products.action" onClick={() => void openTopStock()}>
                        {pick(uiLang, 'Inka stock dekho', 'इनका स्टॉक देखो', 'View their stock')}
                      </Button>
                    }
                  >
                    <Bars
                      rows={data.top_products.slice(0, MOST_BARS).map((p) => ({
                        name: p.product_name,
                        total: p.total,
                        meta: `${p.quantity} ${pick(uiLang, 'bika', 'बिका', 'sold')} · ${share(p.total, data.total)}`,
                      }))}
                      uiLang={uiLang}
                    />
                  </Card>
                )}

                {data.by_payment.length > 0 && (
                  <PaymentMix data={data} uiLang={uiLang} dark={dark} onOpen={onOpen} onOpenDaybook={onOpenDaybook} />
                )}
              </div>

              <div className="grid gap-4 lg:grid-cols-2">
                {data.by_category.length > 0 && (
                  <Card
                    data-sarthi-id="hisaab.categories"
                    title={categoryTitle(uiLang, data.by_category, data.total)}
                    subtitle={pick(uiLang, 'Category ke hisaab se bikri', 'कैटेगरी के हिसाब से बिक्री', 'Category-wise sales share')}
                    action={
                      owner ? (
                        <Button
                          data-sarthi-id="hisaab.categories.action"
                          onClick={() => onOpen({ screen: 'maal', maal: { tab: 'purchase' } })}
                        >
                          {pick(uiLang, 'Maal mangao', 'माल मँगाओ', 'Order stock')}
                        </Button>
                      ) : undefined
                    }
                  >
                    <Bars
                      rows={data.by_category.map((c) => ({
                        name: categoryName(uiLang, c.name),
                        total: c.total,
                        meta: share(c.total, data.total),
                      }))}
                      uiLang={uiLang}
                    />
                  </Card>
                )}

                <Card
                  data-sarthi-id="hisaab.hours"
                  title={hourTitle(uiLang, data.by_hour, data.bills)}
                  subtitle={pick(uiLang, 'Din aur samay ke hisaab se ausat bikri', 'दिन और समय के हिसाब से औसत बिक्री', 'Average sales by weekday and hour')}
                  action={
                    <Button data-sarthi-id="hisaab.hours.action" onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}>
                      {pick(uiLang, 'Khaali samay mein maal gino', 'खाली समय में माल गिनो', 'Count stock during quiet hours')}
                    </Button>
                  }
                >
                  <HeatGrid cells={data.by_hour} numbers={numbers} uiLang={uiLang} />
                </Card>
              </div>
            </>
          )}

          {/* Live operational snapshots — explicitly labeled so they are never confused with historical period totals */}
          <div className="grid gap-4 lg:grid-cols-2">
            {stock && <InventoryHealthCard stock={stock} uiLang={uiLang} onOpen={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })} />}
            {balances && <CreditHealthCard balances={balances} uiLang={uiLang} onOpen={() => onOpen({ screen: 'khata' })} />}
          </div>

          <PredictiveInsights uiLang={uiLang} role={role} onOpen={onOpen} reloadKey={attempt} />
        </div>
      )}
    </>
  );
}

function Totals({ data, owner, uiLang, onAddCost }: { data: Hisaab; owner: boolean; uiLang: UILanguage; onAddCost: () => void }) {
  const n = data.by_day.length;
  const covered = data.profit_covers_pct ?? 0;
  const delta = periodDeltaPct(data.total, data.previous_total);
  const avg = avgBillAmount(data.total, data.bills);
  const marginPct =
    data.profit !== null && data.profit !== undefined && data.total > 0 && covered > 0
      ? Math.round((1000 * data.profit) / (data.total * (covered / 100))) / 10
      : null;

  return (
    <div className="space-y-3">
      <div className={`grid gap-3 sm:grid-cols-2 ${owner ? 'lg:grid-cols-4' : 'lg:grid-cols-3'}`}>
        <KpiCard
          testId="hisaab-total"
          label={pick(uiLang, `Pichhle ${n} din ki bikri`, `पिछले ${n} दिन की बिक्री`, `Net sales (${plural(n, 'day')})`)}
          value={rupees(data.total)}
          accent="blue"
          icon={<FiTrendingUp className="h-4 w-4" />}
          delta={delta !== null ? `${delta > 0 ? '▲ +' : delta < 0 ? '▼ ' : ''}${delta}%` : undefined}
          deltaTone={delta !== null ? (delta > 0 ? 'good' : delta < 0 ? 'danger' : 'neutral') : 'neutral'}
          hint={
            delta !== null
              ? pick(uiLang, `pichhle ${n} din se`, `पिछले ${n} दिन से`, `vs previous ${plural(n, 'day')}`)
              : pick(uiLang, 'Tulna ke liye pehle ka data nahi', 'तुलना के लिए पहले का डेटा नहीं', 'No prior baseline for comparison')
          }
        />

        <KpiCard
          label={pick(uiLang, 'Bill', 'बिल', 'Bills')}
          value={data.bills.toLocaleString('en-IN')}
          icon={<FiFileText className="h-4 w-4" />}
          hint={pick(uiLang, 'Cancel bill shamil nahi', 'रद्द बिल शामिल नहीं', 'Excludes cancelled bills')}
        />

        <KpiCard
          label={pick(uiLang, 'Ausat bill', 'औसत बिल', 'Average bill value')}
          value={rupees(avg)}
          hint={pick(uiLang, 'Kul bikri ÷ bill', 'कुल बिक्री ÷ बिल', 'Net sales ÷ bills')}
        />

        {owner && (
          <KpiCard
            wrapperTestId="hisaab-profit"
            label={pick(uiLang, 'Kul munafa', 'कुल मुनाफ़ा', 'Gross profit')}
            value={data.bills > 0 ? rupees(data.profit) : '—'}
            accent={data.bills > 0 && covered < 100 ? 'amber' : 'emerald'}
            delta={
              data.bills > 0 && covered < 100
                ? pick(uiLang, `${Math.floor(covered)}% cost`, `${Math.floor(covered)}% लागत`, `${Math.floor(covered)}% cost covered`)
                : marginPct !== null
                  ? `${marginPct}% ${pick(uiLang, 'margin', 'मार्जिन', 'margin')}`
                  : undefined
            }
            deltaTone={covered < 100 ? 'warning' : 'good'}
            hint={
              data.bills > 0 && covered < 100
                ? data.profit == null
                  ? pick(uiLang, 'Kharid daam missing', 'ख़रीद दाम नहीं लिखा', 'Purchase costs missing')
                  : pick(uiLang, 'Adhoora hisaab', 'अधूरा हिसाब', 'Incomplete estimate')
                : undefined
            }
          />
        )}
      </div>

      {owner && data.bills > 0 && covered < 100 && (
        <Notice kind="warning">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span>
              {data.profit == null
                ? pick(
                    uiLang,
                    'Kharid ka daam likha nahi hai, isliye munafa abhi pata nahi.',
                    'ख़रीद का दाम लिखा नहीं है, इसलिए मुनाफ़ा अभी पता नहीं।',
                    'Gross profit is unavailable because purchase costs are missing for sold items.'
                  )
                : pick(
                    uiLang,
                    `Yeh munafa sirf ${Math.floor(covered)}% bikri ka hai; baaki maal ka kharid daam likha nahi hai.`,
                    `यह मुनाफ़ा सिर्फ़ ${Math.floor(covered)}% बिक्री का है; बाकी माल का ख़रीद दाम लिखा नहीं है।`,
                    `Gross profit covers only ${Math.floor(covered)}% of sales; purchase costs are missing for the remaining items.`
                  )}
            </span>
            <Button data-sarthi-id="hisaab.add_cost" onClick={onAddCost}>
              {pick(uiLang, 'Kharid daam likho', 'ख़रीद दाम लिखो', 'Add purchase cost')}
            </Button>
          </div>
        </Notice>
      )}
    </div>
  );
}

function ForecastNote({
  forecast,
  failed,
  today,
  uiLang,
}: {
  forecast: SalesForecast | null;
  failed: boolean;
  today: string;
  uiLang: UILanguage;
}) {
  if (failed) {
    return (
      <p className="mt-3 text-sm text-slate-600 dark:text-slate-400" data-testid="forecast-missing">
        {pick(
          uiLang,
          'Aage ka andaza abhi nahi mil paaya. Baaki hisaab sahi hai.',
          'आगे का अंदाज़ा अभी नहीं मिल पाया। बाकी हिसाब सही है।',
          'Sales forecast is unavailable right now. The rest of your report is up to date.'
        )}
      </p>
    );
  }
  if (!forecast) return null;
  // Note: forecast.message already includes the single low-confidence caveat when basis_days < 14 — do not duplicate it here.
  return (
    <div className="mt-3 space-y-1.5 text-sm">
      <p className="font-medium text-slate-800 dark:text-slate-200" data-testid="forecast-message">
        {forecast.message}
      </p>
      {forecast.enough_data && (
        <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-600 dark:text-slate-400">
          <span className="inline-flex items-center gap-2">
            <span aria-hidden="true" className="w-6 border-t-2 border-brand-600 dark:border-brand-500" />
            {pick(uiLang, 'Asli bikri', 'असली बिक्री', 'Actual sales')}
          </span>
          {forecast.days[0]?.business_date === today && (
            <span className="inline-flex items-center gap-2">
              <span aria-hidden="true" className="h-2.5 w-2.5 rounded-full bg-brand-600 dark:bg-brand-500" />
              {pick(uiLang, 'Aaj ab tak', 'आज अब तक', 'Today so far')}
            </span>
          )}
          <span className="inline-flex items-center gap-2">
            <span aria-hidden="true" className="w-6 border-t-2 border-dashed border-brand-600 dark:border-brand-500" />
            {pick(uiLang, 'Andaza', 'अंदाज़ा', 'Forecast')}
          </span>
          {forecast.days.some((d) => d.interval_available !== false) && (
            <span className="inline-flex items-center gap-2">
              <span aria-hidden="true" className="h-3.5 w-6 rounded-sm bg-brand-600/20 dark:bg-brand-500/25" />
              {pick(uiLang, 'Itne ke beech reh sakti hai', 'इतने के बीच रह सकती है', 'Expected range')}
            </span>
          )}
        </p>
      )}
      <p className="text-xs text-slate-500 dark:text-slate-400" data-testid="refund-date-note">
        {pick(
          uiLang,
          'Note: Upar ka hisaab baad ki wapsi asli bikri wale din se ghatata hai; bikri ka andaza wapsi ko wapsi wale din ghatata hai, isliye kisi pichhle din ke dono number alag ho sakte hain.',
          'नोट: ऊपर का हिसाब बाद की वापसी असली बिक्री वाले दिन से घटाता है; बिक्री का अंदाज़ा वापसी को वापसी वाले दिन घटाता है, इसलिए किसी पिछले दिन के दोनों नंबर अलग हो सकते हैं।',
          'Note: Reports adjust the original sale date for later refunds, while forecasts subtract refunds on the actual refund date—so the two views can differ for a past day.'
        )}
      </p>
      {(forecast.undated_cancellations ?? 0) > 0 && (
        <p className="text-xs text-amber-700 dark:text-amber-300" data-testid="undated-cancellations-note">
          {pick(
            uiLang,
            `Purane ${forecast.undated_cancellations} cancel bill mein cancel tareekh nahi thi, isliye unhein andaze ke itihas se chhoda gaya hai.`,
            `पुराने ${forecast.undated_cancellations} रद्द बिलों में रद्द तारीख़ दर्ज नहीं थी, इसलिए उन्हें अंदाज़े के इतिहास से छोड़ा गया है।`,
            `${plural(forecast.undated_cancellations ?? 0, 'older cancelled bill')} without a recorded cancellation date ${(forecast.undated_cancellations ?? 0) === 1 ? 'was' : 'were'} excluded from forecast history.`
          )}
        </p>
      )}
    </div>
  );
}

function DayNumbers({ data, forecast, uiLang }: { data: Hisaab; forecast: SalesForecast | null; uiLang: UILanguage }) {
  const rows = [
    ...daysSinceOpening(data).map((d) => ({ date: d.business_date, text: rupees(d.total), kind: 'actual' as const })),
    ...(forecast?.days ?? []).map((d) => ({
      date: d.business_date,
      text: `${pick(uiLang, 'Andaza', 'अंदाज़ा', 'Forecast')} ${rupees(Math.round(d.expected))}${d.interval_available === false ? '' : ` (${rupees(Math.round(d.low))} – ${rupees(Math.round(d.high))})`}`,
      kind: 'forecast' as const,
    })),
  ].reverse();
  return (
    <div className="mt-4 max-h-64 overflow-y-auto rounded-lg border border-slate-200 dark:border-slate-700" tabIndex={0} role="region" aria-label={pick(uiLang, 'Har din ki bikri', 'हर दिन की बिक्री', 'Daily sales table')}>
      <table className="w-full text-sm">
        <thead className="sticky top-0 bg-slate-50 dark:bg-slate-800">
          <tr className="text-left text-xs font-semibold text-slate-600 dark:text-slate-300">
            <th className="px-3 py-2">{pick(uiLang, 'Tareekh', 'तारीख', 'Date')}</th>
            <th className="px-3 py-2 text-right">{pick(uiLang, 'Bikri / Andaza', 'बिक्री / अंदाज़ा', 'Sales / Forecast')}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.date + r.text} className="border-t border-slate-100 dark:border-slate-800">
              <th scope="row" className="px-3 py-2 text-left font-normal">
                {weekdayName(uiLang, weekdayOf(r.date), true)}, {dateLabel(uiLang, r.date)}
                {r.kind === 'forecast' && (
                  <Badge tone="info" className="ml-2">
                    {pick(uiLang, 'Andaza', 'अंदाज़ा', 'Forecast')}
                  </Badge>
                )}
              </th>
              <td className="px-3 py-2 text-right tabular-nums font-medium">{r.text}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Sorted horizontal bars with exact amounts and contextual meta (qty / % share). */
function Bars({ rows, uiLang }: { rows: Array<{ name: string; total: number; meta?: string }>; uiLang: UILanguage }) {
  const rest = rows.slice(MOST_BARS);
  const top = Math.max(1, rows[0]?.total ?? 1);
  return (
    <ul className="space-y-3">
      {rows.slice(0, MOST_BARS).map((r) => (
        <li key={r.name} className="text-sm">
          <div className="mb-1 flex items-baseline justify-between gap-3">
            <span className="min-w-0 truncate font-medium text-slate-800 dark:text-slate-100" title={r.name}>
              {r.name}
            </span>
            <span className="shrink-0 tabular-nums font-semibold text-slate-900 dark:text-slate-50">{rupees(r.total)}</span>
          </div>
          <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800" aria-hidden="true">
            <div
              className="h-full min-w-[3px] rounded-full bg-brand-600 dark:bg-brand-500"
              style={{ width: `${Math.max(0, Math.min(100, (100 * r.total) / top))}%` }}
            />
          </div>
          {r.meta && <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400 tabular-nums">{r.meta}</p>}
        </li>
      ))}
      {rest.length > 0 && (
        <li className="flex justify-between gap-3 border-t border-slate-100 pt-2 text-sm text-slate-600 dark:border-slate-800 dark:text-slate-400">
          <span>{pick(uiLang, `Baaki ${rest.length}`, `बाकी ${rest.length}`, `Other (${rest.length})`)}</span>
          <span className="tabular-nums font-medium">{rupees(Math.round(100 * rest.reduce((sum, r) => sum + r.total, 0)) / 100)}</span>
        </li>
      )}
    </ul>
  );
}

function PaymentMix({
  data,
  uiLang,
  dark,
  onOpen,
  onOpenDaybook,
}: Pick<HisaabScreenProps, 'uiLang' | 'dark' | 'onOpen' | 'onOpenDaybook'> & { data: Hisaab }) {
  const hasUdhaar = data.by_payment.some((p) => p.name === 'udhaar');
  const action: ReactNode = hasUdhaar ? (
    <Button data-sarthi-id="hisaab.payments.action" onClick={() => onOpen({ screen: 'khata' })}>
      {pick(uiLang, 'Udhaar wapas maango', 'उधार वापस माँगो', 'Follow up on dues')}
    </Button>
  ) : (
    <Button data-sarthi-id="hisaab.payments.action" onClick={onOpenDaybook}>
      {pick(uiLang, 'Aaj ka galla dekho', 'आज का गल्ला देखो', 'Open daybook')}
    </Button>
  );
  return (
    <Card
      data-sarthi-id="hisaab.payments"
      title={paymentTitle(uiLang, data.by_payment, data.total)}
      subtitle={pick(uiLang, 'Net bikri mool payment ke hisaab se. Refund ka tareeka daybook mein dekhein.', 'शुद्ध बिक्री मूल भुगतान के अनुसार। वापसी का तरीका बही में देखें।', 'Net sales by original payment method. See the daybook for actual refund methods.')}
      action={action}
    >
      <PaymentBreakdown rows={data.by_payment} total={data.total} uiLang={uiLang} dark={dark} />
    </Card>
  );
}

function InventoryHealthCard({ stock, uiLang, onOpen }: { stock: StockStatus; uiLang: UILanguage; onOpen: () => void }) {
  const attention = [...stock.items].sort(byAttention).filter((i) => i.status === 'out' || i.status === 'low').slice(0, 4);
  return (
    <Card
      data-sarthi-id="hisaab.inventory_health"
      title={pick(uiLang, 'Stock ki sthiti', 'स्टॉक की स्थिति', 'Inventory health')}
      subtitle={pick(uiLang, 'Abhi ki taaza sthiti (itihas nahi)', 'अभी की ताज़ा स्थिति (इतिहास नहीं)', 'Current live snapshot')}
      action={
        <Button onClick={onOpen}>
          <FiPackage aria-hidden="true" className="h-4 w-4" />
          {pick(uiLang, 'Maal dekho', 'माल देखो', 'Open inventory')}
        </Button>
      }
    >
      <div className="mb-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div className="rounded-lg border border-slate-200 p-2.5 dark:border-slate-700">
          <p className="text-xs text-slate-500 dark:text-slate-400">{pick(uiLang, 'Theek', 'ठीक', 'In stock')}</p>
          <p className="text-xl font-bold tabular-nums text-emerald-700 dark:text-emerald-300">{stock.counts.ok}</p>
        </div>
        <div className="rounded-lg border border-slate-200 p-2.5 dark:border-slate-700">
          <p className="text-xs text-slate-500 dark:text-slate-400">{pick(uiLang, 'Kam', 'कम', 'Low stock')}</p>
          <p className="text-xl font-bold tabular-nums text-amber-700 dark:text-amber-300">{stock.counts.low}</p>
        </div>
        <div className="rounded-lg border border-slate-200 p-2.5 dark:border-slate-700">
          <p className="text-xs text-slate-500 dark:text-slate-400">{pick(uiLang, 'Khatam', 'ख़त्म', 'Out')}</p>
          <p className="text-xl font-bold tabular-nums text-red-700 dark:text-red-300">{stock.counts.out}</p>
        </div>
        <div className="rounded-lg border border-slate-200 p-2.5 dark:border-slate-700">
          <p className="text-xs text-slate-500 dark:text-slate-400">{pick(uiLang, 'Dheema', 'धीमा', 'Slow-moving')}</p>
          <p className="text-xl font-bold tabular-nums text-slate-700 dark:text-slate-200">{stock.counts.slow}</p>
        </div>
      </div>
      {attention.length === 0 ? (
        <p className="text-sm text-emerald-700 dark:text-emerald-300">
          {pick(uiLang, 'Koi maal turant mangwane ki zaroorat nahi.', 'कोई माल तुरंत मँगवाने की ज़रूरत नहीं।', 'No items urgently need restocking.')}
        </p>
      ) : (
        <ul className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
          {attention.map((i) => (
            <li key={i.id} className="flex items-center justify-between gap-2 py-2">
              <span className="truncate font-medium">{i.product_name}</span>
              <span className="flex shrink-0 items-center gap-2">
                {i.days_left !== null && (
                  <span className="text-xs text-slate-500 dark:text-slate-400">
                    {i.days_left < 1
                      ? pick(uiLang, '<1 din', '<1 दिन', '<1 day')
                      : pick(uiLang, `${Math.floor(i.days_left)} din`, `${Math.floor(i.days_left)} दिन`, plural(Math.floor(i.days_left), 'day'))}
                  </span>
                )}
                <Badge tone={i.status === 'out' ? 'danger' : 'warning'}>
                  {i.stock ?? 0} {i.unit}
                </Badge>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function CreditHealthCard({ balances, uiLang, onOpen }: { balances: KhataBalance[]; uiLang: UILanguage; onOpen: () => void }) {
  const open = balances.filter((b) => b.balance > 0);
  const totalDue = open.reduce((s, b) => s + Math.round(b.balance * 100), 0) / 100;
  const oldest = [...open].sort((a, b) => b.oldest_due_days - a.oldest_due_days || b.balance - a.balance).slice(0, 4);
  return (
    <Card
      data-sarthi-id="hisaab.credit_health"
      title={pick(uiLang, 'Udhaar ki sthiti', 'उधार की स्थिति', 'Customer credit snapshot')}
      subtitle={pick(uiLang, 'Abhi ka kul baaki', 'अभी का कुल बाकी', 'Current receivables')}
      action={
        <Button onClick={onOpen}>
          <FiBookOpen aria-hidden="true" className="h-4 w-4" />
          {pick(uiLang, 'Khata kholein', 'खाता खोलें', 'Open credit')}
        </Button>
      }
    >
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-700 dark:bg-slate-800/50">
        <div>
          <p className="text-xs text-slate-500 dark:text-slate-400">{pick(uiLang, 'Kul baaki', 'कुल बाकी', 'Total outstanding')}</p>
          <p className="text-2xl font-bold tabular-nums text-slate-900 dark:text-slate-50">{rupees(totalDue)}</p>
        </div>
        <Badge tone={open.length > 0 ? 'warning' : 'good'}>
          {pick(uiLang, `${open.length} grahak`, `${open.length} ग्राहक`, plural(open.length, 'customer'))}
        </Badge>
      </div>
      {oldest.length === 0 ? (
        <p className="text-sm text-emerald-700 dark:text-emerald-300">
          {pick(uiLang, 'Sabhi payment chukta hain.', 'सभी भुगतान चुकता हैं।', 'All payments are settled.')}
        </p>
      ) : (
        <ul className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
          {oldest.map((b) => (
            <li key={b.customer} className="flex items-center justify-between gap-2 py-2">
              <div className="min-w-0">
                <p className="truncate font-medium">{b.customer}</p>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  {pick(uiLang, `${b.oldest_due_days} din se baaki`, `${b.oldest_due_days} दिन से बाकी`, `Oldest due: ${plural(b.oldest_due_days, 'day')}`)}
                </p>
              </div>
              <span className="shrink-0 font-semibold tabular-nums text-amber-800 dark:text-amber-300">{rupees(b.balance)}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
