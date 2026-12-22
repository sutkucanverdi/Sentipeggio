import { Check } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { BotActivityPanel } from '../components/BotActivity'
import { ClosePositionButton, closedMessage, LivePnl } from '../components/ClosePosition'
import {
  DirectionBadge,
  Empty,
  ErrorNote,
  Hint,
  ImpactBadge,
  Loading,
  ModeNotice,
  NewsDirectionBadge,
  Panel,
  StatusLabel,
  Toggle,
} from '../components/ui'
import { PriceStory } from '../components/PriceStory'
import { VenuePositions } from '../components/VenuePositions'
import {
  api,
  type ExchangeAccount,
  type NewsItem,
  type PnlSummary,
  type Position,
  type RiskProfile,
  type SystemInfo,
} from '../lib/api'
import { setupSteps } from '../lib/firstSteps'
import { GLOSSARY, percent, plainSummary, price, relativeTime, signedUsd, usd } from '../lib/format'
import { useAction, useLiveMarks, useResource } from '../lib/hooks'
import { newsTime, safeUrl } from '../lib/news'
import { greeting } from '../lib/scene'
import { useSession } from '../lib/session'

const more = 'text-[12px] text-info hover:underline'

function BotRow({
  title,
  text,
  checked,
  disabled,
  onChange,
}: {
  title: string
  text: string
  checked: boolean
  disabled: boolean
  onChange: (value: boolean) => void
}) {
  return (
    <div className="flex items-start justify-between gap-4 py-2.5 first:pt-0 last:pb-0">
      <div className="min-w-0">
        <div className="text-[13px] font-medium">
          {title} <span className={`font-normal ${checked ? 'text-up' : 'text-ink-3'}`}>{checked ? 'açık' : 'kapalı'}</span>
        </div>
        <p className="text-[12px] text-ink-2">{text}</p>
      </div>
      <Toggle label={title} checked={checked} disabled={disabled} onChange={onChange} />
    </div>
  )
}

/** The two bots are separate switches on the server, so both are shown side by side. */
function Bots({
  risk,
  hasKey,
  onRiskChange,
}: {
  risk: RiskProfile
  hasKey: boolean
  onRiskChange: (profile: RiskProfile) => void
}) {
  const { bot, setBot } = useSession()
  const { busy, error, run } = useAction()
  const stopped = risk.kill_switch_active

  const toggleEvents = async (next: boolean) => {
    const { kill_switch_active: _active, kill_switch_at: _at, ...rest } = risk
    const saved = await run(() => api.saveRisk({ ...rest, auto_trade_enabled: next }))
    if (saved) onRiskChange(saved)
  }
  const toggleNews = async (next: boolean) => {
    if (!bot) return
    const saved = await run(() =>
      api.saveBotSettings({
        news_trading_enabled: next,
        min_news_impact: bot.min_news_impact,
        approval_mode: bot.approval_mode,
        approval_above_margin_usd: Number(bot.approval_above_margin_usd),
        approval_above_leverage: bot.approval_above_leverage,
      }),
    )
    if (saved) setBot(saved)
  }

  return (
    <Panel
      title="Botlar"
      aside={
        <Link to="/autopilot" className={more}>
          Ayrıntılar
        </Link>
      }
    >
      <div className="divide-y divide-line">
        <BotRow
          title="Haber botu"
          text={
            bot?.approval_mode === 'auto'
              ? 'Güçlü haberlerde kendisi işlem açar.'
              : bot?.approval_mode === 'always'
                ? 'Güçlü haberlerde işlemi önce size sorar.'
                : 'Sınırınızı aşan işlemleri size sorar.'
          }
          checked={Boolean(bot?.news_trading_enabled) && !stopped}
          disabled={busy || stopped || !bot || (!hasKey && !bot.news_trading_enabled)}
          onChange={(value) => void toggleNews(value)}
        />
        <BotRow
          title="Olay botu"
          text="Kilit açılımı, DAO kararı ve büyük transferlerde, fiyat onayından sonra işlem açar."
          checked={risk.auto_trade_enabled && !stopped}
          disabled={busy || stopped || (!hasKey && !risk.auto_trade_enabled)}
          onChange={(value) => void toggleEvents(value)}
        />
      </div>
      {error && (
        <div className="mt-3">
          <ErrorNote message={error} />
        </div>
      )}
    </Panel>
  )
}

