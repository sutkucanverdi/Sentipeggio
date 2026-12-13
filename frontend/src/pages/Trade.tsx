import { ArrowDownRight, ArrowUpRight, CandlestickChart, ShieldCheck } from 'lucide-react'
import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ClosePositionButton, closedMessage, LivePnl } from '../components/ClosePosition'
import {
  Button,
  DirectionBadge,
  Empty,
  ErrorNote,
  Hint,
  inputClass,
  Loading,
  ModeNotice,
  PageHeader,
  Panel,
} from '../components/ui'
import { api, type PendingEntry, type Position, type RiskProfile, type SystemInfo } from '../lib/api'
import { dateTime, explain, GLOSSARY, price, usd } from '../lib/format'
import { useAction, useLiveMarks, useResource } from '../lib/hooks'
import { useLivePrices } from '../lib/livePrices'
import {
  defaultLevels,
  formatLevel,
  LEVEL_PROBLEMS,
  levelProblem,
  parseNumber,
  profitDistance,
  ratio,
  stopDistance,
} from '../lib/manualLevels'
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

type LevelKey = 'stop' | 'tp1' | 'tp2'

const LEVEL_LABELS: Record<LevelKey, string> = {
  stop: 'Zarar durdur',
  tp1: 'Kâr al 1',
  tp2: 'Kâr al 2',
}

const signedPct = (value: number) =>
  `${value >= 0 ? '+' : '−'}%${Math.abs(value * 100).toFixed(2).replace('.', ',')}`

