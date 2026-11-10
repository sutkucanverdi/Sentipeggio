import { Bot, FlaskConical, Globe, Radio, RefreshCw, Zap } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import {
  Button,
  DirectionBadge,
  Empty,
  ErrorNote,
  Loading,
  Meter,
  PageHeader,
  Panel,
  RiskBadge,
  Stat,
  StatusLabel,
  inputClass,
} from '../components/ui'
import { api, streamSignals, type Signal, type SignalStatus, type SystemInfo } from '../lib/api'
import { eventLabel, explain, percent, price, relativeTime } from '../lib/format'
import { useAction, useResource } from '../lib/hooks'

const FILTERS: { key: SignalStatus | 'all'; label: string }[] = [
  { key: 'all', label: 'Tümü' },
  { key: 'awaiting_confirmation', label: 'Teyit bekleyen' },
  { key: 'executed', label: 'Emir açılan' },
  { key: 'rejected', label: 'Reddedilen' },
]

const REQUIRED_MOVE = 0.02

function SentimentBar({ value }: { value: number }) {
  const left = value < 0 ? 50 + value / 2 : 50
  const width = Math.abs(value) / 2
  return (
    <div className="flex items-center gap-2">
      <div
        className="relative h-1.5 w-24 rounded-full bg-raised"
        role="meter"
        aria-label="AI duygu skoru"
        aria-valuenow={value}
        aria-valuemin={-100}
        aria-valuemax={100}
      >
        <div className="absolute inset-y-0 left-1/2 w-px bg-ink-3" />
        <div
          className={`absolute inset-y-0 rounded-full ${value < 0 ? 'bg-down' : 'bg-up'}`}
          style={{ left: `${left}%`, width: `${width}%` }}
        />
      </div>
      <span className="num text-xs text-ink">
        {value > 0 ? '+' : ''}
        {value}
      </span>
    </div>
  )
}

function Confirmation({ signal }: { signal: Signal }) {
  const move = signal.price_move === null ? 0 : Number(signal.price_move)
  const progress = (Math.max(0, move) / REQUIRED_MOVE) * 100
  const done = move >= REQUIRED_MOVE
  return (
    <div>
      <div className="mb-1 flex justify-between gap-2 text-[11px] text-ink-2">
        <span>Piyasa teyidi</span>
        <span className="num text-ink">
          {percent(move)} / %2,0
        </span>
      </div>
      <Meter value={progress} tone={done ? 'up' : 'warn'} label="Yüzde iki piyasa teyidi ilerlemesi" />
    </div>
  )
}