function Setup({ hasKey, positions }: { hasKey: boolean; positions: number }) {
  const { bot } = useSession()
  const steps = setupSteps({ hasKey, botOn: Boolean(bot?.news_trading_enabled), positions })
  const next = steps.findIndex((step) => !step.done)
  if (next < 0) return null
  return (
    <Panel title="Kurulum" aside={<span className="num text-[12px] text-ink-3">{`${steps.filter((step) => step.done).length}/${steps.length}`}</span>}>
      <ol className="space-y-3.5">
        {steps.map((step, index) => (
          <li key={step.title} className="flex gap-3 text-[13px]">
            <span className="num w-4 shrink-0 text-ink-3">
              {step.done ? <Check size={15} className="mt-0.5 text-up" aria-label="Tamamlandı" /> : `${index + 1}.`}
            </span>
            {step.done ? (
              <span className="text-ink-3">{step.title}</span>
            ) : (
              <span className="min-w-0 flex-1">
                <span className="block font-medium">{step.title}</span>
                <span className="block text-[12.5px] leading-relaxed text-ink-2">{step.text}</span>
                <Link
                  to={step.to}
                  className={
                    index === next
                      ? 'mt-2 flex items-center justify-center rounded-md bg-info px-4 py-2 font-semibold text-[#101214] hover:bg-info/85'
                      : 'mt-0.5 inline-block text-[12.5px] text-info hover:underline'
                  }
                >
                  {step.action}
                </Link>
              </span>
            )}
          </li>
        ))}
      </ol>
    </Panel>
  )
}

function OpenPosition({
  position,
  mark,
  onClosed,
}: {
  position: Position
  mark: ReturnType<typeof useLiveMarks>[string] | undefined
  onClosed: (closed: Position, fraction: number) => void
}) {
  return (
    <li className="py-3 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <DirectionBadge direction={position.direction} />
        <Link to={`/trade?symbol=${position.symbol.split('/')[0]}`} className="text-[14px] font-semibold hover:underline">
          {position.symbol.split('/')[0]}
        </Link>
        <span className="num text-[12px] text-ink-3">{position.leverage}x</span>
        <LivePnl mark={mark} />
        <span className="ml-auto">
          <ClosePositionButton position={position} onClosed={onClosed} />
        </span>
      </div>
      <div className="num mt-1.5 flex flex-wrap gap-x-4 text-[12px] text-ink-2">
        <span>Giriş {price(position.entry_price)}</span>
        <span>
          Zarar durdur {price(position.stop_price)} <Hint text={GLOSSARY.stop} />
        </span>
        {position.tp1_price && (
          <span>
            Kâr al {price(position.tp1_price)}
            {position.tp2_price ? ` / ${price(position.tp2_price)}` : ''} <Hint text={GLOSSARY.takeProfit} />
          </span>
        )}
      </div>
    </li>
  )
}

const TODAY = new Intl.DateTimeFormat('tr-TR', { day: 'numeric', month: 'long', weekday: 'long' })

const signTone = (value: number) => (value > 0 ? 'text-up' : value < 0 ? 'text-down' : '')