export function ManualTrade({
  symbol,
  risk,
  hasKey,
  keyId = null,
  markPrice = null,
  onOpened,
  onPending,
  title = 'Elle işlem aç',
}: {
  symbol: string
  risk: RiskProfile | null
  hasKey: boolean
  /** The active exchange key, to show how much margin the account allows. */
  keyId?: string | null
  /** Current price; without it the stop and take-profits come from the risk profile. */
  markPrice?: number | null
  onOpened: (position: Position) => void
  /** A limit entry was placed and now waits on the exchange. */
  onPending?: () => void
  title?: string
}) {
  const [direction, setDirection] = useState<'long' | 'short'>('long')
  const [leverage, setLeverage] = useState(1)
  const [requestId, setRequestId] = useState<string | null>(null)
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null)
  const [marginText, setMarginText] = useState('')
  const [orderType, setOrderType] = useState<'market' | 'limit'>('market')
  // Typed limit price; null follows the live price until the user types one.
  const [limitText, setLimitText] = useState<string | null>(null)
  // Typed prices; null follows the risk profile around the live price.
  const [typed, setTyped] = useState<Record<LevelKey, string | null>>({ stop: null, tp1: null, tp2: null })
  const { busy, error, run } = useAction()
  const account = useResource(
    () => (keyId ? api.exchangeAccount(keyId) : Promise.resolve(null)),
    [keyId],
  )

  if (!risk) return <Loading />
  const maxLeverage = risk.max_leverage
  const usedLeverage = Math.min(leverage, maxLeverage)
  const blocked = risk.kill_switch_active
  const side = direction === 'long' ? 'yükseliş (long)' : 'düşüş (short)'

  const equity = Number(account.data?.equity_usdt ?? NaN)
  const maxMargin = Number.isFinite(equity) && equity > 0 ? equity * Number(risk.max_capital_per_trade) : null
  const margin = marginText.trim() ? parseNumber(marginText) : null
  const marginProblem = marginText.trim()
    ? margin === null || margin <= 0
      ? 'Teminat için pozitif bir sayı girin.'
      : maxMargin !== null && margin > maxMargin
        ? `Teminat en fazla ${usd(maxMargin)} USDT olabilir (sermayenin ${pct(risk.max_capital_per_trade)}'si).`
        : null
    : null

  const mark = markPrice && markPrice > 0 ? markPrice : null
  const isLimit = orderType === 'limit'
  const limitPrice = isLimit
    ? limitText !== null
      ? parseNumber(limitText)
      : mark
    : null
  const limitProblem = isLimit
    ? limitPrice === null || limitPrice <= 0
      ? 'Giriş fiyatı için pozitif bir sayı girin.'
      : mark !== null &&
          (direction === 'long' ? limitPrice - mark : mark - limitPrice) / mark > risk.max_slippage_bps / 10_000
        ? 'Bu limit fiyat piyasanın çok ötesinde; emir hemen ve kötü bir fiyattan dolar. Piyasa emri kullanın.'
        : null
    : null
  // Levels are measured from where the trade will enter: the limit price, or the market.
  const ref = isLimit ? (limitPrice && limitPrice > 0 ? limitPrice : null) : mark
  const defaults = ref
    ? defaultLevels(ref, direction, {
        stop: Number(risk.stop_loss_pct),
        tp1: Number(risk.tp1_pct),
        tp2: Number(risk.tp2_pct),
      })
    : null
  const levelValue = (key: LevelKey): number | null =>
    typed[key] !== null ? parseNumber(typed[key] ?? '') : defaults ? defaults[key] : null
  const levels =
    defaults && levelValue('stop') !== null && levelValue('tp1') !== null && levelValue('tp2') !== null
      ? { stop: levelValue('stop') as number, tp1: levelValue('tp1') as number, tp2: levelValue('tp2') as number }
      : null
  const edited = Object.values(typed).some((value) => value !== null)
  const levelError =
    ref && edited
      ? levels
        ? (() => {
            const problem = levelProblem(ref, direction, levels, usedLeverage)
            return problem ? LEVEL_PROBLEMS[problem] : null
          })()
        : 'Fiyatlar için geçerli bir sayı girin.'
      : null
  const distances =
    ref && levels
      ? {
          stop: stopDistance(ref, direction, levels.stop),
          tp1: profitDistance(ref, direction, levels.tp1),
          tp2: profitDistance(ref, direction, levels.tp2),
        }
      : null
  const problem = limitProblem ?? marginProblem ?? levelError
  const invalid = Boolean(problem)

  const reset = () => {
    setRequestId(null)
    setMessage(null)
  }

  const submit = async () => {
    if (!requestId) return
    const result = await run(() =>
      api.manualTrade({
        symbol,
        direction,
        leverage: usedLeverage,
        request_id: requestId,
        ...(margin !== null ? { margin_usdt: String(margin) } : {}),
        ...(isLimit && limitPrice ? { limit_price: String(limitPrice) } : {}),
        ...(edited && distances
          ? {
              stop_loss_pct: ratio(distances.stop),
              tp1_pct: ratio(distances.tp1),
              tp2_pct: ratio(distances.tp2),
            }
          : {}),
      }),
    )
    setRequestId(null)
    if (!result) return
    if (result.position) {
      setMessage({
        ok: true,
        text: `İşlem açıldı: ${symbol} giriş ${price(result.position.entry_price)}, zarar durdur ${price(result.position.stop_price)}.`,
      })
      setTyped({ stop: null, tp1: null, tp2: null })
      onOpened(result.position)
    } else if (result.status === 'pending') {
      setMessage({
        ok: true,
        text: `Limit emir borsaya kondu: ${symbol} ${direction === 'long' ? 'long' : 'short'}, giriş ${price(limitPrice)}. Dolunca zarar durdur ve kâr al emirleri otomatik konur.`,
      })
      setTyped({ stop: null, tp1: null, tp2: null })
      setLimitText(null)
      onPending?.()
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
                  // Levels typed for the other side would sit on the wrong side now.
                  setTyped({ stop: null, tp1: null, tp2: null })
                  reset()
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
                  reset()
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

        <div>
          <span className="mb-1 flex items-center gap-1 text-xs text-ink-2">
            Emir türü
            <Hint text="Piyasa: hemen, o anki fiyattan girer. Limit: yazdığınız fiyata gelince girer; o zamana kadar borsada bekler ve istediğiniz an iptal edebilirsiniz." />
          </span>
          <span className="grid grid-cols-2 gap-1.5" role="radiogroup" aria-label="Emir türü">
            {(['market', 'limit'] as const).map((value) => (
              <button
                key={value}
                type="button"
                role="radio"
                aria-checked={orderType === value}
                onClick={() => {
                  setOrderType(value)
                  setLimitText(null)
                  setTyped({ stop: null, tp1: null, tp2: null })
                  reset()
                }}
                className={`rounded-full border px-3 py-1 text-[12px] font-medium transition-colors ${
                  orderType === value ? 'border-ivory bg-ivory text-[#0b0b0c]' : 'border-line text-ink-2'
                }`}
              >
                {value === 'market' ? 'Piyasa' : 'Limit'}
              </button>
            ))}
          </span>
          {isLimit && (
            <label className="mt-2 block">
              <span className="mb-1 block text-xs text-ink-2">Giriş fiyatı</span>
              <input
                inputMode="decimal"
                autoComplete="off"
                value={limitText ?? (mark ? formatLevel(mark, mark) : '')}
                onChange={(event) => {
                  setLimitText(event.target.value)
                  reset()
                }}
                placeholder="Fiyat"
                aria-label="Giriş fiyatı"
                aria-invalid={Boolean(limitProblem)}
                className={`num ${inputClass}`}
              />
              <span className="mt-1 block text-[11px] text-ink-3">
                {mark && limitPrice
                  ? `Şu anki fiyata göre ${signedPct((limitPrice - mark) / mark)}. ${
                      direction === 'long' ? 'Fiyat buraya düşünce' : 'Fiyat buraya çıkınca'
                    } alınır.`
                  : 'Fiyat buraya gelince emir dolar.'}
              </span>
            </label>
          )}
        </div>

        <label className="block">
          <span className="mb-1 flex items-center gap-1 text-xs text-ink-2">
            Teminat (USDT)
            <Hint text="İşleme ayırdığınız para. Pozisyon büyüklüğü teminat × kaldıraçtır. Boş bırakırsanız üst sınır kullanılır." />
          </span>
          <input
            inputMode="decimal"
            autoComplete="off"
            value={marginText}
            onChange={(event) => {
              setMarginText(event.target.value)
              reset()
            }}
            placeholder={maxMargin !== null ? `En fazla ${usd(maxMargin)}` : `Sermayenin en fazla ${pct(risk.max_capital_per_trade)}'si`}
            aria-invalid={Boolean(marginProblem)}
            className={`num ${inputClass}`}
          />
          <span className="mt-1 block text-[11px] text-ink-3">
            {maxMargin !== null
              ? `Üst sınır ${usd(maxMargin)} USDT · pozisyon ≈ ${usd((margin ?? maxMargin) * usedLeverage)} USDT`
              : `Üst sınır sermayenin ${pct(risk.max_capital_per_trade)}'si (Bot Ayarları → Risk).`}
          </span>
        </label>

        {defaults ? (
          <fieldset className="space-y-1.5">
            <legend className="mb-1 flex w-full items-center gap-1 text-xs text-ink-2">
              Zarar durdur ve kâr al fiyatları
              <Hint text="Varsayılanlar risk ayarlarınızdan gelir. Seviyeler giriş fiyatına uzaklık olarak uygulanır; emir biraz farklı bir fiyattan dolarsa seviyeler de onunla birlikte kayar." />
              {edited && (
                <button
                  type="button"
                  className="ml-auto text-[11px] text-ink-3 underline hover:text-ink"
                  onClick={() => {
                    setTyped({ stop: null, tp1: null, tp2: null })
                    reset()
                  }}
                >
                  Varsayılana dön
                </button>
              )}
            </legend>
            {(['stop', 'tp1', 'tp2'] as const).map((key) => {
              const distance = distances?.[key]
              const shown = typed[key] ?? formatLevel(defaults[key], ref ?? defaults[key])
              return (
                <label key={key} className="grid grid-cols-[84px_minmax(0,1fr)_64px] items-center gap-2">
                  <span className={`text-xs ${key === 'stop' ? 'text-down' : 'text-up'}`}>{LEVEL_LABELS[key]}</span>
                  <input
                    inputMode="decimal"
                    autoComplete="off"
                    value={shown}
                    onChange={(event) => {
                      setTyped((current) => ({ ...current, [key]: event.target.value }))
                      reset()
                    }}
                    aria-label={`${LEVEL_LABELS[key]} fiyatı`}
                    className={`num ${inputClass} py-1.5`}
                  />
                  <span className="num text-right text-[11px] text-ink-3">
                    {distance === undefined ? '—' : signedPct(key === 'stop' ? -distance : distance)}
                  </span>
                </label>
              )
            })}
          </fieldset>
        ) : (
          <p className="text-[11px] text-ink-3">
            Canlı fiyat gelince zarar durdur ve kâr al fiyatlarını buradan değiştirebilirsiniz.
          </p>
        )}

        <p className="flex items-start gap-1.5 rounded-md bg-raised px-3 py-2 text-xs leading-relaxed text-ink-2">
          <ShieldCheck size={14} className="mt-0.5 shrink-0 text-up" aria-hidden />
          <span>
            {isLimit
              ? `${symbol} için ${side} limit emri ${usedLeverage}x kaldıraçla borsaya konur ve fiyat gelene kadar bekler. Dolduğunda zarar durdur ve iki kâr al emri otomatik eklenir. Emir kısmen dolarsa kalanı iptal edilir, dolan kısım korunur.`
              : `${symbol} için ${side} işlemi piyasa fiyatından, ${usedLeverage}x kaldıraçla açılır. Zarar durdur ve iki kâr al emri, giriş dolduğu anda borsaya konur; ilk kâr alda pozisyonun bir kısmı, ikincide kalanı satılır.`}
          </span>
        </p>

        {problem && (
          <p className="text-xs font-semibold text-down" role="alert">
            {problem}
          </p>
        )}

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
          <div className="space-y-2 rounded-md border border-warn/40 p-2">
            <p className="text-xs text-ink">
              {symbol} · {direction === 'long' ? 'LONG' : 'SHORT'} · {usedLeverage}x
              {isLimit && limitPrice ? ` · limit ${formatLevel(limitPrice, limitPrice)}` : ' · piyasa'}
              {margin !== null ? ` · ${usd(margin)} USDT teminat` : ''}
              {levels && distances
                ? ` · zarar durdur ${formatLevel(levels.stop, ref ?? levels.stop)} (${signedPct(-distances.stop)}), kâr al ${formatLevel(levels.tp1, ref ?? levels.tp1)} / ${formatLevel(levels.tp2, ref ?? levels.tp2)}`
                : ''}
              . Onaylıyor musunuz?
            </p>
            <span className="flex justify-end gap-2">
              <Button onClick={() => setRequestId(null)}>Vazgeç</Button>
              <Button tone="primary" busy={busy} onClick={() => void submit()}>
                {isLimit ? 'Evet, emri koy' : 'Evet, işlemi aç'}
              </Button>
            </span>
          </div>
        ) : (
          <Button
            tone="primary"
            className="w-full"
            disabled={invalid}
            onClick={() => {
              setMessage(null)
              setRequestId(newRequestId())
            }}
          >
            {symbol} için {direction === 'long' ? 'long' : 'short'} {isLimit ? 'limit emri koy' : 'aç'}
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

function PendingRow({ entry, onSettled }: { entry: PendingEntry; onSettled: (note: string, good: boolean) => void }) {
  const { busy, error, run } = useAction()
  const cancel = async () => {
    const result = await run(() => api.cancelEntry(entry.id))
    if (!result) return
    onSettled(
      result.position
        ? `${entry.symbol.split('/')[0]} emri iptal edilmeden önce kısmen doldu; dolan kısım korumalı bir işlem olarak açıldı.`
        : `${entry.symbol.split('/')[0]} limit emri iptal edildi.`,
      !result.position,
    )
  }
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 py-2.5">
      <span className="flex items-center gap-2">
        <DirectionBadge direction={entry.direction} />
        <span className="num text-[13px] font-semibold">{entry.symbol.split('/')[0]}</span>
        <span className="num text-xs text-ink-3">{entry.leverage}x</span>
      </span>
      <span className="num flex flex-wrap gap-x-3 text-xs text-ink-2">
        <span>limit {price(entry.price)}</span>
        <span>zarar durdur −{pct(entry.stop_loss_pct)}</span>
        <span>
          kâr al +{pct(entry.tp1_pct)} / +{pct(entry.tp2_pct)}
        </span>
      </span>
      <span className="text-[11px] text-ink-3">Bekliyor · {dateTime(entry.created_at)}</span>
      <span className="ml-auto">
        <Button busy={busy} onClick={() => void cancel()}>
          İptal et
        </Button>
      </span>
      {error && <span className="w-full text-xs text-down">{explain(error, error)}</span>}
    </li>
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
  const pending = useResource(api.pendingEntries, [historyVersion])
  const waiting = pending.data ?? []
  // A resting entry fills on the exchange; look again until none is waiting.
  useEffect(() => {
    if (!waiting.length) return
    const timer = window.setInterval(() => {
      void positions.reload()
      setHistoryVersion((value) => value + 1)
    }, 10_000)
    return () => window.clearInterval(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [waiting.length])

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
              key={symbol}
              symbol={symbol}
              risk={risk}
              hasKey={Boolean(keys.data?.length)}
              keyId={keys.data?.find((key) => key.is_active)?.id ?? keys.data?.[0]?.id ?? null}
              markPrice={
                tick?.price ?? (Number(tradable.find((token) => token.symbol === symbol)?.price_usd) || null)
              }
              onOpened={changed}
              onPending={changed}
            />
          </div>

          {waiting.length > 0 && (
            <Panel
              title="Bekleyen emirlerim"
              aside={<Hint text="Limit emirler borsada fiyatın gelmesini bekler. Dolduğunda zarar durdur ve kâr al emirleri otomatik eklenir ve işlem aşağıdaki listeye geçer." />}
            >
              <ul className="divide-y divide-line">
                {waiting.map((entry) => (
                  <PendingRow
                    key={entry.id}
                    entry={entry}
                    onSettled={(text, good) => {
                      setClosedNote({ text, good })
                      changed()
                    }}
                  />
                ))}
              </ul>
            </Panel>
          )}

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
