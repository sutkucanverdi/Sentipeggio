import { ArrowDownRight, ArrowUpRight, CandlestickChart, ShieldCheck } from 'lucide-react'
import { lazy, Suspense, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ClosePositionButton, closedMessage, LivePnl } from '../components/ClosePosition'
import {
  Button,
  DirectionBadge,
  Empty,
  ErrorNote,
  Hint,
  Loading,
  ModeNotice,
  PageHeader,
  Panel,
} from '../components/ui'
import { api, type Position, type RiskProfile, type SystemInfo } from '../lib/api'
import { dateTime, explain, GLOSSARY, price } from '../lib/format'
import { useAction, useLiveMarks, useResource } from '../lib/hooks'
import { useLivePrices } from '../lib/livePrices'
import { LiveBadge } from '../components/LivePrice'

// The chart library is heavy; it loads with this page only.
const PriceChart = lazy(() => import('../components/PriceChart'))

const pct = (ratio: string | null | undefined) =>
  ratio === null || ratio === undefined
    ? '—'
    : `%${String(Number((Number(ratio) * 100).toFixed(2))).replace('.', ',')}`

const tokenOf = (position: Position): string => position.symbol.split('/')[0] ?? position.symbol

function newRequestId(): string {
  try {
    return crypto.randomUUID()
  } catch {
    return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
  }
}

export function ManualTrade({
  symbol,
  risk,
  hasKey,
  onOpened,
  title = 'Elle işlem aç',
}: {
  symbol: string
  risk: RiskProfile | null
  hasKey: boolean
  onOpened: (position: Position) => void
  title?: string
}) {
  const [direction, setDirection] = useState<'long' | 'short'>('long')
  const [leverage, setLeverage] = useState(1)
  const [requestId, setRequestId] = useState<string | null>(null)
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null)
  const { busy, error, run } = useAction()

  if (!risk) return <Loading />
  const maxLeverage = risk.max_leverage
  const blocked = risk.kill_switch_active
  const side = direction === 'long' ? 'yükseliş (long)' : 'düşüş (short)'

  const submit = async () => {
    if (!requestId) return
    const result = await run(() =>
      api.manualTrade({
        symbol,
        direction,
        leverage: Math.min(leverage, maxLeverage),
        request_id: requestId,
      }),
    )
    setRequestId(null)
    if (!result) return
    if (result.position) {
      setMessage({ ok: true, text: `İşlem açıldı: ${symbol} giriş ${price(result.position.entry_price)}.` })
      onOpened(result.position)
    } else {
      setMessage({ ok: false, text: explain(result.reason, `İşlem açılmadı (${result.reason}).`) })
    }
  }

  return (
    <Panel title={title}>
      <div className="space-y-3">
        <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="İşlem yönü">
          {(['long', 'short'] as const).map((key) => {
            const selected = direction === key
            const Icon = key === 'long' ? ArrowUpRight : ArrowDownRight
            const tone = key === 'long' ? 'border-up bg-up/10 text-up' : 'border-down bg-down/10 text-down'
            return (
              <button
                key={key}
                type="button"
                role="radio"
                aria-checked={selected}
                onClick={() => {
                  setDirection(key)
                  setRequestId(null)
                }}
                className={`rounded-md border px-3 py-2 text-left transition-colors ${
                  selected ? tone : 'border-line text-ink-2 hover:border-ink-3/50 hover:text-ink'
                }`}
              >
                <span className="flex items-center gap-1.5 text-[13px] font-bold">
                  <Icon size={15} aria-hidden />
                  {key === 'long' ? 'Yükseliş (long)' : 'Düşüş (short)'}
                </span>
                <span className="mt-0.5 block text-[11px] font-normal text-ink-2">
                  {key === 'long' ? 'Fiyat artarsa kazanırsınız' : 'Fiyat düşerse kazanırsınız'}
                </span>
              </button>
            )
          })}
        </div>

        <label className="block">
          <span className="mb-1 flex items-center gap-1 text-xs text-ink-2">
            Kaldıraç
            <Hint text="Kaldıraç kazancı da kaybı da büyütür. 1x en güvenlisi. Üst sınır risk ayarlarınızdan gelir." />
          </span>
          <span className="flex flex-wrap gap-1.5">
            {Array.from({ length: maxLeverage }, (_, index) => index + 1).map((value) => (
              <button
                key={value}
                type="button"
                aria-pressed={leverage === value}
                onClick={() => {
                  setLeverage(value)
                  setRequestId(null)
                }}
                className={`num rounded-full border px-3.5 py-1 text-[12px] font-medium transition-colors ${
                  leverage === value ? 'border-ivory bg-ivory text-[#0b0b0c]' : 'border-line text-ink-2'
                }`}
              >
                {value}x
              </button>
            ))}
          </span>
        </label>

        <p className="flex items-start gap-1.5 rounded-md bg-raised px-3 py-2 text-xs leading-relaxed text-ink-2">
          <ShieldCheck size={14} className="mt-0.5 shrink-0 text-up" aria-hidden />
          <span>
            {symbol} için {side} işlemi, sermayenin en fazla {pct(risk.max_capital_per_trade)} kadarı
            ve {Math.min(leverage, maxLeverage)}x kaldıraçla açılır. Zarar {pct(risk.stop_loss_pct)} olunca
            otomatik çıkış; kâr {pct(risk.tp1_pct)} ve {pct(risk.tp2_pct)} olunca satış. Miktarı bot
            hesaplar. Bu kurallar Bot Ayarları → Risk sekmesinden gelir.
          </span>
        </p>

        {blocked ? (
          <p className="text-xs font-semibold text-down">
            Acil durum anahtarı açık; yeni işlem açılamaz.{' '}
            <Link to="/bot" className="underline">
              Bot Ayarları
            </Link>
          </p>
        ) : !hasKey ? (
          <p className="text-xs text-warn">
            İşlem açmak için önce bir borsa hesabı bağlayın.{' '}
            <Link to="/bot?tab=keys" className="underline">
              Borsa bağla
            </Link>
          </p>
        ) : requestId ? (
          <div className="flex flex-wrap items-center gap-2 rounded-md border border-warn/40 p-2">
            <span className="text-xs text-ink">
              {symbol} · {direction === 'long' ? 'LONG' : 'SHORT'} · {Math.min(leverage, maxLeverage)}x.
              Onaylıyor musunuz?
            </span>
            <span className="ml-auto flex gap-2">
              <Button onClick={() => setRequestId(null)}>Vazgeç</Button>
              <Button tone="primary" busy={busy} onClick={() => void submit()}>
                Evet, işlemi aç
              </Button>
            </span>
          </div>
        ) : (
          <Button
            tone="primary"
            className="w-full"
            onClick={() => {
              setMessage(null)
              setRequestId(newRequestId())
            }}
          >
            {symbol} için {direction === 'long' ? 'long' : 'short'} aç
          </Button>
        )}

        {message && (
          <p className={`text-xs font-semibold ${message.ok ? 'text-up' : 'text-down'}`}>{message.text}</p>
        )}
        <ErrorNote message={error} />
      </div>
    </Panel>
  )
}

