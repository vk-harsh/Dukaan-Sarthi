import { useEffect, useMemo, useState, type ReactNode } from 'react';
import type { Hisaab, JobAction, Product, SalesForecast } from '../../api/contract';
import type { Analysis } from '../../components/Dashboard/useAnalysis';
import { AdvancedAnalysis } from '../../components/Dashboard/AdvancedAnalysis';
import { useApi } from '../../hooks/useApi';
import { sanitizeUiError, type UILanguage } from '../../i18n/strings';
import { Button, Card, Empty, Notice, pick, rupees } from '../../ui/kit';
import {
  categoryName,
  categoryTitle,
  dateLabel,
  daysSinceOpening,
  hourTitle,
  paymentName,
  paymentTitle,
  productTitle,
  salesTitle,
  weekdayName,
  weekdayOf,
} from './conclusions';
import { CloseDay } from './CloseDay';
import { HeatGrid } from './HeatGrid';
import { SalesChart } from './SalesChart';

const PERIODS = [7, 30, 90];
const MOST_BARS = 8;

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
    <div className="space-y-4" data-sarthi-id="section.insights_charts">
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
  const [days, setDays] = useState(30);
  const [data, setData] = useState<Hisaab | null>(null);
  const [forecast, setForecast] = useState<SalesForecast | null>(null);
  const [forecastFailed, setForecastFailed] = useState(false);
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
    return () => {
      current = false;
    };
  }, [uiLang, attempt]);

  const owner = role === 'owner';
  const openTopStock = async () => {
    const names = new Set(data?.top_products.map((p) => p.product_name));
    const products = await request<{ products: Product[] }>('get', '/api/products')
      .then((r) => r.products)
      .catch(() => []); // Maal still opens, only without the selection
    const ids = products.filter((p) => names.has(p.product_name)).map((p) => p.id);
    onOpen({ screen: 'maal', maal: { tab: 'stock', product_ids: ids } });
  };

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex gap-2" role="group" aria-label={pick(uiLang, 'Kitne din ka hisaab', 'कितने दिन का हिसाब', 'Report period')}>
          {PERIODS.map((n) => (
            <Button
              key={n}
              data-sarthi-id={`hisaab.days.${n}`}
              aria-pressed={days === n}
              tone={days === n ? 'primary' : 'secondary'}
              onClick={() => setDays(n)}
            >
              {pick(uiLang, `${n} din`, `${n} दिन`, `${n} days`)}
            </Button>
          ))}
        </div>
        <Button data-sarthi-id="hisaab.numbers" aria-pressed={numbers} onClick={() => setNumbers(!numbers)}>
          {numbers ? pick(uiLang, 'Number chhupao', 'नंबर छुपाओ', 'Hide numbers') : pick(uiLang, 'Number dikhao', 'नंबर दिखाओ', 'Show numbers')}
        </Button>
        <Button data-sarthi-id="hisaab.more" className="ml-auto" onClick={() => onAdvancedChange(true)}>
          {pick(uiLang, 'Aur jaankari', 'और जानकारी', 'More analysis')}
        </Button>
      </div>

      {error && (
        <Notice kind="error">
          <span className="mr-3">{pick(uiLang, 'Hisaab nahi khul paaya.', 'हिसाब नहीं खुल पाया।', 'Could not load reports.')} {error}</span>
          <Button onClick={() => setAttempt(attempt + 1)}>{pick(uiLang, 'Dobara koshish', 'दोबारा कोशिश', 'Try again')}</Button>
        </Notice>
      )}
      {!data && loading && <p className="text-base">{pick(uiLang, 'Hisaab ban raha hai…', 'हिसाब बन रहा है…', 'Preparing report…')}</p>}

      {data && (
        <div className={`space-y-4 ${loading ? 'opacity-60' : ''}`} aria-busy={loading}>
          {owner && <CloseDay days={data.by_day} uiLang={uiLang} />}
          <Totals data={data} owner={owner} uiLang={uiLang} onAddCost={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })} />

          {data.total <= 0 ? (
            <Card>
              <Empty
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
                      `No bills in the last ${data.by_day.length} days. Reports will appear after your first bill.`
                    )
                  : pick(uiLang, 'Is dauraan jo bika, sab wapas aa gaya.', 'इस दौरान जो बिका, सब वापस आ गया।', 'Everything sold in this period was returned.')}
              </Empty>
            </Card>
          ) : (
            <>
              <Card
                data-sarthi-id="hisaab.sales"
                title={salesTitle(uiLang, data)}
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

              <Card
                data-sarthi-id="hisaab.hours"
                title={hourTitle(uiLang, data.by_hour, data.bills)}
                action={
                  <Button data-sarthi-id="hisaab.hours.action" onClick={() => onOpen({ screen: 'maal', maal: { tab: 'stock' } })}>
                    {pick(uiLang, 'Khaali samay mein maal gino', 'खाली समय में माल गिनो', 'Count stock during quiet hours')}
                  </Button>
                }
              >
                <HeatGrid cells={data.by_hour} numbers={numbers} uiLang={uiLang} />
              </Card>

              <div className="grid gap-4 lg:grid-cols-2">
                {data.top_products.length > 0 && (
                  <Card
                    data-sarthi-id="hisaab.products"
                    title={productTitle(uiLang, data.top_products, data.total)}
                    action={
                      <Button data-sarthi-id="hisaab.products.action" onClick={() => void openTopStock()}>
                        {pick(uiLang, 'Inka stock dekho', 'इनका स्टॉक देखो', 'View their stock')}
                      </Button>
                    }
                  >
                    <Bars rows={data.top_products.slice(0, MOST_BARS).map((p) => ({ name: p.product_name, total: p.total }))} uiLang={uiLang} />
                  </Card>
                )}
                {data.by_category.length > 0 && (
                  <Card
                    data-sarthi-id="hisaab.categories"
                    title={categoryTitle(uiLang, data.by_category, data.total)}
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
                    <Bars rows={data.by_category.map((c) => ({ ...c, name: categoryName(uiLang, c.name) }))} uiLang={uiLang} />
                  </Card>
                )}
              </div>

              {data.by_payment.length > 0 && <PaymentMix data={data} uiLang={uiLang} onOpen={onOpen} onOpenDaybook={onOpenDaybook} />}
            </>
          )}
        </div>
      )}
    </>
  );
}

