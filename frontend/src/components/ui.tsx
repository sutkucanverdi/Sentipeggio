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
import { Link } from 'react-router-dom'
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
    <section className={`rounded-lg border border-line bg-panel ${className}`}>
      {title && (
        <header className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
          <h2 className="text-[13px] font-semibold text-ink">{title}</h2>
          {aside}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  )
}

export function PageHeader({ title, description }: { title: string; description: string }) {
  return (
    <div className="mb-5">
      <h1 className="text-xl font-bold tracking-tight">{title}</h1>
      <p className="mt-1 max-w-2xl text-[13px] text-ink-2">{description}</p>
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
    warn: 'border-warn/30 bg-warn/5 text-warn',
    down: 'border-down/40 bg-down/10 text-down',
    info: 'border-info/30 bg-info/5 text-info',
  }[tone]
  return (
    <p className={`mb-4 flex items-start gap-2 rounded-md border px-3 py-2 text-[12px] ${style}`}>
      <Icon size={14} className="mt-0.5 shrink-0" aria-hidden />
      <span className="text-ink-2">{text}</span>
    </p>
  )
}

const toneChip: Record<Tone, string> = {
  up: 'text-up bg-up/10 border-up/30',
  down: 'text-down bg-down/10 border-down/30',
  info: 'text-info bg-info/10 border-info/30',
  warn: 'text-warn bg-warn/10 border-warn/30',
  muted: 'text-ink-2 bg-raised border-line',
}

/** A small rounded label in one of the shared tones. */
export function Chip({
  tone = 'muted',
  icon: Icon,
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
      className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded border px-1.5 py-0.5 text-[11px] font-semibold ${toneChip[tone]} ${className}`}
    >
      {Icon && <Icon size={12} aria-hidden />}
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
      <span className="num inline-flex items-center gap-1.5 rounded border border-warn/40 bg-warn/10 px-2 py-0.5 text-[11px] font-semibold text-warn">
        <span className="live-dot size-1.5 rounded-full bg-warn" aria-hidden />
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
        className="inline-flex items-center gap-1.5 rounded border border-line bg-raised px-2 py-0.5 text-[11px] font-semibold text-ink-2 hover:text-ink"
      >
        <span className="size-1.5 rounded-full bg-ink-3" aria-hidden />
        {label}
      </Link>
    )
  }
  const color = tone === 'down' ? 'border-down/50 bg-down/15 text-down' : 'border-warn/40 bg-warn/10 text-warn'
  const dot = tone === 'down' ? 'bg-down' : 'bg-warn'
  return (
    <span className={`num inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] font-semibold ${color}`}>
      <span className={`live-dot size-1.5 rounded-full ${dot}`} aria-hidden />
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
  return <div aria-hidden className={`animate-pulse rounded-md bg-raised ${className}`} />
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
    <div className="rounded-lg border border-line bg-panel px-4 py-3">
      <div className="text-xs text-ink-2">{label}</div>
      <div className={`num mt-1 text-[22px] font-semibold leading-tight wrap-anywhere ${color}`}>{value}</div>
      {hint && <div className="mt-1 text-xs text-ink-3">{hint}</div>}
    </div>
  )
}

const directionStyle: Record<Direction, { label: string; icon: LucideIcon; className: string }> = {
  long: { label: 'LONG', icon: ArrowUpRight, className: 'text-up bg-up/10 border-up/30' },
  short: { label: 'SHORT', icon: ArrowDownRight, className: 'text-down bg-down/10 border-down/30' },
  neutral: { label: 'BİLGİ', icon: Minus, className: 'text-ink-2 bg-raised border-line' },
}

export function DirectionBadge({ direction }: { direction: Direction }) {
  const style = directionStyle[direction]
  const Icon = style.icon
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-bold ${style.className}`}
    >
      <Icon size={13} aria-hidden />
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
  low: { label: 'Düşük risk', className: 'text-up border-up/30', icon: ShieldCheck },
  medium: { label: 'Orta risk', className: 'text-info border-info/30', icon: ShieldCheck },
  high: { label: 'Yüksek risk', className: 'text-warn border-warn/30', icon: ShieldAlert },
  critical: { label: 'Kritik risk', className: 'text-down border-down/30', icon: ShieldAlert },
}

