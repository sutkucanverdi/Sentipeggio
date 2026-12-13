import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  ExternalLink,
  Gauge,
  Minus,
  Newspaper,
  ShieldQuestion,
  TrendingDown,
  TrendingUp,
  type LucideIcon,
} from 'lucide-react'
import { lazy, Suspense, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Empty, ErrorNote, Hint, Loading, ModeNotice, PageHeader, Panel, Tabs } from '../components/ui'
import {
  api,
  type CoinCard,
  type CoinOutlook,
  type Odds,
  type Outcome,
  type Position,
  type RiskProfile,
  type SystemInfo,
} from '../lib/api'
import { percent, price, relativeTime, signedUsd, usd } from '../lib/format'
import { useResource } from '../lib/hooks'
import { useLivePrices, type LiveTick } from '../lib/livePrices'
import { FlashOnChange, LiveBadge } from '../components/LivePrice'
import { AlertsPanel, DcaPanel } from '../components/CoinTools'
import { PositionsTable } from '../components/PositionsTable'
import { markCoinsVisited } from '../lib/firstSteps'
import { useSession } from '../lib/session'
import { ManualTrade } from './Trade'

const PriceChart = lazy(() => import('../components/PriceChart'))

const OUTCOME: Record<Outcome, { label: string; icon: LucideIcon; bar: string; text: string }> = {
  up: { label: 'Yükseliş', icon: ArrowUpRight, bar: 'bg-up', text: 'text-up' },
  flat: { label: 'Yatay', icon: Minus, bar: 'bg-ink-3', text: 'text-ink-2' },
  down: { label: 'Düşüş', icon: ArrowDownRight, bar: 'bg-down', text: 'text-down' },
}

/** "%4,2 yükseldi" / "%1,3 düştü" / "değişmedi" */
export function changeWords(ratio: number | null): string {
  if (ratio === null) return 'bilinmiyor'
  if (Math.abs(ratio) < 0.0005) return 'neredeyse değişmedi'
  return `${percent(Math.abs(ratio))} ${ratio > 0 ? 'yükseldi' : 'düştü'}`
}

/** The one-paragraph "what is going on" a beginner reads first. */
export function plainStory(outlook: CoinOutlook): string {
  const { facts, name } = outlook
  const swing = percent(facts.weekly_swing, 0)
  const mood = {
    sakin: 'Fiyat şu an her zamankinden sakin hareket ediyor.',
    normal: 'Fiyat hareketleri şu an olağan seviyede.',
    hareketli: 'Fiyat şu an her zamankinden hareketli; ani iniş çıkışlar olabilir.',
  }[facts.volatility]
  return (
    `${name} son 24 saatte ${changeWords(facts.change_24h)}, son 7 günde ${changeWords(facts.change_7d)}. ` +
    `${mood} Tipik bir haftada fiyat yaklaşık ±${swing} oynuyor.`
  )
}

/** Plain verdict on the replay: does the direction call beat a naive guess? */
export function replayVerdict(replay: CoinOutlook['replay']): string {
  if (replay.hit_rate === null || replay.baseline_hit_rate === null) {
    return 'Geriye dönük test için yeterli fiyat geçmişi yok.'
  }
  const edge = replay.hit_rate - replay.baseline_hit_rate
  if (edge >= 0.03) return 'Yön tahmini, basit tahminden biraz daha iyi çıktı; yine de garanti değil.'
  if (edge <= -0.03) return 'Yön tahmini, basit tahminden daha kötü çıktı. Yön oranlarına güvenmeyin.'
  return 'Yani yön tahmini şansa yakın; tek başına karar vermek için yeterli değil.'
}

export function newsShiftWords(shift: number): string {
  const points = Math.round(Math.abs(shift) * 100)
  if (points === 0) return 'Haberler oranları değiştirmedi.'
  return `Haberler yükseliş olasılığını ${points} puan ${shift > 0 ? 'artırdı' : 'azalttı'}.`
}

const FIRST_COINS = 6

/** The trade box title says plainly whose money is used. */
export function tradeTitle(
  symbol: string,
  mode: 'mock' | 'testnet' | undefined,
  environment: string | null,
): string {
  if (mode === 'mock') return `Demo parayla ${symbol} dene`
  if (environment === 'live') return `${symbol} işlemi aç · gerçek para`
  if (environment === 'testnet') return `${symbol} işlemini test hesabında dene`
  return `${symbol} işlemi aç`
}

