import {
  ArrowRight,
  Bot,
  Brain,
  CandlestickChart,
  CheckCircle2,
  Circle,
  Compass,
  FileSearch,
  KeyRound,
  Newspaper,
  OctagonAlert,
  ShieldCheck,
  TrendingUp,
} from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ClosePositionButton, closedMessage, LivePnl } from '../components/ClosePosition'
import { greeting, MarketStrip } from '../components/MarketStrip'
import {
  DirectionBadge,
  Empty,
  ErrorNote,
  Hint,
  Loading,
  ModeNotice,
  PageHeader,
  Panel,
  Stat,
  StatusLabel,
  Toggle,
} from '../components/ui'
import { api, type RiskProfile, type SystemInfo } from '../lib/api'
import {
  GLOSSARY,
  percent,
  plainSummary,
  price,
  relativeTime,
  signedUsd,
} from '../lib/format'
import {
  dismissFirstSteps,
  firstSteps,
  firstStepsDismissed,
  hasVisitedCoins,
} from '../lib/firstSteps'
import { useAction, useLiveMarks, useResource } from '../lib/hooks'

const START_ACTIONS = [
  {
    to: '/news',
    icon: Newspaper,
    title: 'Canlı haberleri izle',
    text: 'Gerçek kaynaklardan anlık kripto haberleri; yapay zekâ Türkçe özetler ve etkisini puanlar.',
  },
  {
    to: '/autopilot',
    icon: Bot,
    title: 'Otomatik Pilot',
    text: 'Bot haberlere göre işlem açsın; her işlemi size sorsun ya da kendi karar versin.',
  },
  {
    to: '/coins',
    icon: Compass,
    title: 'Bir coini incele',
    text: '15 büyük coin: gerçek fiyat, senaryolar, haberler, alarm ve düzenli alım hesabı.',
  },
  {
    to: '/bot?tab=keys',
    icon: KeyRound,
    title: 'Binance hesabını bağla',
    text: 'Adım adım: önce sanal parayla test hesabı, hazır olunca gerçek hesap.',
  },
] as const

/** Plain doors for someone who does not know where to begin. */
function StartHere() {
  return (
    <nav aria-label="Ne yapmak istiyorsunuz?" className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {START_ACTIONS.map(({ to, icon: Icon, title, text }) => (
        <Link
          key={title}
          to={to}
          className="surface surface-interactive group flex min-w-0 flex-col gap-4 p-5"
        >
          <span className="flex size-9 items-center justify-center rounded-full bg-info/[0.08] text-info ring-1 ring-info/15">
            <Icon size={16} strokeWidth={1.6} aria-hidden />
          </span>
          <span className="min-w-0 flex-1">
            <span className="flex items-center gap-1.5 text-[15px] font-medium text-ink">
              {title}
              <ArrowRight
                size={14}
                strokeWidth={1.75}
                className="text-ink-3 transition-transform duration-200 group-hover:translate-x-0.5 group-hover:text-info"
                aria-hidden
              />
            </span>
            <span className="mt-1.5 block text-[13px] leading-relaxed text-ink-3">{text}</span>
          </span>
        </Link>
      ))}
    </nav>
  )
}

