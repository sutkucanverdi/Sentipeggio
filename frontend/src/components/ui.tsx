import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  Clock3,
  LoaderCircle,
  Minus,
  ShieldAlert,
  ShieldCheck,
  XCircle,
  type LucideIcon,
} from 'lucide-react'
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode } from 'react'
import type { Direction, RiskLevel, Severity, SignalStatus } from '../lib/api'
import { explain } from '../lib/format'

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
      <div className={`num mt-1 text-[22px] font-semibold leading-tight ${color}`}>{value}</div>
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

export function StatusLabel({ status }: { status: SignalStatus }) {
  const style = statusStyle[status]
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