function Totals({ data, owner, uiLang, onAddCost }: { data: Hisaab; owner: boolean; uiLang: UILanguage; onAddCost: () => void }) {
  const n = data.by_day.length;
  const covered = data.profit_covers_pct ?? 0;
  return (
    <Card>
      <div className="flex flex-wrap items-end gap-x-10 gap-y-3">
        <div>
          <p className="text-sm text-slate-600 dark:text-slate-400">{pick(uiLang, `Pichhle ${n} din ki bikri`, `पिछले ${n} दिन की बिक्री`, `Sales (last ${n} days)`)}</p>
          <p className="text-5xl font-bold" data-testid="hisaab-total">
            {rupees(data.total)}
          </p>
        </div>
        <div>
          <p className="text-sm text-slate-600 dark:text-slate-400">{pick(uiLang, 'Bill', 'बिल', 'Bills')}</p>
          <p className="text-xl font-semibold">{data.bills.toLocaleString('en-IN')}</p>
        </div>
        {owner && data.bills > 0 && (
          <div data-testid="hisaab-profit">
            <p className="text-sm text-slate-600 dark:text-slate-400">{pick(uiLang, 'Munafa', 'मुनाफ़ा', 'Profit')}</p>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <p className="text-xl font-semibold">{rupees(data.profit)}</p>
              {covered < 100 && (
                <>
                  <p className="text-base text-slate-700 dark:text-slate-300">
                    {data.profit == null
                      ? pick(uiLang, 'Kharid ka daam likha nahi hai, isliye pata nahi.', 'ख़रीद का दाम लिखा नहीं है, इसलिए पता नहीं।', 'Unknown because purchase costs are missing.')
                      : pick(
                          uiLang,
                          `Sirf ${Math.floor(covered)}% bikri ka; baaki maal ka kharid daam likha nahi hai.`,
                          `सिर्फ़ ${Math.floor(covered)}% बिक्री का; बाकी माल का ख़रीद दाम लिखा नहीं है।`,
                          `Covers only ${Math.floor(covered)}% of sales; purchase costs are missing for the rest.`
                        )}
                  </p>
                  <Button data-sarthi-id="hisaab.add_cost" onClick={onAddCost}>
                    {pick(uiLang, 'Kharid daam likho', 'ख़रीद दाम लिखो', 'Add purchase cost')}
                  </Button>
                </>
              )}
            </div>
          </div>
        )}
      </div>
    </Card>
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
      <p className="mt-2 text-base" data-testid="forecast-missing">
        {pick(uiLang, 'Aage ka andaza abhi nahi mil paaya. Baaki hisaab sahi hai.', 'आगे का अंदाज़ा अभी नहीं मिल पाया। बाकी हिसाब सही है।', 'Sales forecast is unavailable right now. The rest of your report is up to date.')}
      </p>
    );
  }
  if (!forecast) return null;
  return (
    <div className="mt-2 space-y-1 text-base">
      <p data-testid="forecast-message">{forecast.message}</p>
      {forecast.enough_data && (
        <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-slate-600 dark:text-slate-400">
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
          <span className="inline-flex items-center gap-2">
            <span aria-hidden="true" className="h-4 w-6 bg-brand-600/20 dark:bg-brand-500/25" />
            {pick(uiLang, 'Itne ke beech reh sakti hai', 'इतने के बीच रह सकती है', 'Expected range')}
          </span>
          {forecast.low_confidence && (
            <span>
              {pick(
                uiLang,
                `Sirf ${forecast.basis_days} din ke bill hain, isliye andaza kaccha hai.`,
                `सिर्फ़ ${forecast.basis_days} दिन के बिल हैं, इसलिए अंदाज़ा कच्चा है।`,
                `Only ${forecast.basis_days} days of bills so far, so this forecast is rough.`
              )}
            </span>
          )}
        </p>
      )}
    </div>
  );
}

