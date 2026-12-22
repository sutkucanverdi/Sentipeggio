import { Bot, ChevronRight, FlaskConical, Radio, Zap } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import {
  Button,
  DirectionBadge,
  Empty,
  ErrorNote,
  Hint,
  Loading,
  Meter,
  PageHeader,
  Panel,
  RiskBadge,
  Stat,
  StatRow,
  StatusLabel,
} from '../components/ui'
import { api, streamSignals, type Signal, type SignalStatus, type SystemInfo } from '../lib/api'
import { GLOSSARY, eventLabel, explain, percent, plainSummary, price, relativeTime } from '../lib/format'
import { useAction, useResource } from '../lib/hooks'
import { Select } from '../components/Select'

const FILTERS: { key: SignalStatus | 'all'; label: string }[] = [
  { key: 'all', label: 'Tümü' },
  { key: 'awaiting_confirmation', label: 'Onay bekleyen' },
  { key: 'executed', label: 'İşlem açılan' },
  { key: 'rejected', label: 'Elenen' },
]

const REQUIRED_MOVE = 0.02

function SentimentBar({ value }: { value: number }) {
  const left = value < 0 ? 50 + value / 2 : 50
  const width = Math.abs(value) / 2
  return (
    <div className="flex items-center gap-2">
      <div
        className="relative h-1.5 w-24 bg-raised"
        role="meter"
        aria-label="AI duygu skoru"
        aria-valuenow={value}
        aria-valuemin={-100}
        aria-valuemax={100}
      >
        <div className="absolute inset-y-0 left-1/2 w-px bg-ink-3" />
        <div
          className={`absolute inset-y-0 ${value < 0 ? 'bg-down' : 'bg-up'}`}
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
        <span className="inline-flex items-center gap-1">
          Fiyat onayı <Hint text={GLOSSARY.confirmation} />
        </span>
        <span className="num text-ink">
          {percent(Math.max(0, move))} / %2,0 {done ? '✓' : ''}
        </span>
      </div>
      <Meter value={progress} tone={done ? 'up' : 'warn'} label="Yüzde iki fiyat onayı ilerlemesi" />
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
  const waiting = signal.status === 'awaiting_confirmation'

  const move = async (body: { move_pct?: string; with_signal?: boolean }) => {
    const updated = await run(() => api.demoMove(signal.id, body))
    if (updated) onUpdated(updated)
  }

  return (
    <article className="surface p-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <span className="inline-flex items-center gap-1">
          <DirectionBadge direction={signal.direction} />
          {tradable && <Hint text={signal.direction === 'long' ? GLOSSARY.long : GLOSSARY.short} />}
        </span>
        <span className="num text-[13px] font-semibold">{signal.token_symbol}</span>
        <span className="text-xs text-ink-2">{eventLabel[signal.event_type] ?? signal.event_type}</span>
        <span className="text-xs text-ink-3">{relativeTime(signal.created_at)}</span>
        <span className="ml-auto">
          <StatusLabel status={signal.status} direction={signal.direction} />
        </span>
      </div>

      <h3 className="mt-2 text-[14px] font-semibold leading-snug">{signal.title}</h3>

      <p
        className={`mt-1.5 flex items-start gap-1.5 text-[13px] ${
          signal.status === 'rejected' ? 'text-down' : 'text-ink'
        }`}
      >
        <Bot size={14} className="mt-0.5 shrink-0 text-ink-2" aria-hidden />
        <span>{plainSummary(signal)}</span>
      </p>

      {tradable && waiting && (
        <div className="mt-3">
          <Confirmation signal={signal} />
        </div>
      )}

      <details className="group/details mt-3">
        <summary className="inline-flex cursor-pointer list-none items-center gap-1 text-xs text-ink-3 hover:text-ink">
          <ChevronRight size={13} className="transition-transform group-open/details:rotate-90" aria-hidden />
          Ayrıntılar
        </summary>
        <div className="mt-2 space-y-3 rounded-md border border-line p-3">
          {signal.llm_summary && (
            <p className="text-[13px] text-ink-2">
              <span className="font-semibold text-ink">Yapay zekâ yorumu: </span>
              {usesOfflineModel ? 'Çevrimdışı kural analizi; LLM kullanılmadı.' : signal.llm_summary}
            </p>
          )}
          {tradable && (
            <div className="grid grid-cols-1 items-end gap-x-6 gap-y-3 sm:grid-cols-[auto_auto_minmax(0,1fr)]">
              <div>
                <div className="mb-1 flex items-center gap-1 text-[11px] text-ink-2">
                  Yapay zekâ puanı <Hint text={GLOSSARY.sentiment} />
                </div>
                {signal.llm_sentiment === null ? (
                  <span className="text-xs text-ink-3">Bekleniyor</span>
                ) : (
                  <SentimentBar value={signal.llm_sentiment} />
                )}
              </div>
              <div>
                <div className="mb-1 flex items-center gap-1 text-[11px] text-ink-2">
                  Sinyal puanı <Hint text={GLOSSARY.score} />
                </div>
                <span className="num text-[13px] font-semibold">{signal.composite_score}</span>
                <span className="num text-xs text-ink-3"> / 100</span>
              </div>
              {!waiting && <Confirmation signal={signal} />}
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2 text-xs text-ink-3">
            {signal.llm_risk_level && <RiskBadge level={signal.llm_risk_level} />}
            {signal.last_price && tradable && (
              <span className="num">
                Fiyat {price(signal.baseline_price)} → {price(signal.last_price)}
              </span>
            )}
            {signal.rejection_reason && (
              <span className="text-down">{explain(signal.rejection_reason, signal.rejection_reason)}</span>
            )}
          </div>
        </div>
      </details>

      {demo && waiting && (
        <div className="mt-3 rounded-md border border-dashed border-warn/40 p-3">
          <p className="mb-2 flex items-center gap-1.5 text-[11px] text-warn">
            <FlaskConical size={13} aria-hidden />
            Demo aracı: sahte fiyatı oynatıp botun nasıl tepki verdiğini görün.
          </p>
          <span className="flex flex-wrap gap-2">
            <Button busy={busy} className="text-xs" onClick={() => move({ move_pct: '0.01' })}>
              Fiyatı %1 oynat (yetmez)
            </Button>
            <Button
              busy={busy}
              className="text-xs"
              onClick={() => move({ with_signal: false, move_pct: '0.03' })}
            >
              Ters yöne %3 oynat
            </Button>
            <Button tone="primary" busy={busy} className="text-xs" onClick={() => move({ move_pct: '0.025' })}>
              <Zap size={14} aria-hidden />
              %2,5 oynat (onay gelir)
            </Button>
          </span>
        </div>
      )}
      {error && (
        <div className="mt-2">
          <ErrorNote message={error} />
        </div>
      )}
    </article>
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
      title="Demo: olay oluştur"
      aside={<FlaskConical size={15} className="text-warn" aria-label="Yalnızca demo ortamı" />}
    >
      <p className="mb-3 text-xs text-ink-2">
        Botu denemek için sahte bir olay oluşturun. Ardından sinyal kartındaki demo düğmeleriyle fiyatı oynatın: fiyat %2 hareket etmeden bot işlem açmaz.
      </p>
      <label className="mb-3 block">
        <span className="mb-1 block text-xs text-ink-2">Token</span>
        <Select
          label="Token"
          value={symbol}
          onChange={setSymbol}
          options={(tokens.data ?? [{ symbol: 'ARB' }]).map((token) => ({ value: token.symbol, label: token.symbol }))}
        />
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
        title="Olay Sinyalleri"
        description="Botun yakaladığı olaylar ve her biri için ne düşündüğü. Bir sinyalden işlem açılması için yapay zekânın onaylaması ve fiyatın aynı yönde en az %2 hareket etmesi gerekir."
      />

      <div className="mb-4"><StatRow>
        <Stat label="Fiyat onayı bekleyen" value={count('awaiting_confirmation')} />
        <Stat label="İşlem açılan" value={count('executed')} tone="up" />
        <Stat label="Onaylanan, işlem açılmayan" value={count('confirmed')} />
        <Stat label="Bot tarafından elenen" value={count('rejected')} tone="down" />
      </StatRow></div>

      <div className={`grid grid-cols-1 items-start gap-4 ${demo ? 'xl:grid-cols-[minmax(0,1fr)_300px]' : ''}`}>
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
              <Radio size={13} aria-hidden />
              {live ? 'Canlı' : 'Yeniden bağlanıyor'}
            </span>
          </div>

          {initial.loading && <Loading />}
          <ErrorNote message={initial.error} />
          {!initial.loading && !visible.length && !initial.error && (
            <Empty>
              {signals.length
                ? 'Bu filtrede sinyal yok.'
                : 'Henüz olay sinyali yok. DAO oylamaları ve kilit açılımları düzenli taranır; kayda değer bir olay çıkınca burada görünür.'}
            </Empty>
          )}
          {visible.map((signal) => (
            <SignalCard key={signal.id} signal={signal} demo={demo} onUpdated={upsert} />
          ))}
        </div>
        {demo && <DemoPanel onCreated={upsert} />}
      </div>
    </>
  )
}