export function TradePage({ system, risk }: { system: SystemInfo | null; risk: RiskProfile | null }) {
  const tokens = useResource(api.tokens)
  const positions = useResource(api.positions)
  const keys = useResource(api.exchangeKeys)
  const [params, setParams] = useSearchParams()
  const [closedNote, setClosedNote] = useState<{ text: string; good: boolean } | null>(null)
  const [historyVersion, setHistoryVersion] = useState(0)

  const tradable = useMemo(() => (tokens.data ?? []).filter((token) => token.cex_symbol), [tokens.data])
  const open = (positions.data ?? []).filter((position) => position.status === 'open')
  const marks = useLiveMarks(open.length > 0)
  const requested = params.get('symbol')
  const symbol =
    (requested && tradable.some((token) => token.symbol === requested) && requested) ||
    (open[0] && tokenOf(open[0])) ||
    tradable[0]?.symbol ||
    null
  const market = tradable.find((token) => token.symbol === symbol)?.cex_symbol ?? null
  const fills = useResource(
    () => (market ? api.ordersFor(market) : Promise.resolve([])),
    [market, historyVersion],
  )
  const charted = open.find((position) => tokenOf(position) === symbol) ?? null
  const live = useLivePrices(symbol ? [symbol] : [], system?.real_prices !== false)
  const tick = symbol ? live.ticks[symbol] ?? null : null
  const choose = (next: string) => setParams({ symbol: next }, { replace: true })
  const changed = () => {
    void positions.reload()
    setHistoryVersion((value) => value + 1)
  }

  return (
    <>
      <PageHeader
        title="İşlem"
        description="Bir token seçin, grafiğini izleyin, isterseniz elle işlem açın. Açık işlemlerinizin giriş, zarar durdur ve kâr al seviyeleri grafikte çizgi olarak görünür."
      />
      <ModeNotice mode={system?.execution_mode} realPrices={system?.real_prices} />
      <ErrorNote message={tokens.error ?? positions.error} />
      {tokens.loading && <Loading />}
      {!tokens.loading && !tradable.length && <Empty>İşlem yapılabilen token yok.</Empty>}

      {symbol && (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Token seçimi">
            {tradable.map((token) => {
              const hasOpen = open.some((position) => tokenOf(position) === token.symbol)
              return (
                <button
                  key={token.symbol}
                  type="button"
                  aria-pressed={symbol === token.symbol}
                  onClick={() => choose(token.symbol)}
                  className={`num inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[12px] font-medium transition-colors ${
                    symbol === token.symbol
                      ? 'border-ivory bg-ivory text-[#0b0b0c]'
                      : 'border-line text-ink-2 hover:border-ink-3/50 hover:text-ink'
                  }`}
                >
                  {token.symbol}
                  {hasOpen && <span className="size-1.5 rounded-full bg-up" aria-label="açık işlem var" />}
                </button>
              )
            })}
          </div>

          <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
            <Panel
              title="Fiyat grafiği"
              aside={
                live.status === 'off' ? (
                  <CandlestickChart size={15} className="text-ink-3" aria-hidden />
                ) : (
                  <LiveBadge status={live.status} at={tick?.at ?? null} />
                )
              }
            >
              <Suspense fallback={<Loading />}>
                <PriceChart key={symbol} symbol={symbol} position={charted} fills={fills.data ?? []} live={tick} />
              </Suspense>
            </Panel>
            <ManualTrade
              symbol={symbol}
              risk={risk}
              hasKey={Boolean(keys.data?.length)}
              onOpened={changed}
            />
          </div>

          <Panel title="Açık işlemlerim">
            {closedNote && (
              <p
                className={`mb-2 text-xs font-semibold ${closedNote.good ? 'text-up' : 'text-down'}`}
                role="status"
              >
                {closedNote.text}
              </p>
            )}
            {!positions.loading && !open.length && <Empty>Açık işlem yok.</Empty>}
            <ul className="divide-y divide-line">
              {open.map((position) => (
                <li key={position.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-2.5">
                  <span className="flex items-center gap-2">
                    <DirectionBadge direction={position.direction} />
                    <span className="num text-[13px] font-semibold">{tokenOf(position)}</span>
                    <span className="num text-xs text-ink-3">{position.leverage}x</span>
                  </span>
                  <span className="num flex flex-wrap gap-x-3 text-xs text-ink-2">
                    <span>giriş {price(position.entry_price)}</span>
                    <span>
                      zarar durdur {price(position.stop_price)} <Hint text={GLOSSARY.stop} />
                    </span>
                    {position.tp1_price && (
                      <span>
                        kâr al {price(position.tp1_price)}
                        {position.tp2_price ? ` / ${price(position.tp2_price)}` : ''}
                      </span>
                    )}
                  </span>
                  <LivePnl mark={marks[position.id]} />
                  <span className="text-[11px] text-ink-3">
                    {position.signal_id ? 'Sinyalden' : 'Elle açıldı'} · {dateTime(position.opened_at)}
                    {Number(position.remaining_amount) < Number(position.amount) &&
                      ` · %${Math.round((Number(position.remaining_amount) / Number(position.amount)) * 100)} kaldı`}
                  </span>
                  <span className="ml-auto flex items-center gap-2">
                    {tokenOf(position) !== symbol && (
                      <Button className="px-2 py-1 text-xs" onClick={() => choose(tokenOf(position))}>
                        Grafikte göster
                      </Button>
                    )}
                    <ClosePositionButton
                      position={position}
                      onClosed={(closed, fraction) => {
                        setClosedNote({
                          text: closedMessage(closed, fraction),
                          good: Number(closed.realized_pnl_usd) >= 0,
                        })
                        changed()
                      }}
                    />
                  </span>
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      )}
    </>
  )
}
