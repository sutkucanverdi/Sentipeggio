import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  Clock3,
  FlaskConical,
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
import { LogoMark } from './Logo'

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
    <section className={`surface min-w-0 ${className}`}>
      {title && (
        <header className="flex min-h-10 items-center justify-between gap-3 border-b border-line px-4 py-2">
          <h2 className="text-[13px] font-semibold text-ink">{title}</h2>
          {aside}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  )
}

export function PageHeader({
  title,
  description,
  children,
}: {
  title: ReactNode
  description?: ReactNode
  children?: ReactNode
}) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        <h1 className="text-[20px] font-semibold leading-tight tracking-[-0.01em] text-ivory">{title}</h1>
        {description && <p className="mt-1 max-w-3xl text-[13px] leading-relaxed text-ink-2">{description}</p>}
      </div>
      {children}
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
  // A test account needs no banner: the status bar already says so on every page.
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
    warn: 'border-l-warn text-warn',
    down: 'border-l-down text-down',
    info: 'border-l-info text-info',
  }[tone]
  return (
    <p
      className={`mb-5 flex items-start gap-2.5 border border-l-[3px] border-line bg-panel px-3.5 py-2.5 text-[13px] leading-relaxed ${style}`}
    >
      <Icon size={15} strokeWidth={1.75} className="mt-0.5 shrink-0" aria-hidden />
      <span className="text-ink-2">{text}</span>
    </p>
  )
}

const toneChip: Record<Tone, string> = {
  up: 'text-up bg-up/12',
  down: 'text-down bg-down/12',
  info: 'text-info bg-info/12',
  warn: 'text-warn bg-warn/12',
  muted: 'text-ink-2 bg-raised',
}

/**
 * A small label in one of the shared tones. The words carry the meaning, so an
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
      className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-sm px-1.5 py-px text-[11.5px] font-medium ${toneChip[tone]} ${className}`}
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
  if (mode === 'mock') return <EnvironmentLabel dot="bg-warn">Demo · sahte para</EnvironmentLabel>
  if (!environment) return null
  const { label, tone } = ENVIRONMENT_BADGE[environment]
  if (environment === 'none') {
    return (
      <Link to="/bot?tab=keys" className="hover:underline">
        <EnvironmentLabel dot="bg-ink-3">{label}</EnvironmentLabel>
      </Link>
    )
  }
  return (
    <EnvironmentLabel dot={tone === 'down' ? 'bg-down' : 'bg-warn'} className={tone === 'down' ? 'font-semibold text-down' : ''}>
      {label}
    </EnvironmentLabel>
  )
}

function EnvironmentLabel({ dot, className = 'text-ink-2', children }: { dot: string; className?: string; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap text-[12px] ${className || 'text-ink-2'}`}>
      <span className={`size-2 rounded-[1px] ${dot}`} aria-hidden />
      {children}
    </span>
  )
}

const impactText: Record<ImpactLevel, string> = { low: 'text-ink-3', medium: 'text-ink-2', high: 'text-warn' }

/** Ten steps that climb like a scale; the lit ones show the impact out of 100. */
export function ImpactSteps({ value, threshold }: { value: number; threshold?: number }) {
  const lit = Math.round(value / 10)
  const passes = threshold === undefined ? value >= 70 : value >= threshold
  return (
    <span aria-hidden className="inline-flex h-3 items-end gap-px">
      {Array.from({ length: 10 }, (_, index) => (
        <span
          key={index}
          className={`w-[3px] ${index < lit ? (passes ? 'bg-warn' : 'bg-ink-2') : 'bg-line'}`}
          style={{ height: `${30 + index * 7.7}%` }}
        />
      ))}
    </span>
  )
}