/** The money, first. */
function Account({
  account,
  loading,
  pnl,
}: {
  account: ExchangeAccount | null
  loading: boolean
  pnl: PnlSummary | null
}) {
  const floating = account?.positions.reduce((sum, item) => sum + Number(item.unrealized_pnl ?? 0), 0) ?? 0
  const realized = Number(pnl?.total_realized_usd ?? 0)
  const rows = [
    {
      label: 'Açık kâr/zarar',
      value: account ? signedUsd(floating) : '—',
      tone: account ? signTone(floating) : '',
      note: account ? `${account.positions.length} pozisyon` : '',
    },
    {
      label: 'Gerçekleşen',
      value: pnl ? signedUsd(realized) : '—',
      tone: signTone(realized),
      note: 'ücretler düşülmüş',
    },
    {
      label: 'Başarı oranı',
      value: pnl?.closed_trades ? percent(pnl.win_rate, 0) : '—',
      tone: '',
      note: pnl ? `${pnl.closed_trades} kapanan işlem` : '',
    },
  ]
  return (
    <Panel
      title="Hesabınız"
      aside={
        <Link to="/history" className={more}>
          İşlemlerim
        </Link>
      }
    >
      <div className="text-[12px] text-ink-3">Bakiye</div>
      <div className="num text-[30px] font-semibold leading-tight tracking-[-0.02em] text-ivory">
        {account ? usd(account.equity_usdt) : loading ? '…' : '—'}
      </div>
      {account && <div className="num text-[12px] text-ink-3">{usd(account.available_usdt)} kullanılabilir</div>}
      <dl className="mt-3 divide-y divide-line border-t border-line">
        {rows.map((row) => (
          <div key={row.label} className="flex items-baseline justify-between gap-3 py-2 last:pb-0">
            <dt className="text-[12.5px] text-ink-2">
              {row.label} <span className="text-[11.5px] text-ink-3">{row.note}</span>
            </dt>
            <dd className={`num text-[13.5px] font-medium ${row.tone}`}>{row.value}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  )
}

const DAY_MS = 24 * 60 * 60 * 1000

/** The day's strongest headlines the model has read, strongest first; the newest wins a tie. */
export function strongest(items: NewsItem[], now: number, count = 6): NewsItem[] {
  return items
    .filter((item) => item.read_by_ai && item.impact !== null && now - Date.parse(newsTime(item)) < DAY_MS)
    .sort((a, b) => (b.impact ?? 0) - (a.impact ?? 0) || newsTime(b).localeCompare(newsTime(a)))
    .slice(0, count)
}

function TopNews() {
  const news = useResource(() => api.news({ limit: 100, min_impact: 40 }))
  const items = strongest(news.data ?? [], Date.now())
  return (
    <Panel
      title="Günün en etkili haberleri"
      aside={
        <Link to="/news" className={more}>
          Tüm haberler
        </Link>
      }
    >
      {news.loading && !news.data && <Loading />}
      <ErrorNote message={news.error} />
      {news.data && !items.length && <Empty>Son 24 saatte orta ya da yüksek etkili haber yok.</Empty>}
      <ul className="divide-y divide-line">
        {items.map((item) => {
          const link = safeUrl(item.url)
          return (
            <li key={item.id} className="py-2.5 first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-ink-3">
                {item.main_coin && <span className="font-semibold text-ink">{item.main_coin}</span>}
                <span className="num">{relativeTime(newsTime(item))}</span>
                <span className="ml-auto flex items-center gap-3">
                  <ImpactBadge impact={item.impact} />
                  <NewsDirectionBadge direction={item.direction} />
                </span>
              </div>
              <p className="mt-0.5 text-[13.5px] leading-snug wrap-anywhere">
                {link ? (
                  <a href={link} target="_blank" rel="noopener noreferrer" className="hover:text-info hover:underline">
                    {item.summary_tr || item.title}
                    <span className="sr-only"> (yeni sekmede açılır)</span>
                  </a>
                ) : (
                  item.summary_tr || item.title
                )}
              </p>
            </li>
          )
        })}
      </ul>
    </Panel>
  )
}

export function HomePage({
  system,
  risk,
  onRiskChange,
}: {
  system: SystemInfo | null
  risk: RiskProfile | null
  onRiskChange: (profile: RiskProfile) => void
}) {
  const { environment } = useSession()
  const pnl = useResource(api.pnl)
  const positions = useResource(api.positions)
  const signals = useResource(() => api.signals(5))
  const keys = useResource(api.exchangeKeys)
  const key = keys.data?.find((item) => item.is_active) ?? null
  const account = useResource(() => (key ? api.exchangeAccount(key.id) : Promise.resolve(null)), [key?.id])

  const open = positions.data?.filter((position) => position.status === 'open') ?? []
  const marks = useLiveMarks(open.length > 0)
  const [closedNote, setClosedNote] = useState<string | null>(null)
  const now = new Date()

  return (
    <>
      <header className="mb-5">
        <h1 className="display text-[38px] leading-none text-ivory md:text-[44px]">{greeting(now.getHours())}</h1>
        <p className="mt-2 text-[13px] text-ink-2">{TODAY.format(now)}</p>
      </header>
      {/* Without an account the setup list below says the same, with a button. */}
      {environment !== 'none' && <ModeNotice mode={system?.execution_mode} realPrices={system?.real_prices} />}

      <div className="space-y-4">
        <ErrorNote message={keys.error ?? account.error} />
        {key && account.data && (
          <VenuePositions keyId={key.id} positions={account.data.positions} onChanged={() => void account.reload()} />
        )}

        <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
          <div className="min-w-0 space-y-4">
            <PriceStory realPrices={system !== null && system.real_prices !== false} />
            <ErrorNote message={positions.error} />
            {closedNote && (
              <p className="text-[13px]" role="status">
                {closedNote}
              </p>
            )}
            {open.length > 0 && (
              <Panel
                title={`Açık işlemler (${open.length})`}
                aside={
                  <Link to="/history" className={more}>
                    Tüm işlemler
                  </Link>
                }
              >
                <ul className="divide-y divide-line">
                  {open.map((position) => (
                    <OpenPosition
                      key={position.id}
                      position={position}
                      mark={marks[position.id]}
                      onClosed={(closed, fraction) => {
                        setClosedNote(closedMessage(closed, fraction))
                        void positions.reload()
                        void pnl.reload()
                        void account.reload()
                      }}
                    />
                  ))}
                </ul>
              </Panel>
            )}
            <TopNews />
          </div>

          <div className="min-w-0 space-y-4">
            {key && <Account account={account.data} loading={account.loading} pnl={pnl.data} />}
            {keys.data && positions.data && <Setup hasKey={Boolean(key)} positions={positions.data.length} />}
            {risk ? <Bots risk={risk} hasKey={Boolean(key)} onRiskChange={onRiskChange} /> : <Loading />}
            <BotActivityPanel />
            {Boolean(signals.data?.length) && (
              <Panel
                title="Son olay sinyalleri"
                aside={
                  <Link to="/signals" className={more}>
                    Tümü
                  </Link>
                }
              >
                <ul className="divide-y divide-line">
                  {signals.data?.slice(0, 4).map((signal) => (
                    <li key={signal.id} className="py-2 first:pt-0 last:pb-0">
                      <div className="flex items-center gap-2 text-[12px]">
                        <span className="text-[13px] font-semibold">{signal.token_symbol}</span>
                        <span className="text-ink-3">{relativeTime(signal.created_at)}</span>
                        <span className="ml-auto">
                          <StatusLabel status={signal.status} direction={signal.direction} />
                        </span>
                      </div>
                      <p className="mt-0.5 text-[12px] text-ink-2">{plainSummary(signal)}</p>
                    </li>
                  ))}
                </ul>
              </Panel>
            )}
          </div>
        </div>
      </div>
    </>
  )
}
