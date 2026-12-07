import {
  ArrowRight,
  Bot,
  CandlestickChart,
  CheckCircle2,
  ChevronRight,
  Clock3,
  ExternalLink,
  FileText,
  Hand,
  KeyRound,
  OctagonAlert,
  Save,
  Scale,
  ShieldCheck,
  Sparkles,
  Zap,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Button,
  Chip,
  EnvironmentBadge,
  ErrorNote,
  ImpactBadge,
  PageHeader,
  Panel,
  Skeleton,
  Toggle,
  inputClass,
} from '../components/ui'
import {
  api,
  type AccountEnvironment,
  type ApprovalMode,
  type BotDecision,
  type BotReport,
  type BotSettings,
  type RiskProfile,
  type TrackRecord,
} from '../lib/api'
import {
  APPROVAL_MODES,
  baseSymbol,
  confidencePct,
  countdownText,
  decisionDirection,
  decisionStatus,
  hitRange,
  hitText,
  impactExplanation,
  isExpired,
  returnTone,
  signedPercent,
  thresholdIssues,
  TRACK_HORIZONS,
  type Tone,
} from '../lib/bot'
import { dateTime, explain, percent, relativeTime, usd } from '../lib/format'
import { safeUrl } from '../lib/news'
import { useAction, useNow, useResource } from '../lib/hooks'
import { useSession } from '../lib/session'

const POLL_MS = 15000
const MAX_LEVERAGE_CEILING = 5

function usePolling(reload: () => Promise<void>, intervalMs = POLL_MS) {
  useEffect(() => {
    const timer = window.setInterval(() => void reload(), intervalMs)
    return () => window.clearInterval(timer)
  }, [reload, intervalMs])
}

function toInput(settings: BotSettings) {
  return {
    mode: settings.approval_mode,
    margin: String(Number(settings.approval_above_margin_usd)),
    leverage: String(settings.approval_above_leverage),
    minImpact: settings.min_news_impact,
  }
}

type Draft = ReturnType<typeof toInput>

const sameDraft = (a: Draft, b: Draft) =>
  a.mode === b.mode &&
  a.minImpact === b.minImpact &&
  Number(a.margin) === Number(b.margin) &&
  Number(a.leverage) === Number(b.leverage)

// Status header --------------------------------------------------------------------------