function SignalCard({
  signal,
  demo,
  onUpdated,
}: {
  signal: Signal
  demo: boolean
  onUpdated: (signal: Signal) => void
}) {
  const { busy, error, run } = useAction()
  const tradable = signal.direction !== 'neutral'
  const usesOfflineModel = signal.payload.llm_model === 'offline-heuristic'

  const move = async (body: { move_pct?: string; with_signal?: boolean }) => {
    const updated = await run(() => api.demoMove(signal.id, body))
    if (updated) onUpdated(updated)
  }

  return (
    <article className="arrive rounded-lg border border-line bg-panel p-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <DirectionBadge direction={signal.direction} />
        <span className="num text-[13px] font-semibold">{signal.token_symbol}</span>
        <span className="text-xs text-ink-2">{eventLabel[signal.event_type] ?? signal.event_type}</span>
        <span className="text-xs text-ink-3">{relativeTime(signal.created_at)}</span>
        <span className="ml-auto">
          <StatusLabel status={signal.status} />
        </span>
      </div>

      <h3 className="mt-2 text-[14px] font-semibold leading-snug">{signal.title}</h3>

      {signal.llm_summary && (
        <p className="mt-1.5 flex items-start gap-1.5 text-[13px] text-ink-2">
          <Bot size={14} className="mt-0.5 shrink-0" aria-hidden />
          <span>{usesOfflineModel ? 'Çevrimdışı kural analizi; LLM kullanılmadı.' : signal.llm_summary}</span>
        </p>
      )}

      {tradable && (
        <div className="mt-3 grid grid-cols-1 items-end gap-x-6 gap-y-3 sm:grid-cols-[auto_auto_minmax(0,1fr)]">
          <div>
            <div className="mb-1 text-[11px] text-ink-2">AI duygu skoru</div>
            {signal.llm_sentiment === null ? (
              <span className="text-xs text-ink-3">Bekleniyor</span>
            ) : (
              <SentimentBar value={signal.llm_sentiment} />
            )}
          </div>
          <div>
            <div className="mb-1 text-[11px] text-ink-2">Bileşik skor</div>
            <span className="num text-[13px] font-semibold">{signal.composite_score}</span>
            <span className="num text-xs text-ink-3"> / 100</span>
          </div>
          <Confirmation signal={signal} />
        </div>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-ink-3">
        {signal.llm_risk_level && <RiskBadge level={signal.llm_risk_level} />}
        {signal.last_price && tradable && (
          <span className="num">
            Fiyat {price(signal.baseline_price)} → {price(signal.last_price)}
          </span>
        )}
        {signal.rejection_reason && (
          <span className="text-down">{explain(signal.rejection_reason, signal.rejection_reason)}</span>
        )}
        {demo && signal.status === 'awaiting_confirmation' && (
          <span className="ml-auto flex flex-wrap gap-2">
            <Button busy={busy} onClick={() => move({ move_pct: '0.01' })}>
              %1 hareket
            </Button>
            <Button busy={busy} onClick={() => move({ with_signal: false, move_pct: '0.03' })}>
              Ters yönde %3
            </Button>
            <Button tone="primary" busy={busy} onClick={() => move({ move_pct: '0.025' })}>
              <Zap size={14} aria-hidden />
              %2,5 teyit
            </Button>
          </span>
        )}
      </div>
      {error && (
        <div className="mt-2">
          <ErrorNote message={error} />
        </div>
      )}
    </article>
  )
}

const REQUIRED_TESTNET_MOVE = 0.02

function TestnetPanel({ onCreated }: { onCreated: (signal: Signal) => void }) {
  const [hours, setHours] = useState(24)
  const moves = useResource(() => api.testnetMoves(hours), [hours])
  const { busy, error, run } = useAction()

  const replay = async (scenario: string, symbol: string) => {
    const created = await run(() => api.testnetReplay(scenario, symbol, hours))
    if (created) onCreated(created)
  }

  return (
    <Panel
      title="Testnet senaryo tekrarı"
      aside={<Globe size={15} className="text-info" aria-label="Gerçek OKX demo verisi" />}
    >
      <p className="mb-3 text-xs text-ink-2">
        Olay seçtiğiniz süre önce olmuş sayılır. O andan bu yana OKX'teki gerçek fiyat sinyal
        yönünde en az %2 hareket ettiyse teyit oluşur ve OKX demo hesabınızda emir açılır.
      </p>
      <div className="mb-3 flex items-center gap-2">
        {[6, 24, 72].map((option) => (
          <button
            key={option}
            type="button"
            aria-pressed={hours === option}
            onClick={() => setHours(option)}
            className={`rounded-md px-2 py-0.5 text-xs ${hours === option ? 'bg-raised font-semibold text-ink' : 'text-ink-2 hover:text-ink'}`}
          >
            {option} sa
          </button>
        ))}
        <button
          type="button"
          aria-label="Fiyatları yenile"
          onClick={() => void moves.reload()}
          className="ml-auto text-ink-3 hover:text-ink"
        >
          <RefreshCw size={14} aria-hidden />
        </button>
      </div>
      {moves.loading && !moves.data && <Loading />}
      <ErrorNote message={moves.error} />
      <ul className="divide-y divide-line">
        {moves.data?.map((row) => {
          const move = row.move === null ? null : Number(row.move)
          const longReady = move !== null && move >= REQUIRED_TESTNET_MOVE
          const shortReady = move !== null && move <= -REQUIRED_TESTNET_MOVE
          return (
            <li key={row.symbol} className="py-2">
              <div className="flex items-center justify-between gap-2">
                <span className="num text-[13px] font-semibold">{row.symbol}</span>
                {move === null ? (
                  <span className="text-xs text-ink-3">{row.error ?? 'veri yok'}</span>
                ) : (
                  <span
                    className={`num text-xs ${move > 0 ? 'text-up' : move < 0 ? 'text-down' : 'text-ink-2'}`}
                  >
                    {move > 0 ? '+' : ''}
                    {percent(move, 2)}
                  </span>
                )}
              </div>
              <div className="mt-1.5 flex gap-1.5">
                <Button
                  busy={busy}
                  className="flex-1 px-2 py-1 text-xs"
                  disabled={move === null}
                  title={longReady ? 'Fiyat %2 kuralını karşılıyor' : '%2 kuralı karşılanmıyor; emir açılmaz'}
                  onClick={() => replay('dao', row.symbol)}
                >
                  DAO long{longReady ? ' ✓' : ''}
                </Button>
                <Button
                  busy={busy}
                  className="flex-1 px-2 py-1 text-xs"
                  disabled={move === null}
                  title={shortReady ? 'Fiyat %2 kuralını karşılıyor' : '%2 kuralı karşılanmıyor; emir açılmaz'}
                  onClick={() => replay('unlock', row.symbol)}
                >
                  Kilit short{shortReady ? ' ✓' : ''}
                </Button>
              </div>
            </li>
          )
        })}
      </ul>
      {error && (
        <div className="mt-2">
          <ErrorNote message={error} />
        </div>
      )}
    </Panel>
  )
}

function DemoPanel({ onCreated }: { onCreated: (signal: Signal) => void }) {
  const tokens = useResource(api.tokens)
  const [symbol, setSymbol] = useState('ARB')
  const { busy, error, run } = useAction()

  const scenarios = [
    { key: 'unlock', label: 'Ekip kilit açılımı + borsa transferi' },
    { key: 'dao', label: 'DAO buyback %98 kabul' },
    { key: 'whale', label: 'Balina borsaya transfer' },
    { key: 'audit', label: 'Kritik audit bulgusu' },
  ]

  return (
    <Panel
      title="Senaryo simülatörü"
      aside={<FlaskConical size={15} className="text-warn" aria-label="Yalnızca mock ortam" />}
    >
      <p className="mb-3 text-xs text-ink-2">
        Olayı tetikleyin, ardından kartta piyasayı hareket ettirin. %2 teyit oluşmadan emir açılmaz.
      </p>
      <label className="mb-3 block">
        <span className="mb-1 block text-xs text-ink-2">Token</span>
        <select className={inputClass} value={symbol} onChange={(e) => setSymbol(e.target.value)}>
          {(tokens.data ?? [{ symbol: 'ARB' }]).map((token) => (
            <option key={token.symbol}>{token.symbol}</option>
          ))}
        </select>
      </label>
      <div className="space-y-2">
        {scenarios.map((scenario) => (
          <Button
            key={scenario.key}
            busy={busy}
            className="w-full justify-start text-left"
            onClick={async () => {
              const created = await run(() => api.demoSignal(scenario.key, symbol))
              if (created) onCreated(created)
            }}
          >
            {scenario.label}
          </Button>
        ))}
      </div>
      {error && (
        <div className="mt-2">
          <ErrorNote message={error} />
        </div>
      )}
    </Panel>
  )
}

export function FeedPage({ system }: { system: SystemInfo | null }) {
  const initial = useResource(() => api.signals())
  const [signals, setSignals] = useState<Signal[]>([])
  const [filter, setFilter] = useState<SignalStatus | 'all'>('all')
  const [live, setLive] = useState(false)

  useEffect(() => {
    if (initial.data) setSignals(initial.data)
  }, [initial.data])

  const upsert = (incoming: Signal) => {
    setSignals((current) => {
      const others = current.filter((signal) => signal.id !== incoming.id)
      return [incoming, ...others].sort((a, b) => b.created_at.localeCompare(a.created_at))
    })
  }

  useEffect(() => {
    const abort = new AbortController()
    const connect = async () => {
      while (!abort.signal.aborted) {
        try {
          setLive(true)
          await streamSignals(upsert, abort.signal)
        } catch {
          // Reconnect below; the feed keeps showing what it already has.
        }
        if (abort.signal.aborted) return
        setLive(false)
        await new Promise((resolve) => setTimeout(resolve, 4000))
      }
    }
    void connect()
    return () => abort.abort()
  }, [])

  const visible = useMemo(
    () => signals.filter((signal) => filter === 'all' || signal.status === filter),
    [signals, filter],
  )
  const count = (status: SignalStatus) => signals.filter((s) => s.status === status).length
  const demo = system?.execution_mode === 'mock'

  return (
    <>
      <PageHeader
        title="Canlı Sinyal Akışı"
        description="Kilit açılımları, DAO kararları, balina transferleri ve audit bulguları. Her sinyal kural, AI ve piyasa teyidi kapılarından geçer."
      />

      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Teyit bekleyen" value={count('awaiting_confirmation')} />
        <Stat label="Emir açılan" value={count('executed')} tone="up" />
        <Stat label="Teyit edilen" value={count('confirmed')} />
        <Stat label="Reddedilen" value={count('rejected')} tone="down" />
      </div>

      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
        <div className="min-w-0 space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            {FILTERS.map(({ key, label }) => (
              <button
                key={key}
                type="button"
                aria-pressed={filter === key}
                onClick={() => setFilter(key)}
                className={`rounded-md px-2.5 py-1 text-xs transition-colors ${
                  filter === key ? 'bg-raised font-semibold text-ink' : 'text-ink-2 hover:text-ink'
                }`}
              >
                {label}
              </button>
            ))}
            <span className={`ml-auto inline-flex items-center gap-1.5 text-xs ${live ? 'text-up' : 'text-ink-3'}`}>
              <Radio size={13} className={live ? 'live-dot' : ''} aria-hidden />
              {live ? 'Canlı' : 'Yeniden bağlanıyor'}
            </span>
          </div>

          {initial.loading && <Loading />}
          <ErrorNote message={initial.error} />
          {!initial.loading && !visible.length && !initial.error && <Empty>Bu filtrede sinyal yok.</Empty>}
          {visible.map((signal) => (
            <SignalCard key={signal.id} signal={signal} demo={demo} onUpdated={upsert} />
          ))}
        </div>
        {demo && <DemoPanel onCreated={upsert} />}
        {system?.execution_mode === 'testnet' && <TestnetPanel onCreated={upsert} />}
      </div>
    </>
  )
}
