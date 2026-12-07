import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  Clock3,
  FlaskConical,
  Gauge,
  Info,
  LoaderCircle,
  Minus,
  ShieldAlert,
  ShieldCheck,
  XCircle,
  type LucideIcon,
} from 'lucide-react'
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'
import type {
  AccountEnvironment,
  Direction,
  NewsDirection,
  RiskLevel,
  Severity,
  SignalStatus,
} from '../lib/api'
import { ENVIRONMENT_BADGE, type Tone } from '../lib/bot'
import { explain } from '../lib/format'
import { impactLabel, newsDirectionLabel, type ImpactLevel } from '../lib/news'
import { useSession } from '../lib/session'
import { Emblem } from './Emblem'

export function Panel({
  title,
  aside,
  children,
  className = '',
}: {
  title?: string
  aside?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section
      className={`surface ${className}`}
    >
      {title && (
        <header className="flex min-h-11 items-center justify-between gap-3 px-5 pt-4">
          <h2 className="text-[14px] font-medium text-ink">{title}</h2>
          {aside}
        </header>
      )}
      <div className={title ? 'px-5 pb-5 pt-3' : 'p-5'}>{children}</div>
    </section>
  )
}

// The small label above each page title says which part of the app it belongs to.
const SECTION_OF: Record<string, string> = {
  '/news': 'Piyasa · canlı akış',
  '/coins': 'Piyasa',
  '/autopilot': 'Bot',
  '/history': 'Hesabınız',
  '/bot': 'Ayarlar',
  '/trade': 'Gelişmiş araçlar',
  '/signals': 'Gelişmiş araçlar',
  '/token': 'Gelişmiş araçlar',
}

export function PageHeader({
  title,
  description,
  eyebrow,
  children,
}: {
  title: ReactNode
  description: ReactNode
  eyebrow?: ReactNode
  children?: ReactNode
}) {
  const { pathname } = useLocation()
  const section = eyebrow ?? SECTION_OF[pathname]
  return (
    <div className="mb-8 mt-2">
      {section && (
        <div className="eyebrow mb-3 flex items-center gap-2 text-info/90">
          <span aria-hidden className="h-px w-6 bg-gradient-to-r from-transparent to-info/70" />
          {section}
        </div>
      )}
      <h1 className="display text-[38px] leading-[1.02] text-ivory [text-shadow:0_2px_24px_rgb(0_0_0/0.35)] md:text-[54px]">
        {title}
      </h1>
      <p className="mt-3 max-w-2xl text-[14.5px] leading-relaxed text-ink-2">{description}</p>
      {children}
      <span aria-hidden className="mt-7 block h-px w-full bg-gradient-to-r from-info/45 via-white/[0.08] to-transparent" />
    </div>
  )
}

/** Says in plain words what the current environment means for the user's money. */
export function ModeNotice({
  mode,
  realPrices = false,
}: {
  mode: 'mock' | 'testnet' | undefined
  realPrices?: boolean
}) {
  const { environment } = useSession()
  if (!mode) return null
  if (mode === 'mock') {
    const text = realPrices
      ? 'Demo ortamındasınız: para, borsa ve bakiye sahte; gerçek para kullanılmaz. Coin İncele sayfasındaki 15 büyük coinin (BTC, ETH, SOL ve diğerleri) fiyatı gerçek piyasadan gelir; ARB, UNI, AAVE, LDO ve OP fiyatları demo amaçlıdır.'
      : 'Demo ortamındasınız: fiyatlar, borsa ve bakiye sahte. Gerçek para ya da gerçek borsa yok; her şeyi gönül rahatlığıyla deneyebilirsiniz.'
    return <Notice tone="warn" icon={FlaskConical} text={text} />
  }
  if (environment === 'live') {
    return (
      <Notice
        tone="down"
        icon={ShieldAlert}
        text="Gerçek Binance hesabınız bağlı: işlemler gerçek parayla açılır ve kâr da zarar da gerçektir. Risk limitlerinizi Bot Ayarları → Risk sekmesinden kontrol edin."
      />
    )
  }
  if (environment === 'testnet') {
    return (
      <Notice
        tone="warn"
        icon={FlaskConical}
        text="Binance Futures test hesabınız bağlı: fiyatlar gerçek piyasadan gelir, emirler test hesabına gider. Bakiye sanal, gerçek para kullanılmaz."
      />
    )
  }
  if (environment === 'none') {
    return (
      <Notice
        tone="info"
        icon={Info}
        text="Fiyatlar gerçek piyasadan gelir. İşlem açmak için önce Bot Ayarları → Borsa bağlantısı bölümünden Binance test hesabınızı bağlayın."
      />
    )
  }
  return null
}