export function RiskBadge({ level }: { level: RiskLevel }) {
  const style = riskStyle[level]
  const Icon = style.icon
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-semibold ${style.className}`}
    >
      <Icon size={13} aria-hidden />
      {style.label}
    </span>
  )
}

const severityStyle: Record<Severity, { label: string; className: string }> = {
  info: { label: 'Bilgi', className: 'text-ink-2 border-line' },
  low: { label: 'Düşük', className: 'text-info border-info/30' },
  medium: { label: 'Orta', className: 'text-warn border-warn/30' },
  high: { label: 'Yüksek', className: 'text-warn border-warn/50 bg-warn/10' },
  critical: { label: 'Kritik', className: 'text-down border-down/40 bg-down/10' },
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  const style = severityStyle[severity]
  return (
    <span className={`rounded border px-1.5 py-0.5 text-[11px] font-semibold ${style.className}`}>
      {style.label}
    </span>
  )
}

type ButtonTone = 'primary' | 'ghost' | 'danger'

const buttonTone: Record<ButtonTone, string> = {
  primary: 'bg-info text-base hover:bg-info/85 font-semibold',
  ghost: 'border border-line text-ink hover:bg-raised',
  danger: 'bg-down text-white hover:bg-down/85 font-semibold',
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
      className={`inline-flex items-center justify-center gap-1.5 rounded-md px-3 py-1.5 text-[13px] transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${buttonTone[tone]} ${className}`}
    >
      {busy && <LoaderCircle size={14} className="animate-spin" aria-hidden />}
      {children}
    </button>
  )
}

export const inputClass =
  'w-full rounded-md border border-line bg-base px-2.5 py-1.5 text-[13px] text-ink placeholder:text-ink-3 focus:border-info focus:outline-none'

export function Field({
  label,
  hint,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs text-ink-2">{label}</span>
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
      className={`relative h-6 w-11 shrink-0 rounded-full transition-colors disabled:opacity-50 ${checked ? 'bg-up' : 'bg-line'}`}
    >
      <span
        className={`absolute top-0.5 size-5 rounded-full bg-white transition-all ${checked ? 'left-[22px]' : 'left-0.5'}`}
      />
    </button>
  )
}

export function ErrorNote({ message }: { message: string | null }) {
  if (!message) return null
  return (
    <p
      role="alert"
      className="flex items-start gap-1.5 rounded-md border border-down/30 bg-down/10 px-3 py-2 text-[13px] text-down"
    >
      <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden />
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
        className="pointer-events-none absolute bottom-full left-1/2 z-20 mb-1.5 hidden w-60 -translate-x-1/2 rounded-md border border-line bg-raised px-2.5 py-2 text-[11px] font-normal leading-snug text-ink-2 shadow-lg group-focus-within/hint:block group-hover/hint:block"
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
    <div role="tablist" className="mb-4 flex gap-1 overflow-x-auto overflow-y-hidden border-b border-line">
      {tabs.map(({ key, label, icon: Icon }) => (
        <button
          key={key}
          type="button"
          role="tab"
          aria-selected={active === key}
          onClick={() => onChange(key)}
          className={`-mb-px inline-flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-[13px] transition-colors ${
            active === key
              ? 'border-info font-semibold text-ink'
              : 'border-transparent text-ink-2 hover:text-ink'
          }`}
        >
          {Icon && <Icon size={14} aria-hidden />}
          {label}
        </button>
      ))}
    </div>
  )
}

export function Loading() {
  return (
    <div className="flex items-center gap-2 py-10 text-[13px] text-ink-2">
      <LoaderCircle size={16} className="animate-spin" aria-hidden />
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
      className="h-1.5 w-full overflow-hidden rounded-full bg-raised"
    >
      <div className={`h-full rounded-full ${fill}`} style={{ width: `${clamped}%` }} />
    </div>
  )
}