function StatusHeader({
  settings,
  onSaved,
}: {
  settings: BotSettings
  onSaved: (settings: BotSettings) => void
}) {
  const { system } = useSession()
  const { busy, error, run } = useAction()
  const env = settings.environment
  const stopped = settings.kill_switch_active
  const on = settings.news_trading_enabled && !stopped
  const blockedByKey = env === 'none' && !settings.news_trading_enabled

  const toggle = async (next: boolean) => {
    const saved = await run(() =>
      api.saveBotSettings({
        news_trading_enabled: next,
        min_news_impact: settings.min_news_impact,
        approval_mode: settings.approval_mode,
        approval_above_margin_usd: Number(settings.approval_above_margin_usd),
        approval_above_leverage: settings.approval_above_leverage,
      }),
    )
    if (saved) onSaved(saved)
  }

  const title = stopped
    ? 'Otomatik Pilot acil durumda durduruldu'
    : on
      ? 'Otomatik Pilot çalışıyor'
      : 'Otomatik Pilot kapalı'
  const detail = stopped
    ? 'Acil durum anahtarı açık: bot haberleri okumaya devam eder ama yeni işlem açmaz.'
    : on
      ? 'Bot haberleri okuyor; ayarlarınıza uyan haberlerde işlem açıyor ya da size soruyor.'
      : 'Bot haberleri okuyor ama işlem açmıyor. Başlatmak için düğmeyi açın.'

  return (
    <section
      className={`rounded-lg border p-4 ${
        stopped ? 'border-down/50 bg-down/10' : on ? 'border-up/40 bg-up/5' : 'border-line bg-panel'
      }`}
    >
      <div className="flex items-start gap-3">
        {stopped ? (
          <OctagonAlert size={28} className="mt-0.5 shrink-0 text-down" aria-hidden />
        ) : (
          <Bot size={28} className={`mt-0.5 shrink-0 ${on ? 'text-up' : 'text-ink-3'}`} aria-hidden />
        )}
        <div className="min-w-0 flex-1">
          <h2 className="text-[16px] font-bold">{title}</h2>
          <p className="mt-0.5 text-xs text-ink-2">{detail}</p>
          <div className="mt-2.5 flex flex-wrap items-center gap-2">
            <EnvironmentBadge mode={system?.execution_mode ?? 'testnet'} environment={env} />
            {stopped ? (
              <Link to="/bot">
                <Chip tone="down" icon={OctagonAlert}>
                  Acil durum anahtarı aktif
                </Chip>
              </Link>
            ) : (
              <Chip tone="muted" icon={ShieldCheck}>
                Acil durum anahtarı kapalı
              </Chip>
            )}
          </div>
        </div>
        {!stopped && (
          <Toggle
            label="Otomatik Pilot"
            checked={settings.news_trading_enabled}
            disabled={busy || blockedByKey}
            onChange={(value) => void toggle(value)}
          />
        )}
      </div>

      {env === 'none' && (
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-md border border-warn/30 bg-warn/5 px-3 py-2 text-xs text-ink-2">
          <KeyRound size={14} className="shrink-0 text-warn" aria-hidden />
          <span className="min-w-0 flex-1">
            Borsa bağlı değil. Botun işlem açabilmesi için önce Binance test hesabınızı bağlayın.
          </span>
          <Link to="/bot?tab=keys" className="inline-flex items-center gap-1 font-semibold text-info hover:underline">
            Borsa bağla
            <ArrowRight size={12} aria-hidden />
          </Link>
        </div>
      )}
      {env === 'live' && (
        <p className="mt-3 rounded-md border border-down/40 bg-down/10 px-3 py-2 text-xs font-semibold text-down">
          Gerçek hesabınız bağlı: bot gerçek parayla işlem açar. Kârlar da zararlar da gerçektir.
        </p>
      )}
      {stopped && (
        <p className="mt-3 text-xs text-ink-2">
          Serbest bırakmak için{' '}
          <Link to="/bot" className="font-semibold text-info hover:underline">
            Bot Ayarları
          </Link>{' '}
          sayfasındaki acil durum anahtarını kullanın.
        </p>
      )}
      {error && (
        <div className="mt-3">
          <ErrorNote message={error} />
        </div>
      )}
    </section>
  )
}

// Approval setting -----------------------------------------------------------------------

const MODE_ICON: Record<ApprovalMode, LucideIcon> = { auto: Zap, always: Hand, threshold: Scale }