function Notice({ tone, icon: Icon, text }: { tone: 'warn' | 'down' | 'info'; icon: LucideIcon; text: string }) {
  const style = {
    warn: 'border-white/[0.05] bg-white/[0.02] text-warn',
    down: 'border-down/30 bg-down/[0.06] text-down',
    info: 'border-white/[0.05] bg-white/[0.02] text-info',
  }[tone]
  return (
    <p
      className={`mb-6 flex items-start gap-2.5 rounded-2xl border px-4 py-3 text-[13px] leading-relaxed ${style}`}
    >
      <Icon size={15} strokeWidth={1.75} className="mt-0.5 shrink-0" aria-hidden />
      <span className="text-ink-2">{text}</span>
    </p>
  )
}

const toneChip: Record<Tone, string> = {
  up: 'text-up bg-up/10',
  down: 'text-down bg-down/10',
  info: 'text-info bg-info/10',
  warn: 'text-warn bg-warn/10',
  muted: 'text-ink-2 bg-white/[0.05]',
}

/**
 * A small rounded label in one of the shared tones. The words carry the meaning, so an
 * ``icon`` passed by older call sites is accepted but no longer drawn.
 */
export function Chip({
  tone = 'muted',
  children,
  className = '',
}: {
  tone?: Tone
  icon?: LucideIcon
  children: ReactNode
  className?: string
}) {
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[11.5px] font-medium ${toneChip[tone]} ${className}`}
    >
      {children}
    </span>
  )
}

/** Where orders go: the active key's environment, or the demo venue in mock mode. */
export function EnvironmentBadge({
  mode,
  environment,
}: {
  mode: 'mock' | 'testnet' | undefined
  environment: AccountEnvironment | null
}) {
  if (!mode) return null
  if (mode === 'mock') {
    return (
      <span className="inline-flex items-center gap-2 rounded-full border border-line px-3 py-1 text-[11px] font-medium tracking-[0.06em] text-ink-2">
        <span className="size-1.5 rounded-full bg-warn" aria-hidden />
        DEMO · SAHTE PARA
      </span>
    )
  }
  if (!environment) return null
  const { label, tone } = ENVIRONMENT_BADGE[environment]
  if (environment === 'none') {
    return (
      <Link
        to="/bot?tab=keys"
        className="inline-flex items-center gap-2 rounded-full border border-line px-3 py-1 text-[12px] font-medium text-ink-2 transition-colors hover:border-ink-3/50 hover:text-ink"
      >
        <span className="size-1.5 rounded-full bg-ink-3" aria-hidden />
        {label}
      </Link>
    )
  }
  const color = tone === 'down' ? 'border-down/50 text-down' : 'border-line text-ink-2'
  const dot = tone === 'down' ? 'bg-down' : 'bg-warn'
  return (
    <span
      className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-[11px] font-medium tracking-[0.06em] ${color}`}
    >
      <span className={`size-1.5 rounded-full ${dot}`} aria-hidden />
      {label}
    </span>
  )
}

const impactTone: Record<ImpactLevel, Tone> = { low: 'muted', medium: 'info', high: 'warn' }

export function ImpactBadge({ impact }: { impact: number | null }) {
  const label = impactLabel(impact)
  if (!label) return <Chip icon={LoaderCircle}>Analiz bekleniyor</Chip>
  return (
    <Chip tone={impactTone[label.level]} icon={Gauge}>
      <span className="num">{label.text}</span>
    </Chip>
  )
}

export function NewsDirectionBadge({ direction }: { direction: NewsDirection | 'none' | null }) {
  const text = newsDirectionLabel(direction)
  if (direction === 'long') return <Chip tone="up" icon={ArrowUpRight}>{text}</Chip>
  if (direction === 'short') return <Chip tone="down" icon={ArrowDownRight}>{text}</Chip>
  return <Chip icon={Minus}>{text}</Chip>
}

/** A grey placeholder block that keeps the layout steady while data loads. */
export function Skeleton({ className = '' }: { className?: string }) {
  return <div aria-hidden className={`shimmer rounded-lg ${className}`} />
}

export function Stat({
  label,
  value,
  hint,
  tone,
}: {
  label: string
  value: ReactNode
  hint?: ReactNode
  tone?: 'up' | 'down'
}) {
  const color = tone === 'up' ? 'text-up' : tone === 'down' ? 'text-down' : 'text-ink'
  return (
    <div className="surface px-5 py-4">
      <div className="eyebrow">{label}</div>
      <div className={`display mt-2 text-[32px] leading-none wrap-anywhere ${color}`}>{value}</div>
      {hint && <div className="mt-2 text-xs text-ink-3">{hint}</div>}
    </div>
  )
}