function BotStatus({
  profile,
  hasKey,
  onChange,
}: {
  profile: RiskProfile
  hasKey: boolean
  onChange: (profile: RiskProfile) => void
}) {
  const { busy, error, run } = useAction()
  const stopped = profile.kill_switch_active
  const on = profile.auto_trade_enabled && !stopped

  const toggle = async (next: boolean) => {
    const { kill_switch_active: _active, kill_switch_at: _at, ...rest } = profile
    const saved = await run(() => api.saveRisk({ ...rest, auto_trade_enabled: next }))
    if (saved) onChange(saved)
  }

  const title = stopped ? 'Bot acil durumda durduruldu' : on ? 'Bot çalışıyor' : 'Bot kapalı'
  const detail = stopped
    ? 'Yeni işlem açılmıyor. Bot Ayarları sayfasından serbest bırakabilirsiniz.'
    : on
      ? 'Onaylanan sinyallerde borsa hesabınızda otomatik işlem açar.'
      : 'Sinyalleri izler ama işlem açmaz. Açmak için düğmeyi kullanın.'

  return (
    <section
      className={`rounded-lg border p-4 ${
        stopped ? 'border-down/50 bg-down/10' : on ? 'border-up/40 bg-up/5' : 'border-line bg-panel'
      }`}
    >
      <div className="flex items-center gap-3">
        {stopped ? (
          <OctagonAlert size={26} className="shrink-0 text-down" aria-hidden />
        ) : (
          <Bot size={26} className={`shrink-0 ${on ? 'text-up' : 'text-ink-3'}`} aria-hidden />
        )}
        <div className="min-w-0 flex-1">
          <h2 className="text-[15px] font-bold">{title}</h2>
          <p className="text-xs text-ink-2">{detail}</p>
        </div>
        {!stopped && (
          <Toggle
            label="Otomatik işlem"
            checked={profile.auto_trade_enabled}
            disabled={busy || (!hasKey && !profile.auto_trade_enabled)}
            onChange={(value) => void toggle(value)}
          />
        )}
      </div>
      {!hasKey && !stopped && (
        <p className="mt-2 text-xs text-warn">
          Botu açmadan önce bir borsa hesabı bağlayın.{' '}
          <Link to="/bot?tab=keys" className="underline">
            Borsa bağla
          </Link>
        </p>
      )}
      {error && (
        <div className="mt-2">
          <ErrorNote message={error} />
        </div>
      )}
    </section>
  )
}

function FirstSteps({ alerts, positions }: { alerts: number | null; positions: number | null }) {
  const [hidden, setHidden] = useState(firstStepsDismissed)
  if (hidden || alerts === null || positions === null) return null
  const steps = firstSteps({ visited: hasVisitedCoins(), alerts, positions })
  const left = steps.filter((step) => !step.done).length
  if (!left) return null
  return (
    <Panel
      title={`İlk adımlar · ${steps.length - left}/${steps.length}`}
      aside={
        <button
          type="button"
          onClick={() => {
            dismissFirstSteps()
            setHidden(true)
          }}
          className="text-xs text-ink-3 hover:text-ink"
        >
          Gizle
        </button>
      }
    >
      <ol className="space-y-3">
        {steps.map((step, index) => (
          <li key={step.title} className="flex items-start gap-3">
            {step.done ? (
              <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-up" aria-label="Tamamlandı" />
            ) : (
              <Circle size={18} className="mt-0.5 shrink-0 text-ink-3" aria-hidden />
            )}
            <div className="min-w-0 flex-1">
              <div className={`text-[13px] font-semibold ${step.done ? 'text-ink-2 line-through' : ''}`}>
                {index + 1}. {step.title}
              </div>
              <div className="text-xs text-ink-2">{step.text}</div>
            </div>
            {!step.done && (
              <Link
                to={step.to}
                className="inline-flex shrink-0 items-center gap-1 text-xs font-semibold text-info hover:underline"
              >
                {step.action}
                <ArrowRight size={12} aria-hidden />
              </Link>
            )}
          </li>
        ))}
      </ol>
    </Panel>
  )
}