function ApprovalPanel({
  settings,
  onSaved,
}: {
  settings: BotSettings
  onSaved: (settings: BotSettings) => void
}) {
  const [draft, setDraft] = useState<Draft>(() => toInput(settings))
  const [saved, setSaved] = useState(false)
  const { busy, error, run } = useAction()
  const base = toInput(settings)
  const dirty = !sameDraft(draft, base)
  const issues = draft.mode === 'threshold' ? thresholdIssues(draft, MAX_LEVERAGE_CEILING) : []

  const change = (patch: Partial<Draft>) => {
    setSaved(false)
    setDraft((current) => ({ ...current, ...patch }))
  }

  const save = async () => {
    const result = await run(() =>
      api.saveBotSettings({
        news_trading_enabled: settings.news_trading_enabled,
        min_news_impact: draft.minImpact,
        approval_mode: draft.mode,
        approval_above_margin_usd: Number(draft.margin.replace(',', '.')),
        approval_above_leverage: Number(draft.leverage),
      }),
    )
    if (result) {
      setSaved(true)
      setDraft(toInput(result))
      onSaved(result)
    }
  }

  return (
    <Panel title="Onay ayarı">
      <p className="mb-3 text-xs text-ink-2">Bot bir işlem açmadan önce size sorsun mu?</p>
      <div role="radiogroup" aria-label="Onay ayarı" className="grid grid-cols-1 gap-2 sm:grid-cols-3">
        {APPROVAL_MODES.map(({ key, title, text }) => {
          const selected = draft.mode === key
          const Icon = MODE_ICON[key]
          return (
            <button
              key={key}
              type="button"
              role="radio"
              aria-checked={selected}
              onClick={() => change({ mode: key })}
              className={`min-w-0 rounded-lg border p-3 text-left transition-colors ${
                selected ? 'border-info/60 bg-info/[0.06]' : 'border-line hover:border-ink-3/40'
              }`}
            >
              <span className="flex items-center gap-1.5 text-[13px] font-semibold">
                <Icon size={15} className={selected ? 'text-info' : 'text-ink-3'} aria-hidden />
                {title}
                {selected && <CheckCircle2 size={14} className="ml-auto text-info" aria-hidden />}
              </span>
              <span className="mt-1 block text-xs leading-snug text-ink-2">{text}</span>
            </button>
          )
        })}
      </div>

      {draft.mode === 'threshold' && (
        <div className="mt-3 grid grid-cols-1 gap-3 rounded-md border border-line bg-base/40 p-3 sm:grid-cols-2">
          <label className="block min-w-0">
            <span className="mb-1 block text-xs text-ink-2">Teminat bundan fazlaysa sor (USD)</span>
            <input
              className={inputClass}
              inputMode="decimal"
              value={draft.margin}
              onChange={(event) => change({ margin: event.target.value })}
            />
            <span className="mt-1 block text-[11px] text-ink-3">İşleme ayrılan kendi paranız.</span>
          </label>
          <label className="block min-w-0">
            <span className="mb-1 block text-xs text-ink-2">Kaldıraç bundan yüksekse sor (x)</span>
            <select
              className={inputClass}
              value={draft.leverage}
              onChange={(event) => change({ leverage: event.target.value })}
            >
              {Array.from({ length: MAX_LEVERAGE_CEILING }, (_, index) => index + 1).map((value) => (
                <option key={value} value={value}>
                  {value}x
                </option>
              ))}
            </select>
            <span className="mt-1 block text-[11px] text-ink-3">Kaldıraç kârı da zararı da katlar.</span>
          </label>
          <p className="text-xs text-ink-2 sm:col-span-2">
            Teminatı <span className="num font-semibold text-ink">{usd(draft.margin.replace(',', '.') || 0, 0)}</span>{' '}
            ve kaldıracı <span className="num font-semibold text-ink">{draft.leverage}x</span> sınırını aşmayan
            işlemler size sorulmadan açılır; aşanlar onayınızı bekler.
          </p>
        </div>
      )}

      <div className="mt-4 border-t border-line pt-4">
        <div className="flex items-center justify-between gap-3">
          <label htmlFor="min-impact" className="text-[13px] font-semibold">
            En düşük haber etkisi
          </label>
          <span className="num rounded bg-raised px-2 py-0.5 text-[13px] font-semibold">{draft.minImpact}</span>
        </div>
        <input
          id="min-impact"
          type="range"
          min={0}
          max={100}
          step={5}
          value={draft.minImpact}
          onChange={(event) => change({ minImpact: Number(event.target.value) })}
          className="mt-2 w-full accent-[var(--color-info)]"
        />
        <div className="flex justify-between text-[11px] text-ink-3">
          <span>Her haber</span>
          <span>Yalnızca çok güçlü</span>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-ink-2">{impactExplanation(draft.minImpact)}</p>
      </div>

      {issues.length > 0 && (
        <ul className="mt-3 space-y-1 text-xs text-down">
          {issues.map((issue) => (
            <li key={issue}>{issue}</li>
          ))}
        </ul>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <Button tone="primary" busy={busy} disabled={!dirty || issues.length > 0} onClick={() => void save()}>
          <Save size={14} aria-hidden />
          Kaydet
        </Button>
        {dirty && (
          <Button onClick={() => setDraft(base)} disabled={busy}>
            Vazgeç
          </Button>
        )}
        {saved && !dirty && (
          <span className="inline-flex items-center gap-1 text-xs text-up" role="status">
            <CheckCircle2 size={14} aria-hidden />
            Kaydedildi
          </span>
        )}
      </div>
      {error && (
        <div className="mt-2">
          <ErrorNote message={error} />
        </div>
      )}
    </Panel>
  )
}

// Limits ---------------------------------------------------------------------------------

function LimitsPanel({ risk }: { risk: RiskProfile | null }) {
  const rows: [string, string][] = risk
    ? [
        ['İşlem başına sermaye', percent(risk.max_capital_per_trade, 1)],
        ['En yüksek kaldıraç', `${risk.max_leverage}x`],
        ['Günlük zarar limiti', percent(risk.daily_loss_limit_pct, 1)],
        ['En fazla açık işlem', String(risk.max_open_positions)],
      ]
    : []
  return (
    <Panel
      title="Limitleriniz"
      aside={
        <Link to="/bot?tab=risk" className="text-xs font-semibold text-info hover:underline">
          Değiştir
        </Link>
      }
    >
      {risk ? (
        <dl className="grid grid-cols-2 gap-2">
          {rows.map(([label, value]) => (
            <div key={label} className="min-w-0 rounded-md border border-line px-3 py-2">
              <dt className="text-[11px] text-ink-2">{label}</dt>
              <dd className="num mt-0.5 text-[17px] font-semibold">{value}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <div className="grid grid-cols-2 gap-2">
          {[0, 1, 2, 3].map((key) => (
            <Skeleton key={key} className="h-14" />
          ))}
        </div>
      )}
      <p className="mt-3 text-xs leading-relaxed text-ink-2">
        Bot hiçbir zaman bu limitlerin dışına çıkmaz. Varsayılanlar: işlem başına sermayenin %2'si, en fazla 3x
        kaldıraç, günlük %5 zararda durma ve aynı anda en fazla 3 işlem. Ne seçerseniz seçin, platform tavanı işlem
        başına %5 ve 5x kaldıraçtır.
      </p>
    </Panel>
  )
}

// Pending approvals ----------------------------------------------------------------------

function environmentWords(env: AccountEnvironment | undefined) {
  if (env === 'live') return 'GERÇEK hesabınızda, gerçek parayla'
  return 'test hesabınızda, sanal parayla'
}

function ArticleLine({ decision }: { decision: BotDecision }) {
  const article = decision.article
  if (!article) return null
  const link = safeUrl(article.url)
  return (
    <div className="min-w-0">
      <div className="flex flex-wrap items-center gap-2 text-[11px] text-ink-3">
        <span className="font-semibold text-ink-2">{article.source}</span>
        <ImpactBadge impact={article.impact} />
      </div>
      <p className="mt-1 text-[13px] font-semibold leading-snug wrap-anywhere">
        {link ? (
          <a href={link} target="_blank" rel="noopener noreferrer" className="hover:text-info">
            {article.title}
            <ExternalLink size={12} className="ml-1 inline text-ink-3" aria-label="(yeni sekmede açılır)" />
          </a>
        ) : (
          article.title
        )}
      </p>
    </div>
  )
}

function DecisionFacts({ decision }: { decision: BotDecision }) {
  const confidence = confidencePct(decision.confidence)
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="num text-[14px] font-bold">{baseSymbol(decision.symbol)}</span>
      <Chip tone={decision.direction === 'long' ? 'up' : decision.direction === 'short' ? 'down' : 'muted'}>
        {decisionDirection(decision.direction)}
      </Chip>
      {decision.direction !== 'none' && <Chip>{decision.leverage}x kaldıraç</Chip>}
      {confidence !== null && <Chip tone="info">Güven %{confidence}</Chip>}
      {decision.margin_usd !== null && Number(decision.margin_usd) > 0 && (
        <Chip>~{usd(decision.margin_usd)} teminat</Chip>
      )}
    </div>
  )
}

function PendingCard({
  decision,
  now,
  environment,
  onDone,
}: {
  decision: BotDecision
  now: number
  environment: AccountEnvironment | undefined
  onDone: (result: BotDecision) => void
}) {
  const [confirming, setConfirming] = useState(false)
  const { busy, error, run } = useAction()
  const expired = isExpired(decision.expires_at, now)

  const act = async (kind: 'approve' | 'reject') => {
    const result = await run(() =>
      kind === 'approve' ? api.approveDecision(decision.id) : api.rejectDecision(decision.id),
    )
    setConfirming(false)
    if (result) onDone(result)
  }

  return (
    <article className="arrive rounded-lg border border-warn/40 bg-panel p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <DecisionFacts decision={decision} />
        {decision.expires_at && (
          <span
            className={`num inline-flex items-center gap-1 text-xs font-semibold ${expired ? 'text-ink-3' : 'text-warn'}`}
            role="timer"
          >
            <Clock3 size={13} aria-hidden />
            {countdownText(decision.expires_at, now)}
          </span>
        )}
      </div>
      <div className="mt-3">
        <ArticleLine decision={decision} />
      </div>
      {decision.reasoning_tr && (
        <p className="mt-2 flex items-start gap-1.5 text-[13px] leading-relaxed text-ink">
          <Sparkles size={14} className="mt-0.5 shrink-0 text-info" aria-hidden />
          <span className="min-w-0 wrap-anywhere">{decision.reasoning_tr}</span>
        </p>
      )}

      {confirming ? (
        <div className="mt-3 rounded-md border border-info/40 bg-info/5 p-3">
          <p className="text-[13px]">
            <span className="font-semibold">{baseSymbol(decision.symbol)}</span> için{' '}
            {decisionDirection(decision.direction).toLowerCase()} işlemi, {decision.leverage}x kaldıraçla{' '}
            {environmentWords(environment)} hemen açılacak. Onaylıyor musunuz?
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            <Button onClick={() => setConfirming(false)} disabled={busy}>
              Vazgeç
            </Button>
            <Button tone="primary" busy={busy} disabled={expired} onClick={() => void act('approve')}>
              <CheckCircle2 size={14} aria-hidden />
              Evet, işlemi aç
            </Button>
          </div>
        </div>
      ) : (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button busy={busy} disabled={expired} onClick={() => void act('reject')}>
            Reddet
          </Button>
          <Button tone="primary" disabled={expired || busy} onClick={() => setConfirming(true)}>
            Onayla
          </Button>
        </div>
      )}
      {expired && (
        <p className="mt-2 text-xs text-ink-3">Onay süresi doldu; bu işlem artık açılmayacak.</p>
      )}
      {error && (
        <div className="mt-2">
          <ErrorNote message={error} />
        </div>
      )}
    </article>
  )
}

function outcomeMessage(result: BotDecision): string {
  const { label } = decisionStatus(result.status)
  const symbol = baseSymbol(result.symbol)
  if (result.status === 'executed') return `${symbol}: işlem açıldı.`
  if (result.status === 'rejected') return `${symbol}: reddedildi, işlem açılmadı.`
  const reason = explain(result.reason, result.reason)
  return `${symbol}: ${label}${reason ? ` — ${reason}` : ''}`
}

// Decision log ---------------------------------------------------------------------------

const DOT: Record<string, string> = {
  up: 'bg-up',
  down: 'bg-down',
  info: 'bg-info',
  warn: 'bg-warn',
  muted: 'bg-ink-3',
}

function LogItem({ decision, now }: { decision: BotDecision; now: number }) {
  const status = decisionStatus(decision.status)
  const reason = explain(decision.reason, decision.reason)
  return (
    <li className="relative pb-4 pl-5 last:pb-0">
      <span className="absolute left-[5px] top-2 bottom-0 w-px bg-line" aria-hidden />
      <span className={`absolute left-0 top-1.5 size-[11px] rounded-full border-2 border-panel ${DOT[status.tone]}`} aria-hidden />
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <Chip tone={status.tone}>{status.label}</Chip>
        <span className="num text-[13px] font-semibold">{baseSymbol(decision.symbol)}</span>
        {decision.direction !== 'none' && (
          <span className="text-xs text-ink-2">
            {decisionDirection(decision.direction)} · {decision.leverage}x
          </span>
        )}
        <span className="ml-auto text-[11px] text-ink-3" title={dateTime(decision.created_at)}>
          {relativeTime(decision.created_at, now)}
        </span>
      </div>
      {decision.article && (
        <p className="mt-1 line-clamp-2 text-xs text-ink-2 wrap-anywhere">{decision.article.title}</p>
      )}
      {reason && decision.status !== 'executed' && <p className="mt-1 text-xs text-ink-3 wrap-anywhere">{reason}</p>}
      <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1">
        {decision.reasoning_tr && (
          <details className="group/details min-w-0">
            <summary className="inline-flex cursor-pointer list-none items-center gap-1 text-xs text-ink-3 hover:text-ink">
              <ChevronRight size={12} className="transition-transform group-open/details:rotate-90" aria-hidden />
              Botun gerekçesi
            </summary>
            <p className="mt-1.5 rounded-md border border-line bg-base/40 p-2.5 text-xs leading-relaxed text-ink-2 wrap-anywhere">
              {decision.reasoning_tr}
            </p>
          </details>
        )}
        {decision.position_id && (
          <Link
            to={`/trade?symbol=${encodeURIComponent(baseSymbol(decision.symbol))}`}
            className="inline-flex items-center gap-1 text-xs font-semibold text-info hover:underline"
          >
            <CandlestickChart size={12} aria-hidden />
            İşlemi gör
          </Link>
        )}
      </div>
    </li>
  )
}

function DecisionLog({
  decisions,
  loading,
  error,
  now,
}: {
  decisions: BotDecision[] | null
  loading: boolean
  error: string | null
  now: number
}) {
  const [showSkipped, setShowSkipped] = useState(false)
  const all = decisions ?? []
  const skipped = all.filter((decision) => decision.status === 'skipped').length
  const shown = showSkipped ? all : all.filter((decision) => decision.status !== 'skipped')
  return (
    <Panel
      title="Bot günlüğü"
      aside={
        skipped > 0 ? (
          <button
            type="button"
            onClick={() => setShowSkipped((value) => !value)}
            className="text-xs font-semibold text-info hover:underline"
          >
            {showSkipped ? 'Atlananları gizle' : `Atlanan ${skipped} kararı göster`}
          </button>
        ) : undefined
      }
    >
      {loading && !decisions && (
        <div className="space-y-3">
          {[0, 1, 2].map((key) => (
            <Skeleton key={key} className="h-12 w-full" />
          ))}
        </div>
      )}
      <ErrorNote message={error} />
      {decisions && shown.length === 0 && (
        <p className="py-6 text-center text-[13px] text-ink-3">
          {all.length
            ? 'Bot son haberlerin hiçbirinde işlem düşünmedi; atlanan kararları yukarıdan görebilirsiniz.'
            : 'Henüz karar yok. Bot açıkken her önemli haber için ne düşündüğü burada görünür.'}
        </p>
      )}
      {shown.length > 0 && (
        <ol className="mt-1">
          {shown.map((decision) => (
            <LogItem key={decision.id} decision={decision} now={now} />
          ))}
        </ol>
      )}
    </Panel>
  )
}

// Track record ---------------------------------------------------------------------------

const TONE_TEXT: Record<Tone, string> = {
  up: 'text-up',
  down: 'text-down',
  info: 'text-info',
  warn: 'text-warn',
  muted: 'text-ink-3',
}

const VERDICT_BOX: Record<TrackRecord['verdict_level'], string> = {
  waiting: 'border-info/30 bg-info/5',
  no_edge: 'border-warn/40 bg-warn/5',
  edge: 'border-up/40 bg-up/5',
}

function TrackTable({ record }: { record: TrackRecord }) {
  const own = record.groups.find((group) => group.key === 'threshold')
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[520px] text-left text-xs">
        <thead>
          <tr className="border-b border-line text-ink-3">
            <th className="py-2 pr-3 font-medium">Haberler</th>
            {TRACK_HORIZONS.map((horizon) => (
              <th key={horizon.key} className="px-2 py-2 font-medium">
                {horizon.label} sonra
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {record.groups.map((group) => (
            <tr key={group.key}>
              <th scope="row" className="py-2 pr-3 font-medium text-ink-2">
                {group.label}
              </th>
              {TRACK_HORIZONS.map((horizon) => {
                const stats = group.horizons[horizon.key]
                return (
                  <td key={horizon.key} className="px-2 py-2 align-top" title={hitRange(stats)}>
                    <div className="num text-ink">{hitText(stats)}</div>
                    <div className={`num text-[11px] ${TONE_TEXT[returnTone(stats.avg_return)]}`}>
                      {stats.count ? `ort. ${signedPercent(stats.avg_return)}` : ''}
                    </div>
                  </td>
                )
              })}
            </tr>
          ))}
          {own && (
            <tr className="text-ink-3">
              <th scope="row" className="py-2 pr-3 font-medium">
                Karşılaştırma: aynı anlarda hep yükseliş deseydik
              </th>
              {TRACK_HORIZONS.map((horizon) => {
                const stats = own.horizons[horizon.key]
                return (
                  <td key={horizon.key} className="px-2 py-2 align-top">
                    <div className={`num text-[11px] ${TONE_TEXT[returnTone(stats.always_long_return)]}`}>
                      {stats.count ? `ort. ${signedPercent(stats.always_long_return)}` : '—'}
                    </div>
                  </td>
                )
              })}
            </tr>
          )}
        </tbody>
      </table>
    </div>
  )
}

function TrackRecent({ record }: { record: TrackRecord }) {
  if (!record.recent.length) return null
  return (
    <details className="group/details mt-3">
      <summary className="flex cursor-pointer list-none items-center gap-1.5 text-xs font-semibold text-ink-2 hover:text-ink">
        <ChevronRight size={12} className="shrink-0 transition-transform group-open/details:rotate-90" aria-hidden />
        Son {record.recent.length} haber ve sonrasında fiyat ne yaptı
      </summary>
      <ul className="mt-2 divide-y divide-line">
        {record.recent.map((item) => (
          <li key={`${item.entry_at}-${item.title}`} className="py-2">
            <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-ink-3">
              <Chip tone={item.direction === 'long' ? 'up' : 'down'}>
                {item.symbol} · {item.direction === 'long' ? 'yükseliş dedi' : 'düşüş dedi'}
              </Chip>
              <span className="num">etki {item.impact}</span>
              <span>· {item.source}</span>
              <span>· {relativeTime(item.entry_at)}</span>
            </div>
            <p className="mt-1 text-[13px] leading-snug wrap-anywhere">{item.title}</p>
            <p className="num mt-1 flex flex-wrap gap-x-3 text-[11px]">
              {TRACK_HORIZONS.map((horizon) => {
                const value = item.moves[horizon.key]
                return (
                  <span key={horizon.key} className={TONE_TEXT[returnTone(value)]}>
                    {horizon.label}: {value === null ? 'bekleniyor' : signedPercent(value)}
                  </span>
                )
              })}
            </p>
          </li>
        ))}
      </ul>
    </details>
  )
}

function TrackRecordPanel() {
  const record = useResource(api.trackRecord)
  usePolling(record.reload, 60_000)
  const data = record.data
  return (
    <Panel title="Bot ne kadar isabetli?" aside={<Scale size={15} className="text-ink-3" aria-hidden />}>
      <ErrorNote message={record.error} />
      {record.loading && !data && <Skeleton className="h-28 w-full" />}
      {data && (
        <>
          <p className={`rounded-md border px-3 py-2.5 text-[13px] leading-relaxed ${VERDICT_BOX[data.verdict_level]}`}>
            {data.verdict}
          </p>
          <p className="mt-3 text-xs leading-relaxed text-ink-2">
            Bot kurallarına uyan her haber için, botun haberi okuduğu andaki gerçek fiyat ile 1, 4 ve
            24 saat sonraki gerçek fiyat karşılaştırılır. Tabloda üstteki sayı, ücretler düşüldükten
            sonra kârlı çıkan haberlerin oranı; alttaki, işlem başına ortalama sonuç.
          </p>
          <div className="mt-3">
            <TrackTable record={data} />
          </div>
          <TrackRecent record={data} />
          <p className="mt-3 text-[11px] leading-relaxed text-ink-3">
            {data.recorded} haber kaydedildi, {data.pending} tanesinin sonucu bekleniyor. İşlem başına{' '}
            {percent(data.fee_round_trip, 2)} ücret düşülür. Kaldıraç, zarar durdur ve kâr al hesaba
            katılmaz: 3x kaldıraçla sonuç, iki yönde de üç kat olurdu. Geçmişteki sonuç geleceği
            garanti etmez.
          </p>
        </>
      )}
    </Panel>
  )
}

// Reports --------------------------------------------------------------------------------

function ReportBody({ report }: { report: BotReport }) {
  return (
    <p className="whitespace-pre-line text-[13px] leading-relaxed text-ink-2 wrap-anywhere">{report.body_tr}</p>
  )
}

function ReportsPanel() {
  const reports = useResource(() => api.reports(10))
  const { busy, error, run } = useAction()
  const list = reports.data ?? []
  const [latest, ...older] = list

  const create = async () => {
    const created = await run(() => api.createReport())
    if (created) reports.setData([created, ...list.filter((report) => report.id !== created.id)])
  }

  const period = (report: BotReport) => `${dateTime(report.period_start)} – ${dateTime(report.period_end)}`

  return (
    <Panel
      title="Raporlar"
      aside={
        <Button busy={busy} className="px-2.5 py-1 text-xs" onClick={() => void create()}>
          <FileText size={13} aria-hidden />
          Şimdi rapor oluştur
        </Button>
      }
    >
      {reports.loading && !reports.data && <Skeleton className="h-24 w-full" />}
      <ErrorNote message={reports.error ?? error} />
      {reports.data && !latest && (
        <p className="py-6 text-center text-[13px] text-ink-3">
          Henüz rapor yok. Bot her gün son 24 saatin özetini yazar; isterseniz şimdi bir tane oluşturun.
        </p>
      )}
      {latest && (
        <article className="rounded-md border border-line p-3">
          <header className="mb-2 flex flex-wrap items-center gap-2 text-[11px] text-ink-3">
            <Chip tone="info">Son rapor</Chip>
            <span className="num">{period(latest)}</span>
          </header>
          <ReportBody report={latest} />
        </article>
      )}
      {older.length > 0 && (
        <ul className="mt-3 divide-y divide-line">
          {older.map((report) => (
            <li key={report.id} className="py-2">
              <details className="group/details">
                <summary className="flex cursor-pointer list-none items-center gap-1.5 text-xs text-ink-2 hover:text-ink">
                  <ChevronRight size={12} className="shrink-0 transition-transform group-open/details:rotate-90" aria-hidden />
                  <span className="num">{period(report)}</span>
                </summary>
                <div className="mt-2 pl-4">
                  <ReportBody report={report} />
                </div>
              </details>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}

// Page -----------------------------------------------------------------------------------

export function AutopilotPage({
  risk,
  onEnvironment,
}: {
  risk: RiskProfile | null
  onEnvironment: (environment: AccountEnvironment) => void
}) {
  const now = useNow(1000)
  const settings = useResource(api.botSettings)
  const pending = useResource(() => api.decisions({ status: 'awaiting_approval', limit: 50 }))
  const log = useResource(() => api.decisions({ limit: 50 }))
  const [note, setNote] = useState<string | null>(null)
  usePolling(pending.reload)
  usePolling(log.reload)

  useEffect(() => {
    if (settings.data) onEnvironment(settings.data.environment)
  }, [settings.data, onEnvironment])

  const saved = (next: BotSettings) => settings.setData(next)
  const waiting = (pending.data ?? []).filter((decision) => decision.status === 'awaiting_approval')

  return (
    <>
      <PageHeader
        title="Otomatik Pilot"
        description="Bot canlı haberleri okur, yapay zekâ ile değerlendirir ve kurallarınıza uyan fırsatlarda Binance vadeli hesabınızda işlem açar. Her kararını gerekçesiyle burada görürsünüz."
      />
      <ErrorNote message={settings.error} />
      {settings.loading && !settings.data && <Skeleton className="h-32 w-full" />}

      {settings.data && (
        <div className="space-y-4">
          <StatusHeader settings={settings.data} onSaved={saved} />

          <Panel
            title={`Onay bekleyenler${waiting.length ? ` · ${waiting.length}` : ''}`}
            className={waiting.length ? 'border-warn/40' : ''}
          >
            {note && (
              <p role="status" className="mb-3 rounded-md bg-raised px-3 py-2 text-xs font-semibold">
                {note}
              </p>
            )}
            <ErrorNote message={pending.error} />
            {pending.loading && !pending.data && <Skeleton className="h-28 w-full" />}
            {pending.data && waiting.length === 0 && (
              <p className="py-4 text-center text-[13px] text-ink-3">
                Onayınızı bekleyen işlem yok.
                {settings.data.approval_mode === 'auto' && ' Tam otomatik modda bot size sormadan işlem açar.'}
              </p>
            )}
            <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
              {waiting.map((decision) => (
                <PendingCard
                  key={decision.id}
                  decision={decision}
                  now={now}
                  environment={settings.data?.environment}
                  onDone={(result) => {
                    setNote(outcomeMessage(result))
                    void pending.reload()
                    void log.reload()
                  }}
                />
              ))}
            </div>
          </Panel>

          <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
            <ApprovalPanel
              settings={settings.data}
              onSaved={saved}
            />
            <LimitsPanel risk={risk} />
          </div>

          <TrackRecordPanel />

          <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
            <DecisionLog decisions={log.data} loading={log.loading} error={log.error} now={now} />
            <ReportsPanel />
          </div>
        </div>
      )}
    </>
  )
}