const directionStyle: Record<Direction, { label: string; icon: LucideIcon; className: string }> = {
  long: { label: 'LONG', icon: ArrowUpRight, className: 'text-up bg-up/10' },
  short: { label: 'SHORT', icon: ArrowDownRight, className: 'text-down bg-down/10' },
  neutral: { label: 'BİLGİ', icon: Minus, className: 'text-ink-2 bg-white/[0.05]' },
}

export function DirectionBadge({ direction }: { direction: Direction }) {
  const style = directionStyle[direction]
  const Icon = style.icon
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold tracking-[0.06em] ${style.className}`}
    >
      <Icon size={12} strokeWidth={2} aria-hidden />
      {style.label}
    </span>
  )
}

const statusStyle: Record<SignalStatus, { label: string; icon: LucideIcon; className: string }> = {
  detected: { label: 'Bilgi amaçlı', icon: Minus, className: 'text-ink-2' },
  awaiting_confirmation: { label: 'Teyit bekliyor', icon: Clock3, className: 'text-warn' },
  confirmed: { label: 'Teyit edildi', icon: CheckCircle2, className: 'text-info' },
  executed: { label: 'Emir açıldı', icon: CheckCircle2, className: 'text-up' },
  rejected: { label: 'Reddedildi', icon: XCircle, className: 'text-down' },
  expired: { label: 'Süresi doldu', icon: Clock3, className: 'text-ink-3' },
}

export function StatusLabel({ status, direction }: { status: SignalStatus; direction?: Direction }) {
  const style =
    status === 'detected' && direction && direction !== 'neutral'
      ? { label: 'Analiz ediliyor', icon: LoaderCircle, className: 'text-info' }
      : statusStyle[status]
  const Icon = style.icon
  return (
    <span className={`inline-flex items-center gap-1 text-xs font-semibold ${style.className}`}>
      <Icon size={14} aria-hidden />
      {style.label}
    </span>
  )
}

const riskStyle: Record<RiskLevel, { label: string; className: string; icon: LucideIcon }> = {
  low: { label: 'Düşük risk', className: 'text-up bg-up/10', icon: ShieldCheck },
  medium: { label: 'Orta risk', className: 'text-info bg-info/10', icon: ShieldCheck },
  high: { label: 'Yüksek risk', className: 'text-warn bg-warn/10', icon: ShieldAlert },
  critical: { label: 'Kritik risk', className: 'text-down bg-down/10', icon: ShieldAlert },
}

export function RiskBadge({ level }: { level: RiskLevel }) {
  const style = riskStyle[level]
  const Icon = style.icon
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11.5px] font-medium ${style.className}`}
    >
      <Icon size={12} strokeWidth={1.75} aria-hidden />
      {style.label}
    </span>
  )
}

const severityStyle: Record<Severity, { label: string; className: string }> = {
  info: { label: 'Bilgi', className: 'text-ink-2 bg-white/[0.05]' },
  low: { label: 'Düşük', className: 'text-info bg-info/10' },
  medium: { label: 'Orta', className: 'text-warn bg-warn/10' },
  high: { label: 'Yüksek', className: 'text-warn bg-warn/15' },
  critical: { label: 'Kritik', className: 'text-down bg-down/15' },
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  const style = severityStyle[severity]
  return (
    <span className={`rounded-full px-2 py-0.5 text-[11.5px] font-medium ${style.className}`}>
      {style.label}
    </span>
  )
}

type ButtonTone = 'primary' | 'ghost' | 'danger'

const buttonTone: Record<ButtonTone, string> = {
  primary: 'bg-ivory text-[#0b0b0c] hover:bg-white font-medium shadow-[0_1px_2px_rgb(0_0_0/0.4)]',
  ghost: 'border border-white/[0.09] text-ink hover:border-white/[0.16] hover:bg-white/[0.04]',
  danger: 'bg-down/90 text-white hover:bg-down font-medium',
}