export function ImpactBadge({ impact }: { impact: number | null }) {
  const label = impactLabel(impact)
  if (!label || impact === null) return <span className="text-[11.5px] text-ink-3">Analiz bekleniyor</span>
  return (
    <span className="num inline-flex items-center gap-1.5 whitespace-nowrap text-[11.5px] font-medium">
      <ImpactSteps value={impact} />
      <span className={impactText[label.level]}>{label.text}</span>
    </span>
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
  return <div aria-hidden className={`shimmer rounded-sm ${className}`} />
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
  const color = tone === 'up' ? 'text-up' : tone === 'down' ? 'text-down' : 'text-ivory'
  return (
    <div className="min-w-0 bg-panel px-4 py-3">
      <div className="text-[12px] text-ink-2">{label}</div>
      <div className={`num mt-0.5 text-[20px] font-semibold leading-tight wrap-anywhere ${color}`}>{value}</div>
      {hint && <div className="mt-0.5 text-[12px] text-ink-3">{hint}</div>}
    </div>
  )
}

/** Figures side by side in one ruled box. */
export function StatRow({ children }: { children: ReactNode }) {
  return (
    <div className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line lg:grid-cols-4">
      {children}
    </div>
  )
}

const directionStyle: Record<Direction, { label: string; icon: LucideIcon; className: string }> = {
  long: { label: 'Long', icon: ArrowUpRight, className: 'text-up bg-up/10' },
  short: { label: 'Short', icon: ArrowDownRight, className: 'text-down bg-down/10' },
  neutral: { label: 'Bilgi', icon: Minus, className: 'text-ink-2 bg-raised' },
}

export function DirectionBadge({ direction }: { direction: Direction }) {
  const style = directionStyle[direction]
  const Icon = style.icon
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-sm px-1.5 py-px text-[11.5px] font-medium ${style.className}`}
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
      className={`inline-flex items-center gap-1 rounded-sm px-1.5 py-px text-[11.5px] font-medium ${style.className}`}
    >
      <Icon size={12} strokeWidth={1.75} aria-hidden />
      {style.label}
    </span>
  )
}

const severityStyle: Record<Severity, { label: string; className: string }> = {
  info: { label: 'Bilgi', className: 'text-ink-2 bg-raised' },
  low: { label: 'Düşük', className: 'text-info bg-info/10' },
  medium: { label: 'Orta', className: 'text-warn bg-warn/10' },
  high: { label: 'Yüksek', className: 'text-warn bg-warn/15' },
  critical: { label: 'Kritik', className: 'text-down bg-down/15' },
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  const style = severityStyle[severity]
  return (
    <span className={`rounded-sm px-1.5 py-px text-[11.5px] font-medium ${style.className}`}>
      {style.label}
    </span>
  )
}

type ButtonTone = 'primary' | 'ghost' | 'danger'

const buttonTone: Record<ButtonTone, string> = {
  primary: 'border border-info bg-info font-medium text-[color:var(--color-base)] hover:border-info/85 hover:bg-info/85',
  ghost: 'border border-line bg-raised text-ink hover:border-ink-3/60',
  danger: 'border border-down/60 bg-down/12 font-medium text-down hover:bg-down/20',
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
      className={`inline-flex items-center justify-center gap-1.5 rounded-md px-3 py-1.5 text-[13px] disabled:cursor-not-allowed disabled:opacity-45 ${buttonTone[tone]} ${className}`}
    >
      {busy && <LoaderCircle size={14} className="animate-spin" aria-hidden />}
      {children}
    </button>
  )
}

export const inputClass =
  'w-full rounded-md border border-line bg-base px-3 py-2 text-[13px] text-ink placeholder:text-ink-3 hover:border-ink-3/60 focus:border-info focus:outline-none'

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
      className={`relative h-[22px] w-10 shrink-0 rounded-md border disabled:opacity-50 ${checked ? 'border-info bg-info' : 'border-ink-3 bg-base'}`}
    >
      <span
        className={`absolute top-0.5 size-4 rounded-sm transition-[left] duration-100 ${checked ? 'left-5 bg-base' : 'left-0.5 bg-ink-3'}`}
      />
    </button>
  )
}

export function ErrorNote({ message }: { message: string | null }) {
  if (!message) return null
  return (
    <p
      role="alert"
      className="flex items-start gap-2 border border-l-[3px] border-line border-l-down bg-panel px-3.5 py-2.5 text-[13px] text-down"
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
        className="pointer-events-none absolute bottom-full left-1/2 z-20 mb-2 hidden w-64 -translate-x-1/2 rounded-md border border-line bg-raised px-3 py-2 text-[12px] font-normal leading-snug text-ink group-focus-within/hint:block group-hover/hint:block"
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
    <div role="tablist" className="mb-4 flex gap-5 overflow-x-auto overflow-y-hidden border-b border-line">
      {tabs.map(({ key, label, icon: Icon }) => (
        <button
          key={key}
          type="button"
          role="tab"
          aria-selected={active === key}
          onClick={() => onChange(key)}
          className={`-mb-px inline-flex shrink-0 items-center gap-2 border-b-2 px-0.5 pb-2 pt-1 text-[13px] ${
            active === key
              ? 'border-info font-medium text-ink'
              : 'border-transparent text-ink-2 hover:text-ink'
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
    <div role="status" className="flex items-center gap-2.5 py-6 text-[13px] text-ink-3">
      <LogoMark size={18} decorative playing />
      Yükleniyor
    </div>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-3 text-[13px] text-ink-3">{children}</p>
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
      className="h-1.5 w-full overflow-hidden bg-raised"
    >
      <div className={`h-full ${fill}`} style={{ width: `${clamped}%` }} />
    </div>
  )
}