function SetupGuide({ hasKey, profile }: { hasKey: boolean; profile: RiskProfile }) {
  const steps = [
    {
      done: hasKey,
      title: 'Borsa hesabınızı bağlayın',
      text: 'Yalnızca alım-satım yetkili bir API anahtarı. Para çekme yetkisi olan anahtarlar reddedilir.',
      to: '/bot?tab=keys',
      action: 'Borsa bağla',
    },
    {
      done: false,
      title: 'Risk profilinizi seçin',
      text: 'Temkinli, Dengeli ya da Agresif. Ayrıntıları sonra da değiştirebilirsiniz.',
      to: '/bot?tab=risk',
      action: 'Profil seç',
    },
    {
      done: false,
      title: 'Sinyalleri izleyin',
      text: 'Botun hangi olaya ne dediğini ve neden işlem açtığını ya da açmadığını görün.',
      to: '/signals',
      action: 'Sinyallere git',
    },
    {
      done: profile.auto_trade_enabled,
      title: 'Hazır olunca botu açın',
      text: 'Yukarıdaki düğmeyle. Acil durumda tek tıkla her şeyi kapatabilirsiniz.',
      to: null,
      action: null,
    },
  ]
  if (hasKey && profile.auto_trade_enabled) return null
  return (
    <Panel title="Başlarken">
      <ol className="space-y-3">
        {steps.map((step, index) => (
          <li key={step.title} className="flex items-start gap-3">
            {step.done ? (
              <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-up" aria-label="Tamamlandı" />
            ) : (
              <Circle size={18} className="mt-0.5 shrink-0 text-ink-3" aria-hidden />
            )}
            <div className="min-w-0 flex-1">
              <div className={`text-[13px] font-semibold ${step.done ? 'text-ink-2 line-through' : ''}`}>
                {index + 1}. {step.title}
              </div>
              <div className="text-xs text-ink-2">{step.text}</div>
            </div>
            {step.to && !step.done && (
              <Link
                to={step.to}
                className="inline-flex shrink-0 items-center gap-1 text-xs font-semibold text-info hover:underline"
              >
                {step.action}
                <ArrowRight size={12} aria-hidden />
              </Link>
            )}
          </li>
        ))}
      </ol>
    </Panel>
  )
}