export function Button({
  tone = 'ghost',
  busy,
  children,
  className = '',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { tone?: ButtonTone; busy?: boolean }) {
  return (
    <button
      type="button"
      {...props}
      disabled={busy || props.disabled}
      className={`inline-flex items-center justify-center gap-1.5 rounded-full px-4 py-2 text-[13px] transition-all duration-150 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-45 ${buttonTone[tone]} ${className}`}
    >
      {busy && <LoaderCircle size={14} className="animate-spin" aria-hidden />}
      {children}
    </button>
  )
}

export const inputClass =
  'w-full rounded-xl border border-white/[0.07] bg-white/[0.03] px-3.5 py-2.5 text-[13px] text-ink placeholder:text-ink-3 focus:border-info/50 focus:bg-white/[0.045] focus:outline-none focus:ring-4 focus:ring-info/10'

export function Field({
  label,
  hint,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-xs font-medium text-ink-2">{label}</span>
      <input {...props} className={inputClass} />
      {hint && <span className="mt-1 block text-[11px] text-ink-3">{hint}</span>}
    </label>
  )
}

export function Toggle({
  checked,
  onChange,
  label,
  disabled,
}: {
  checked: boolean
  onChange: (value: boolean) => void
  label: string
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative h-6 w-11 shrink-0 rounded-full transition-colors duration-200 disabled:opacity-50 ${checked ? 'bg-info' : 'bg-line'}`}
    >
      <span
        className={`absolute top-0.5 size-5 rounded-full shadow-sm transition-all duration-200 ${checked ? 'left-[22px] bg-base' : 'left-0.5 bg-ink-2'}`}
      />
    </button>
  )
}

export function ErrorNote({ message }: { message: string | null }) {
  if (!message) return null
  return (
    <p
      role="alert"
      className="flex items-start gap-2 rounded-2xl border border-down/25 bg-down/[0.06] px-4 py-3 text-[13px] text-down"
    >
      <AlertTriangle size={15} strokeWidth={1.75} className="mt-0.5 shrink-0" aria-hidden />
      {explain(message, message)}
    </p>
  )
}

/** A small "i" that explains a term on hover, focus or tap. */
export function Hint({ text, label = 'Açıklama' }: { text: string; label?: string }) {
  return (
    <span className="group/hint relative inline-flex align-middle">
      <button
        type="button"
        aria-label={`${label}: ${text}`}
        className="inline-flex text-ink-3 hover:text-ink focus:text-ink focus:outline-none"
      >
        <Info size={12} aria-hidden />
      </button>
      <span
        role="tooltip"
        className="pointer-events-none absolute bottom-full left-1/2 z-20 mb-2 hidden w-64 -translate-x-1/2 rounded-xl border border-line bg-raised px-3 py-2.5 text-[12px] font-normal leading-snug text-ink-2 shadow-2xl shadow-black/50 group-focus-within/hint:block group-hover/hint:block"
      >
        {text}
      </span>
    </span>
  )
}

/** Horizontal tabs whose choice lives in the URL, so other pages can link to a tab. */
export function Tabs<T extends string>({
  tabs,
  active,
  onChange,
}: {
  tabs: { key: T; label: string; icon?: LucideIcon }[]
  active: T
  onChange: (key: T) => void
}) {
  return (
    <div role="tablist" className="mb-6 flex gap-5 overflow-x-auto overflow-y-hidden border-b border-line">
      {tabs.map(({ key, label, icon: Icon }) => (
        <button
          key={key}
          type="button"
          role="tab"
          aria-selected={active === key}
          onClick={() => onChange(key)}
          className={`-mb-px inline-flex shrink-0 items-center gap-2 border-b px-0.5 pb-3 pt-1 text-[13.5px] transition-colors ${
            active === key
              ? 'border-ivory font-medium text-ink'
              : 'border-transparent text-ink-3 hover:text-ink'
          }`}
        >
          {Icon && <Icon size={14} strokeWidth={1.75} aria-hidden />}
          {label}
        </button>
      ))}
    </div>
  )
}

export function Loading() {
  return (
    <div role="status" className="flex items-center gap-3 py-10 text-[13px] text-ink-3">
      <Emblem size={34} pulse={false} />
      Yükleniyor
    </div>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-6 text-center text-[13px] text-ink-3">{children}</p>
}

export function Meter({
  value,
  tone,
  label,
}: {
  value: number
  tone: 'up' | 'down' | 'info' | 'warn'
  label: string
}) {
  const fill = { up: 'bg-up', down: 'bg-down', info: 'bg-info', warn: 'bg-warn' }[tone]
  const clamped = Math.max(0, Math.min(100, value))
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuenow={Math.round(clamped)}
      aria-valuemin={0}
      aria-valuemax={100}
      className="h-1 w-full overflow-hidden rounded-full bg-white/[0.06]"
    >
      <div className={`h-full rounded-full ${fill}`} style={{ width: `${clamped}%` }} />
    </div>
  )
}