function CoinPicker({
  cards,
  live,
  selected,
  onSelect,
}: {
  cards: CoinCard[] | null
  live: Record<string, LiveTick>
  selected: string
  onSelect: (symbol: string) => void
}) {
  const [all, setAll] = useState(false)
  const list = cards ?? []
  // A short list first; the chosen coin always stays visible.
  const shown = all ? list : list.filter((card, index) => index < FIRST_COINS || card.symbol === selected)
  return (
    <div>
      <div className="grid grid-cols-[repeat(auto-fill,minmax(122px,1fr))] gap-2" role="radiogroup" aria-label="Coin seçin">
        {shown.map((card) => {
          const active = card.symbol === selected
          const tick = live[card.symbol]
          const change = tick?.change24h ?? card.change_24h
          const now = tick?.price ?? (card.price ? Number(card.price) : null)
          return (
            <button
              key={card.symbol}
              type="button"
              role="radio"
              aria-checked={active}
              onClick={() => onSelect(card.symbol)}
              title={card.name}
              className={`min-w-0 rounded-2xl border px-3.5 py-3 text-left ${
                active
                  ? 'border-info/45 bg-info/[0.07] shadow-[0_10px_30px_-18px_rgb(207_178_124/0.45)]'
                  : 'border-white/[0.05] bg-white/[0.025] hover:border-white/[0.1] hover:bg-white/[0.045]'
              }`}
            >
              <span className="flex items-baseline justify-between gap-1">
                <span className="text-[13.5px] font-semibold tracking-[0.02em]">{card.symbol}</span>
                <span
                  className={`num truncate text-[11px] ${
                    change === null ? 'text-ink-3' : change >= 0 ? 'text-up' : 'text-down'
                  }`}
                >
                  {change === null ? '—' : `${change >= 0 ? '+' : '−'}${percent(Math.abs(change))}`}
                </span>
              </span>
              <FlashOnChange value={now} className="num mt-1 block truncate text-[13px] text-ink">
                {now ? `$${price(now)}` : '—'}
              </FlashOnChange>
            </button>
          )
        })}
      </div>
      {list.length > FIRST_COINS && (
        <button
          type="button"
          onClick={() => setAll((value) => !value)}
          className="mt-2 text-xs font-semibold text-info hover:underline"
        >
          {all ? 'Daha az göster' : `${list.length} coinin tümünü göster`}
        </button>
      )}
    </div>
  )
}

function OddsBars({ odds }: { odds: Odds }) {
  return (
    <ul className="space-y-2.5">
      {(['up', 'flat', 'down'] as const).map((key) => {
        const style = OUTCOME[key]
        const Icon = style.icon
        const value = odds[key]
        const top = odds.most_likely === key
        return (
          <li key={key}>
            <div className="mb-1 flex items-center justify-between text-[13px]">
              <span className={`flex items-center gap-1.5 ${top ? 'font-bold text-ink' : 'text-ink-2'}`}>
                <Icon size={15} className={style.text} aria-hidden />
                {style.label}
                {top && <span className="rounded bg-raised px-1.5 py-0.5 text-[10px] font-semibold">en olası</span>}
              </span>
              <span className={`num font-semibold ${top ? 'text-ink' : 'text-ink-2'}`}>{percent(value, 0)}</span>
            </div>
            <div
              className="h-2 overflow-hidden rounded-full bg-raised"
              role="meter"
              aria-label={`${style.label} olasılığı`}
              aria-valuenow={Math.round(value * 100)}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              <div className={`h-full rounded-full ${style.bar}`} style={{ width: `${Math.round(value * 100)}%` }} />
            </div>
          </li>
        )
      })}
    </ul>
  )
}