function HowItWorks() {
  const steps = [
    { icon: FileSearch, title: 'Olayı yakalar', text: 'Kilit açılımı, DAO kararı, balina transferi, audit bulgusu.' },
    { icon: Brain, title: 'Yapay zekâ yorumlar', text: 'Proje belgelerini okur, olumlu mu olumsuz mu değerlendirir.' },
    { icon: TrendingUp, title: 'Fiyat onayını bekler', text: 'Fiyat aynı yönde en az %2 hareket etmeden işlem yok.' },
    { icon: ShieldCheck, title: 'Riskle işlem açar', text: 'Sermayenin en fazla %2’si, zarar durdur ve kâr al ile birlikte.' },
  ]
  return (
    <Panel title="Bot nasıl karar veriyor?">
      <ol className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {steps.map(({ icon: Icon, title, text }, index) => (
          <li key={title} className="rounded-md border border-line p-3">
            <div className="mb-1 flex items-center gap-2 text-[13px] font-semibold">
              <Icon size={15} className="text-info" aria-hidden />
              {index + 1}. {title}
            </div>
            <p className="text-xs text-ink-2">{text}</p>
          </li>
        ))}
      </ol>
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
  const pnl = useResource(api.pnl)
  const positions = useResource(api.positions)
  const signals = useResource(() => api.signals())
  const keys = useResource(api.exchangeKeys)
  const alerts = useResource(api.alerts)

  const open = positions.data?.filter((position) => position.status === 'open') ?? []
  const marks = useLiveMarks(open.length > 0)
  const [closedNote, setClosedNote] = useState<string | null>(null)
  const waiting = signals.data?.filter((signal) => signal.status === 'awaiting_confirmation').length ?? 0
  const hasKey = Boolean(keys.data?.length)
  const total = pnl.data ? Number(pnl.data.total_realized_usd) : 0

  return (
    <>
      <PageHeader
        eyebrow={new Date().toLocaleDateString('tr-TR', { weekday: 'long', day: 'numeric', month: 'long' })}
        title={greeting(new Date().getHours())}
        description="Botunuzun durumu, piyasanın nabzı ve son kararlar, tek bakışta."
      >
        <MarketStrip enabled={system?.real_prices !== false} />
      </PageHeader>
      <ModeNotice mode={system?.execution_mode} realPrices={system?.real_prices} />

      <div className="space-y-4">
        <StartHere />
        <FirstSteps
          alerts={alerts.data ? alerts.data.length : null}
          positions={positions.data ? positions.data.length : null}
        />
        {risk ? (
          <BotStatus profile={risk} hasKey={hasKey} onChange={onRiskChange} />
        ) : (
          <Loading />
        )}

        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat
            label="Toplam kâr/zarar"
            value={pnl.data ? signedUsd(total) : '—'}
            tone={total > 0 ? 'up' : total < 0 ? 'down' : undefined}
            hint="İşlem ücretleri düşülmüş"
          />
          <Stat label="Açık işlem" value={open.length} />
          <Stat
            label="Başarı oranı"
            value={pnl.data?.closed_trades ? percent(pnl.data.win_rate, 0) : '—'}
            hint={pnl.data ? `${pnl.data.closed_trades} kapanan işlem` : undefined}
          />
          <Stat label="Onay bekleyen sinyal" value={waiting} />
        </div>

        {risk && !keys.loading && <SetupGuide hasKey={hasKey} profile={risk} />}

        <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
          <Panel
            title="Son kararlar"
            aside={
              <Link to="/signals" className="text-xs text-info hover:underline">
                Tüm sinyaller
              </Link>
            }
          >
            {signals.loading && <Loading />}
            <ErrorNote message={signals.error} />
            {!signals.loading && !signals.data?.length && <Empty>Henüz sinyal yok.</Empty>}
            <ul className="divide-y divide-line">
              {signals.data?.slice(0, 5).map((signal) => (
                <li key={signal.id} className="py-2.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <DirectionBadge direction={signal.direction} />
                    <span className="num text-[13px] font-semibold">{signal.token_symbol}</span>
                    <span className="text-xs text-ink-3">{relativeTime(signal.created_at)}</span>
                    <span className="ml-auto">
                      <StatusLabel status={signal.status} direction={signal.direction} />
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-ink-2">{plainSummary(signal)}</p>
                </li>
              ))}
            </ul>
          </Panel>

          <Panel
            title="Açık işlemler"
            aside={
              <Link to="/history" className="text-xs text-info hover:underline">
                Tüm işlemler
              </Link>
            }
          >
            {positions.loading && <Loading />}
            <ErrorNote message={positions.error} />
            {closedNote && (
              <p className="mb-2 text-xs font-semibold text-ink" role="status">
                {closedNote}
              </p>
            )}
            {!positions.loading && !open.length && (
              <Empty>
                Açık işlem yok. Bot onaylanan bir sinyal bulunca ya da siz{' '}
                <Link to="/trade" className="text-info underline">
                  İşlem
                </Link>{' '}
                sayfasından elle açınca burada görünür.
              </Empty>
            )}
            <ul className="divide-y divide-line">
              {open.map((position) => (
                <li key={position.id} className="py-2.5 text-xs">
                  <div className="flex items-center gap-2">
                    <DirectionBadge direction={position.direction} />
                    <span className="num text-[13px] font-semibold">{position.symbol}</span>
                    <span className="text-ink-3">{position.venue}</span>
                    <span className="num ml-auto text-ink-2">giriş {price(position.entry_price)}</span>
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-2">
                    <Link
                      to={`/trade?symbol=${position.symbol.split('/')[0]}`}
                      className="inline-flex items-center gap-1 text-xs font-semibold text-info hover:underline"
                    >
                      <CandlestickChart size={13} aria-hidden />
                      Grafiği aç
                    </Link>
                    <LivePnl mark={marks[position.id]} />
                    <span className="ml-auto">
                      <ClosePositionButton
                        position={position}
                        onClosed={(closed, fraction) => {
                          setClosedNote(closedMessage(closed, fraction))
                          void positions.reload()
                          void pnl.reload()
                        }}
                      />
                    </span>
                  </div>
                  <div className="num mt-1 flex flex-wrap gap-x-4 text-ink-2">
                    <span>
                      Zarar durdur {price(position.stop_price)} <Hint text={GLOSSARY.stop} />
                    </span>
                    {position.tp1_price && (
                      <span>
                        Kâr al {price(position.tp1_price)}
                        {position.tp2_price ? ` / ${price(position.tp2_price)}` : ''}{' '}
                        <Hint text={GLOSSARY.takeProfit} />
                      </span>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </Panel>
        </div>

        <HowItWorks />
      </div>
    </>
  )
}