function DayNumbers({ data, forecast, uiLang }: { data: Hisaab; forecast: SalesForecast | null; uiLang: UILanguage }) {
  const rows = [
    ...daysSinceOpening(data).map((d) => ({ date: d.business_date, text: rupees(d.total) })),
    ...(forecast?.days ?? []).map((d) => ({
      date: d.business_date,
      text: `${pick(uiLang, 'Andaza', 'अंदाज़ा', 'Forecast')} ${rupees(Math.round(d.expected))} (${rupees(Math.round(d.low))} – ${rupees(Math.round(d.high))})`,
    })),
  ].reverse();
  return (
    <div className="mt-3 max-h-64 overflow-y-auto" tabIndex={0} role="region" aria-label={pick(uiLang, 'Har din ki bikri', 'हर दिन की बिक्री', 'Daily sales table')}>
      <table className="w-full text-base">
        <tbody>
          {rows.map((r) => (
            <tr key={r.date + r.text} className="border-t border-slate-200 dark:border-slate-700">
              <th scope="row" className="py-1 text-left font-normal">
                {weekdayName(uiLang, weekdayOf(r.date), true)}, {dateLabel(uiLang, r.date)}
              </th>
              <td className="py-1 text-right tabular-nums">{r.text}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Sorted horizontal bars with the amount written on each, so no axis or legend is needed. */
function Bars({ rows, uiLang }: { rows: Array<{ name: string; total: number }>; uiLang: UILanguage }) {
  const rest = rows.slice(MOST_BARS);
  const top = rows[0].total;
  return (
    <ul className="space-y-2">
      {rows.slice(0, MOST_BARS).map((r) => (
        <li key={r.name} className="text-base">
          <div className="flex justify-between gap-3">
            <span className="truncate" title={r.name}>
              {r.name}
            </span>
            <span className="shrink-0 tabular-nums">{rupees(r.total)}</span>
          </div>
          <div
            aria-hidden="true"
            className="h-3 min-w-[2px] rounded-r bg-brand-600 dark:bg-brand-500"
            style={{ width: `${top ? (100 * r.total) / top : 0}%` }}
          />
        </li>
      ))}
      {rest.length > 0 && (
        <li className="flex justify-between gap-3 text-base text-slate-600 dark:text-slate-400">
          <span>{pick(uiLang, `Baaki ${rest.length}`, `बाकी ${rest.length}`, `Other (${rest.length})`)}</span>
          <span className="tabular-nums">{rupees(Math.round(100 * rest.reduce((sum, r) => sum + r.total, 0)) / 100)}</span>
        </li>
      )}
    </ul>
  );
}

function PaymentMix({
  data,
  uiLang,
  onOpen,
  onOpenDaybook,
}: Pick<HisaabScreenProps, 'uiLang' | 'onOpen' | 'onOpenDaybook'> & { data: Hisaab }) {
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
    <Card data-sarthi-id="hisaab.payments" title={paymentTitle(uiLang, data.by_payment, data.total)} action={action}>
      <Bars rows={data.by_payment.map((p) => ({ ...p, name: paymentName(uiLang, p.name) }))} uiLang={uiLang} />
    </Card>
  );
}