function Scenarios({ outlook }: { outlook: CoinOutlook }) {
  const [view, setView] = useState<'price' | 'news'>('price')
  const scenario = outlook.price_only
  const odds = view === 'price' ? scenario.odds : outlook.with_news
  return (
    <Panel
      title={`Önümüzdeki ${outlook.horizon_days} gün için senaryolar`}
      aside={
        <Hint text="Bu bir kehanet değil. Geçmişte bugüne benzeyen günlerden sonra ne olduğunu sayar. 'Yatay', fiyatın bu coinin olağan haftalık oynamasının yarısından az değişmesi demektir." />
      }
    >
      <div className="space-y-4">
        <Tabs
          tabs={[
            { key: 'price', label: 'Sadece fiyata göre' },
            { key: 'news', label: 'Haberlerle birlikte' },
          ]}
          active={view}
          onChange={setView}
        />
        <OddsBars odds={odds} />
        <p className="text-xs text-ink-2">
          {view === 'price'
            ? `Yatay sayılan aralık: 7 gün sonra fiyatın ±${percent(scenario.band)} içinde kalması.`
            : newsShiftWords(outlook.news.shift)}
        </p>
        <div className="rounded-md bg-raised px-3 py-2.5">
          <div className="text-xs text-ink-2">7 gün sonra fiyat büyük olasılıkla bu aralıkta (10 haftanın 8'i)</div>
          <div className="num mt-1 text-[15px] font-semibold wrap-anywhere">
            {usd(scenario.low)} – {usd(scenario.high)}
          </div>
        </div>
        {view === 'price' ? (
          <ul className="list-disc space-y-1 pl-4 text-xs text-ink-2">
            {scenario.reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-ink-2">
            Haberler oranları en fazla 12 puan oynatabilir ve az haber varsa etkisi daha da küçüktür; tek bir haber
            tabloyu tek başına değiştiremez.
          </p>
        )}
      </div>
    </Panel>
  )
}

function Reliability({ outlook }: { outlook: CoinOutlook }) {
  const { replay, track } = outlook
  const live = track.price
  return (
    <Panel title="Bu tahminler ne kadar güvenilir?" aside={<ShieldQuestion size={16} className="text-ink-3" aria-hidden />}>
      <div className="space-y-3 text-[13px]">
        <div>
          <div className="font-semibold">
            Fiyat aralığı: geçen yıl isabet oranı {percent(replay.range_rate, 0)}
          </div>
          <p className="text-xs text-ink-2">
            Hedef %80. Aralık tahmini bu aracın en güvenilir kısmı: fiyatın ne kadar oynayabileceğini iyi ölçüyor.
          </p>
        </div>
        <div>
          <div className="font-semibold">
            Yön tahmini: {percent(replay.hit_rate, 0)} isabet
          </div>
          <p className="text-xs text-ink-2">
            Hiç analiz yapmadan "en sık olan olur" demek de {percent(replay.baseline_hit_rate, 0)} tutturuyordu.{' '}
            {replayVerdict(replay)}
          </p>
          <p className="mt-1 text-[11px] text-ink-3">
            Son {replay.days} gün, her gün yalnızca o güne kadarki verilerle yeniden hesaplandı.
          </p>
        </div>
        <div className="border-t border-line pt-3">
          <div className="font-semibold">Bu panelin kendi kaydı</div>
          <p className="text-xs text-ink-2">
            {live.resolved
              ? `Kaydedilen ${live.resolved} tahminin ${live.hits} tanesi tuttu.`
              : 'Her gün bir tahmin kaydediliyor; ilk sonuçlar 7 gün sonra burada görünecek.'}
            {live.pending > 0 && ` Sonucu bekleyen: ${live.pending}.`}
          </p>
        </div>
      </div>
    </Panel>
  )
}

function News({ outlook }: { outlook: CoinOutlook }) {
  const { news } = outlook
  const tone =
    news.score > 0.15 ? { label: 'Olumlu', icon: TrendingUp, cls: 'text-up' }
    : news.score < -0.15 ? { label: 'Olumsuz', icon: TrendingDown, cls: 'text-down' }
    : { label: 'Karışık / nötr', icon: Minus, cls: 'text-ink-2' }
  const ToneIcon = tone.icon
  return (
    <Panel
      title="Haberler ne diyor?"
      aside={
        <span className={`flex items-center gap-1 text-xs font-semibold ${tone.cls}`}>
          <ToneIcon size={14} aria-hidden />
          {tone.label}
        </span>
      }
    >
      {!news.available && !news.headlines.length ? (
        <Empty>Haber kaynaklarına şu an ulaşılamıyor; senaryolar yalnızca fiyata dayanıyor.</Empty>
      ) : (
        <div className="space-y-3">
          <p className="text-[13px] leading-relaxed">{news.summary}</p>
          {(news.positives.length > 0 || news.negatives.length > 0) && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {news.positives.length > 0 && (
                <div>
                  <div className="mb-1 text-xs font-semibold text-up">Olumlu</div>
                  <ul className="list-disc space-y-1 pl-4 text-xs text-ink-2">
                    {news.positives.map((text) => <li key={text} className="wrap-anywhere">{text}</li>)}
                  </ul>
                </div>
              )}
              {news.negatives.length > 0 && (
                <div>
                  <div className="mb-1 text-xs font-semibold text-down">Olumsuz</div>
                  <ul className="list-disc space-y-1 pl-4 text-xs text-ink-2">
                    {news.negatives.map((text) => <li key={text} className="wrap-anywhere">{text}</li>)}
                  </ul>
                </div>
              )}
            </div>
          )}
          {news.headlines.length > 0 && (
            <ul className="divide-y divide-line border-t border-line">
              {news.headlines.map((item) => (
                <li key={item.title} className="py-2">
                  {item.link ? (
                    <a
                      href={item.link}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="group flex items-start gap-1.5 text-[13px] hover:text-info"
                    >
                      <span className="min-w-0 flex-1 wrap-anywhere">{item.title}</span>
                      <ExternalLink size={12} className="mt-1 shrink-0 text-ink-3 group-hover:text-info" aria-hidden />
                    </a>
                  ) : (
                    <span className="text-[13px] wrap-anywhere">{item.title}</span>
                  )}
                  <div className="mt-0.5 text-[11px] text-ink-3">
                    {item.source}
                    {item.published_at && ` · ${relativeTime(item.published_at)}`}
                  </div>
                </li>
              ))}
            </ul>
          )}
          <p className="text-[11px] text-ink-3">
            Başlıklar İngilizce kaynaklardan (CoinDesk, Cointelegraph, Decrypt) gelir. Değerlendiren:{' '}
            {news.model || '—'}.
          </p>
        </div>
      )}
    </Panel>
  )
}

/** The user's own trades in this coin: open ones first, then the latest closed. */
export function tradesFor(positions: Position[], symbol: string): { list: Position[]; closedPnl: number; closed: number } {
  const mine = positions.filter((position) => position.symbol.split('/')[0] === symbol)
  const open = mine.filter((position) => position.status === 'open')
  const closed = mine
    .filter((position) => position.status === 'closed')
    .sort((a, b) => (b.closed_at ?? b.opened_at).localeCompare(a.closed_at ?? a.opened_at))
  return {
    list: [...open, ...closed.slice(0, 10)],
    closedPnl: closed.reduce((total, position) => total + Number(position.realized_pnl_usd), 0),
    closed: closed.length,
  }
}

function MyTrades({ symbol, positions }: { symbol: string; positions: Position[] | null }) {
  if (positions === null) return <Loading />
  const { list, closedPnl, closed } = tradesFor(positions, symbol)
  return (
    <Panel
      title={`${symbol} işlemleriniz`}
      aside={
        <Link to="/history" className="text-xs text-info hover:underline">
          Tüm işlemler
        </Link>
      }
    >
      {closed > 0 && (
        <p className="mb-3 text-[13px]">
          Kapanan {closed} işlemin toplam sonucu:{' '}
          <span className={`num font-semibold ${closedPnl > 0 ? 'text-up' : closedPnl < 0 ? 'text-down' : ''}`}>
            {signedUsd(closedPnl)}
          </span>
        </p>
      )}
      <PositionsTable positions={list} empty={`${symbol} için henüz işleminiz yok.`} />
    </Panel>
  )
}

export function CoinsPage({ system, risk }: { system: SystemInfo | null; risk: RiskProfile | null }) {
  const [params, setParams] = useSearchParams()
  const requested = (params.get('coin') ?? 'BTC').toUpperCase()
  const cards = useResource(api.coins)
  // Until the list arrives the address is trusted; the outlook call rejects unknown coins.
  const known = cards.data
    ? cards.data.some((card) => card.symbol === requested)
    : /^[A-Z0-9]{2,10}$/.test(requested)
  const symbol = known ? requested : 'BTC'
  useEffect(() => markCoinsVisited(), [])
  const { environment } = useSession()
  const outlook = useResource(() => api.outlook(symbol), [symbol])
  const keys = useResource(api.exchangeKeys)
  const positions = useResource(api.positions)
  const [opened, setOpened] = useState<string | null>(null)
  const data = outlook.data
  const live = useLivePrices(
    (cards.data ?? []).map((card) => card.symbol),
    system?.real_prices !== false,
  )
  const tick = live.ticks[symbol]
  const nowPrice = tick?.price ?? (data ? Number(data.facts.price) : null)

  return (
    <>
      <PageHeader
        title="Coin İncele"
        description="Bir coin seçin: gerçek fiyatını, önümüzdeki 7 gün için olası senaryoları ve haberlerin ne dediğini sade bir dille görün. İsterseniz bağlı borsa hesabınızda işlem açın."
      />
      <ModeNotice mode={system?.execution_mode} realPrices={system?.real_prices} />

      <div className="space-y-4">
        <CoinPicker
          cards={cards.data}
          live={live.ticks}
          selected={symbol}
          onSelect={(next) => setParams({ coin: next }, { replace: true })}
        />

        {outlook.loading && !data && <Loading />}
        <ErrorNote message={outlook.error} />

        {data && data.symbol === symbol && (
          <>
            <Panel
              title={`${data.name} şu an`}
              aside={
                live.status === 'off' ? (
                  <Gauge size={16} className="text-ink-3" aria-hidden />
                ) : (
                  <LiveBadge status={live.status} at={tick?.at ?? null} />
                )
              }
            >
              <div className="flex flex-wrap items-end gap-x-6 gap-y-2">
                <div>
                  <div className="eyebrow">Fiyat</div>
                  <FlashOnChange value={nowPrice} className="display mt-1.5 block text-[52px] leading-none">
                    ${price(nowPrice)}
                  </FlashOnChange>
                </div>
                {(
                  [
                    ['24 saat', tick?.change24h ?? data.facts.change_24h],
                    ['7 gün', data.facts.change_7d],
                    ['30 gün', data.facts.change_30d],
                  ] as const
                ).map(([label, value]) => (
                  <div key={label}>
                    <div className="eyebrow">{label}</div>
                    <div
                      className={`num mt-1.5 text-[17px] font-medium ${
                        value === null ? 'text-ink-3' : value >= 0 ? 'text-up' : 'text-down'
                      }`}
                    >
                      {value === null ? '—' : `${value >= 0 ? '+' : '−'}${percent(Math.abs(value))}`}
                    </div>
                  </div>
                ))}
              </div>
              <p className="mt-3 text-[13px] leading-relaxed text-ink-2">{plainStory(data)}</p>
              <p className="mt-2 text-[11px] text-ink-3">
                {tick
                  ? `Fiyat: Binance canlı akışı · senaryolar ${relativeTime(data.generated_at)} hesaplandı`
                  : `Kaynak: ${data.source} · güncellendi ${relativeTime(data.generated_at)}`}
              </p>
            </Panel>

            <Panel title="Fiyat grafiği">
              <Suspense fallback={<Loading />}>
                <PriceChart key={symbol} symbol={symbol} live={tick ?? null} />
              </Suspense>
            </Panel>

            <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
              <Scenarios outlook={data} />
              <Reliability outlook={data} />
            </div>

            <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
              <DcaPanel symbol={symbol} />
              <AlertsPanel symbol={symbol} current={nowPrice} />
            </div>

            <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
              <News outlook={data} />
              <div className="space-y-2">
                {data.tradable ? (
                  <ManualTrade
                    title={tradeTitle(symbol, system?.execution_mode, environment)}
                    symbol={symbol}
                    risk={risk}
                    hasKey={Boolean(keys.data?.length)}
                    keyId={keys.data?.find((key) => key.is_active)?.id ?? keys.data?.[0]?.id ?? null}
                    markPrice={nowPrice}
                    onOpened={(position) => {
                      setOpened(position.id)
                      void positions.reload()
                    }}
                  />
                ) : (
                  <Empty>Bu coin şu an işlem için açık değil.</Empty>
                )}
                {system?.execution_mode === 'mock' && (
                  <p className="text-[11px] text-ink-3">Para sahte, fiyat gerçek: işlem gerçek piyasa fiyatından açılır.</p>
                )}
                {opened && (
                  <Link to={`/trade?symbol=${symbol}`} className="inline-flex items-center gap-1 text-xs font-semibold text-info hover:underline">
                    Açılan işlemi grafikte izle
                    <ArrowRight size={12} aria-hidden />
                  </Link>
                )}
              </div>
            </div>

            <MyTrades symbol={symbol} positions={positions.data} />

            <p className="flex items-start gap-2 rounded-md border border-line px-3 py-2 text-[11px] text-ink-3">
              <Newspaper size={13} className="mt-0.5 shrink-0" aria-hidden />
              Bu sayfa yatırım tavsiyesi değildir. Kripto fiyatları çok oynaktır; senaryolar geçmişe dayanır ve geleceği
              garanti etmez. Kaybetmeyi göze alamayacağınız parayla işlem yapmayın.
            </p>
          </>
        )}
      </div>
    </>
  )
}
