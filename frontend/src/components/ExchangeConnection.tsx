import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ChevronRight,
  ExternalLink,
  FlaskConical,
  KeyRound,
  Landmark,
  Lock,
  Plug,
  Plus,
  ShieldCheck,
  Trash2,
} from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import {
  ApiError,
  api,
  liveTradingEnabled,
  type ExchangeAccount,
  type ExchangeId,
  type ExchangeKey,
  type KeyEnvironment,
} from '../lib/api'
import { ENVIRONMENT_BADGE, WIZARD_STEPS, wizardIssues, type WizardState, type WizardStep } from '../lib/bot'
import { amount, dateTime, explain, price, signedUsd, usd } from '../lib/format'
import { useAction, useResource } from '../lib/hooks'
import { announceKeysChanged, useSession } from '../lib/session'
import { Button, Chip, Empty, ErrorNote, Field, Hint, Panel } from './ui'
import { Select } from './Select'

const TESTNET_URL = 'https://demo.binance.com/en/my/settings/api-management'
const LIVE_API_URL = 'https://www.binance.com/en/my/settings/api-management'

const EXCHANGE_NAME: Record<ExchangeId, string> = {
  binance: 'Binance',
  bybit: 'Bybit',
  okx: 'OKX',
  gate: 'Gate.io',
}

function EnvChip({ environment }: { environment: KeyEnvironment | undefined }) {
  const { label, tone } = ENVIRONMENT_BADGE[environment ?? 'testnet']
  return <Chip tone={tone}>{label}</Chip>
}

/** "Sunucuya ulaşılamıyor" style Turkish text for a failed request, code or message. */
function failureText(cause: unknown): string {
  if (cause instanceof ApiError) return explain(cause.code, '') || cause.message
  return cause instanceof Error ? cause.message : 'Beklenmeyen hata'
}

// Account check --------------------------------------------------------------------------

function AccountSummary({ account }: { account: ExchangeAccount }) {
  return (
    <div className="rounded-md border border-up/30 bg-up/5 p-3">
      <p className="flex items-center gap-1.5 text-[13px] font-semibold text-up">
        <CheckCircle2 size={15} aria-hidden />
        Bağlantı çalışıyor
      </p>
      <dl className="mt-2 grid grid-cols-2 gap-2">
        <div className="min-w-0">
          <dt className="text-[11px] text-ink-2">Toplam bakiye</dt>
          <dd className="num text-[15px] font-semibold wrap-anywhere">{usd(account.equity_usdt)} USDT</dd>
        </div>
        <div className="min-w-0">
          <dt className="text-[11px] text-ink-2">Kullanılabilir</dt>
          <dd className="num text-[15px] font-semibold wrap-anywhere">{usd(account.available_usdt)} USDT</dd>
        </div>
      </dl>
      <div className="mt-3">
        <div className="text-[11px] text-ink-2">Açık pozisyonlar ({account.positions.length})</div>
        {account.positions.length === 0 ? (
          <p className="mt-1 text-xs text-ink-3">Borsada açık pozisyon yok.</p>
        ) : (
          <ul className="mt-1 divide-y divide-line rounded-md border border-line">
            {account.positions.map((position) => {
              const pnl = Number(position.unrealized_pnl ?? 0)
              return (
                <li key={`${position.symbol}-${position.side}`} className="flex flex-wrap items-center gap-x-3 gap-y-0.5 px-2.5 py-1.5 text-xs">
                  <span className="num font-semibold">{position.symbol}</span>
                  <span className={position.side.toLowerCase().includes('short') || position.side.toLowerCase() === 'sell' ? 'text-down' : 'text-up'}>
                    {position.side}
                  </span>
                  <span className="num text-ink-2">{amount(position.contracts)} adet</span>
                  <span className="num text-ink-2">giriş {price(position.entry_price)}</span>
                  <span className={`num ml-auto font-semibold ${pnl > 0 ? 'text-up' : pnl < 0 ? 'text-down' : 'text-ink-2'}`}>
                    {signedUsd(position.unrealized_pnl)}
                  </span>
                </li>
              )
            })}
          </ul>
        )}
      </div>
      <p className="mt-2 text-[11px] text-ink-3">Kontrol: {dateTime(account.checked_at)}</p>
    </div>
  )
}

function useAccountCheck() {
  const [busy, setBusy] = useState(false)
  const [account, setAccount] = useState<ExchangeAccount | null>(null)
  const [error, setError] = useState<string | null>(null)
  const check = async (id: string) => {
    setBusy(true)
    setError(null)
    setAccount(null)
    try {
      setAccount(await api.exchangeAccount(id))
    } catch (cause) {
      setError(failureText(cause))
    } finally {
      setBusy(false)
    }
  }
  return { busy, account, error, check }
}

function AccountCheck({ keyId, autoLabel = 'Bağlantıyı test et' }: { keyId: string; autoLabel?: string }) {
  const { busy, account, error, check } = useAccountCheck()
  return (
    <div className="space-y-2">
      <Button tone={account ? 'ghost' : 'primary'} busy={busy} onClick={() => void check(keyId)}>
        <Plug size={14} aria-hidden />
        {account ? 'Yeniden test et' : autoLabel}
      </Button>
      {account && <AccountSummary account={account} />}
      {error && (
        <p role="alert" className="rounded-md border border-down/30 bg-down/10 px-3 py-2 text-[13px] text-down">
          {error}
        </p>
      )}
    </div>
  )
}

// Saved keys -----------------------------------------------------------------------------

function SavedKey({ item, onDeleted }: { item: ExchangeKey; onDeleted: () => void }) {
  const [open, setOpen] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const { busy, error, run } = useAction()

  const remove = async () => {
    const done = await run(async () => {
      await api.deleteExchangeKey(item.id)
      return true
    })
    setConfirming(false)
    if (done) {
      announceKeysChanged()
      onDeleted()
    }
  }

  return (
    <li className="px-3 py-2.5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <span className="text-[13px] font-semibold">{EXCHANGE_NAME[item.exchange] ?? item.exchange}</span>
        <EnvChip environment={item.environment} />
        {!item.is_active && <Chip>Pasif</Chip>}
        <span className="num min-w-0 flex-1 basis-40 truncate text-xs text-ink-2">
          {item.label} · {item.key_preview}
        </span>
        <span className={`text-xs ${item.permissions.verified ? 'text-up' : 'text-warn'}`}>
          {item.permissions.verified ? 'Yetkileri doğrulandı' : 'Yetkileri okunamıyor'}
          {!item.permissions.verified && (
            <Hint text="Bağlantı çalışıyor. Test ortamı anahtarın yetkilerini bildirmediği için para çekme yetkisi ayrıca denetlenemiyor; test hesabında sanal para olduğundan sorun değildir." />
          )}
        </span>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => setOpen((value) => !value)}
          aria-expanded={open}
          className="inline-flex items-center gap-1 text-xs font-semibold text-info hover:underline"
        >
          <ChevronRight size={12} className={`transition-transform ${open ? 'rotate-90' : ''}`} aria-hidden />
          Bakiye ve pozisyonlar
        </button>
        <span className="ml-auto flex items-center gap-2">
          {confirming ? (
            <>
              <span className="text-xs text-ink-2">Bağlantı silinsin mi?</span>
              <Button className="px-2 py-1 text-xs" onClick={() => setConfirming(false)}>
                Vazgeç
              </Button>
              <Button tone="danger" className="px-2 py-1 text-xs" busy={busy} onClick={() => void remove()}>
                Sil
              </Button>
            </>
          ) : (
            <button
              type="button"
              aria-label={`${item.label} anahtarını sil`}
              className="inline-flex items-center gap-1 text-xs text-ink-3 hover:text-down"
              onClick={() => setConfirming(true)}
            >
              <Trash2 size={13} aria-hidden />
              Sil
            </button>
          )}
        </span>
      </div>
      {open && (
        <div className="mt-2">
          <AccountCheck keyId={item.id} />
        </div>
      )}
      {error && (
        <div className="mt-2">
          <ErrorNote message={error} />
        </div>
      )}
    </li>
  )
}

// Wizard ---------------------------------------------------------------------------------

const STEP_LABEL: Record<WizardStep, string> = {
  environment: 'Hesap türü',
  prepare: 'API anahtarı',
  keys: 'Anahtarı girin',
  test: 'Test',
}

function Stepper({ current }: { current: WizardStep }) {
  const index = WIZARD_STEPS.indexOf(current)
  return (
    <ol className="mb-4 flex items-center gap-1.5" aria-label="Adımlar">
      {WIZARD_STEPS.map((step, position) => {
        const done = position < index
        const active = position === index
        return (
          <li key={step} className="flex min-w-0 flex-1 items-center gap-1.5" aria-current={active ? 'step' : undefined}>
            <span
              className={`num flex size-6 shrink-0 items-center justify-center rounded-sm text-[11px] font-bold ${
                done ? 'bg-up text-[color:var(--color-base)]' : active ? 'bg-info text-[color:var(--color-base)]' : 'bg-raised text-ink-3'
              }`}
            >
              {done ? <CheckCircle2 size={13} aria-hidden /> : position + 1}
            </span>
            <span className={`hidden truncate text-xs sm:inline ${active ? 'font-semibold text-ink' : 'text-ink-3'}`}>
              {STEP_LABEL[step]}
            </span>
            {position < WIZARD_STEPS.length - 1 && <span className="h-px min-w-2 flex-1 bg-line" aria-hidden />}
          </li>
        )
      })}
    </ol>
  )
}

function Choice({
  selected,
  disabled,
  onSelect,
  icon,
  title,
  badge,
  children,
}: {
  selected: boolean
  disabled?: boolean
  onSelect: () => void
  icon: ReactNode
  title: string
  badge?: ReactNode
  children: ReactNode
}) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      aria-disabled={disabled}
      onClick={() => !disabled && onSelect()}
      className={`min-w-0 rounded-lg border p-3 text-left transition-colors ${
        disabled
          ? 'cursor-not-allowed border-line opacity-60'
          : selected
            ? 'border-info/60 bg-info/[0.06]'
            : 'border-line hover:border-ink-3/40'
      }`}
    >
      <span className="flex flex-wrap items-center gap-1.5 text-[13px] font-semibold">
        {icon}
        {title}
        {badge}
      </span>
      <span className="mt-1 block text-xs leading-snug text-ink-2">{children}</span>
    </button>
  )
}

function Instruction({ n, children }: { n: number; children: ReactNode }) {
  return (
    <li className="flex items-start gap-2.5">
      <span className="num mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-sm bg-raised text-[11px] font-bold text-ink-2">
        {n}
      </span>
      <span className="min-w-0 text-[13px] leading-relaxed text-ink-2">{children}</span>
    </li>
  )
}

function Check({
  checked,
  onChange,
  children,
}: {
  checked: boolean
  onChange: (value: boolean) => void
  children: ReactNode
}) {
  return (
    <label className="flex cursor-pointer items-start gap-2 text-[13px]">
      <input
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        className="mt-0.5 size-4 shrink-0 accent-[var(--color-info)]"
      />
      <span className="min-w-0">{children}</span>
    </label>
  )
}

const strong = (text: string) => <span className="font-semibold text-ink">{text}</span>

function TestnetSteps() {
  return (
    <ol className="space-y-2.5">
      <Instruction n={1}>
        <a href={TESTNET_URL} target="_blank" rel="noopener noreferrer" className="font-semibold text-info hover:underline">
          demo.binance.com
          <ExternalLink size={11} className="ml-0.5 inline" aria-hidden />
        </a>{' '}
        adresini açın ve Binance hesabınızla giriş yapın. Bu, Binance'in sanal parayla işlem ortamıdır (Demo
        Trading); hesabınıza kendiliğinden sanal USDT yüklenir.
      </Instruction>
      <Instruction n={2}>
        {strong('API Management')} sayfasında {strong('Create API')} düğmesine basın ve {strong('System generated')}{' '}
        türünü seçin.
      </Instruction>
      <Instruction n={3}>
        Ekrana gelen {strong('API Key')} ve {strong('Secret Key')} değerlerini kopyalayın; Secret Key yalnızca bir kez
        gösterilir.
      </Instruction>
      <Instruction n={4}>
        {strong('Enable Futures')} izninin açık olduğundan emin olun. Demo hesapta para çekme yoktur. Aşağıdaki
        kutuları işaretleyip devam edin.
      </Instruction>
    </ol>
  )
}

function LiveSteps() {
  return (
    <ol className="space-y-2.5">
      <Instruction n={1}>
        binance.com'da oturum açın ve{' '}
        <a href={LIVE_API_URL} target="_blank" rel="noopener noreferrer" className="font-semibold text-info hover:underline">
          API Yönetimi
          <ExternalLink size={11} className="ml-0.5 inline" aria-hidden />
        </a>{' '}
        sayfasını açın (Profil → Hesap → API Yönetimi).
      </Instruction>
      <Instruction n={2}>
        {strong('API Oluştur')} → {strong('Sistem tarafından oluşturulan')} seçin, anahtara bir ad verin ve güvenlik
        doğrulamasını tamamlayın.
      </Instruction>
      <Instruction n={3}>
        Anahtarı düzenleyin ve {strong('Vadeli İşlemleri Etkinleştir')} (Enable Futures) kutusunu işaretleyin. Binance
        bunun için önce bir vadeli işlem hesabı açmanızı isteyebilir.
      </Instruction>
      <Instruction n={4}>
        {strong('Para Çekmeyi Etkinleştir')} (Enable Withdrawals) mutlaka {strong('KAPALI')} kalsın. Para çekme izni
        olan anahtarlar reddedilir.
      </Instruction>
      <Instruction n={5}>
        {strong('Yalnızca güvenilir IP adreslerine erişimi kısıtla')} seçeneğini açın ve bu uygulamanın çalıştığı
        sunucunun IP adresini ekleyin. Böylece anahtar çalınsa bile başka yerden kullanılamaz.
      </Instruction>
      <Instruction n={6}>
        Kaydedin; {strong('API Key')} ve {strong('Secret Key')} değerlerini kopyalayın.
      </Instruction>
    </ol>
  )
}

const EMPTY: Omit<WizardState, 'liveAllowed'> = {
  environment: 'testnet',
  futuresEnabled: false,
  withdrawalsOff: false,
  ipRestricted: false,
  apiKey: '',
  apiSecret: '',
}

function BinanceWizard({ onCreated }: { onCreated: () => void }) {
  const { system } = useSession()
  const liveAllowed = liveTradingEnabled(system)
  const [step, setStep] = useState<WizardStep>('environment')
  const [form, setForm] = useState(EMPTY)
  const [label, setLabel] = useState('')
  const [created, setCreated] = useState<ExchangeKey | null>(null)
  const [tried, setTried] = useState(false)
  const { busy, error, run, setError } = useAction()

  const state: WizardState = { ...form, liveAllowed }
  const issues = wizardIssues(step, state)
  const live = form.environment === 'live'
  const set = (patch: Partial<typeof form>) => setForm((current) => ({ ...current, ...patch }))

  const go = (next: WizardStep) => {
    setTried(false)
    setError(null)
    setStep(next)
  }
  const forward = (next: WizardStep) => {
    setTried(true)
    if (!issues.length) go(next)
  }

  const save = async (event: FormEvent) => {
    event.preventDefault()
    setTried(true)
    if (issues.length || !form.environment) return
    const environment = form.environment
    const result = await run(() =>
      api.addExchangeKey({
        exchange: 'binance',
        label: label.trim() || (environment === 'live' ? 'binance-gercek' : 'binance-test'),
        api_key: form.apiKey.trim(),
        api_secret: form.apiSecret.trim(),
        environment,
      }),
    )
    // The secret never stays in the page once it has been sent.
    set({ apiKey: '', apiSecret: '' })
    // The fields were emptied on purpose, so they are not flagged as missing.
    setTried(false)
    if (result) {
      setCreated(result)
      announceKeysChanged()
      onCreated()
      go('test')
    }
  }

  const restart = () => {
    setForm(EMPTY)
    setLabel('')
    setCreated(null)
    go('environment')
  }

  return (
    <Panel title="Binance Futures hesabını bağla">
      <Stepper current={step} />

      {step === 'environment' && (
        <div>
          <p className="mb-3 text-[13px] text-ink-2">Bot hangi hesapta işlem yapsın?</p>
          <div role="radiogroup" aria-label="Hesap türü" className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <Choice
              selected={form.environment === 'testnet'}
              onSelect={() => set({ environment: 'testnet' })}
              icon={<FlaskConical size={15} className="text-warn" aria-hidden />}
              title="Test hesabı"
              badge={<Chip tone="up">Önerilen</Chip>}
            >
              Binance Demo Trading · gerçek fiyatlar, sanal para. Botu risksiz tanımak için önce burada başlayın.
            </Choice>
            <Choice
              selected={form.environment === 'live'}
              disabled={!liveAllowed}
              onSelect={() => set({ environment: 'live' })}
              icon={<Landmark size={15} className="text-down" aria-hidden />}
              title="Gerçek hesap"
              badge={!liveAllowed ? <Chip icon={Lock}>Kapalı</Chip> : <Chip tone="down">Gerçek para</Chip>}
            >
              {liveAllowed
                ? 'binance.com hesabınız. İşlemler gerçek parayla açılır; kâr da zarar da gerçektir.'
                : 'Bu sunucuda gerçek para ile işlem kapalı. Yönetici canlı işlemi açana kadar yalnızca test hesabı bağlanabilir.'}
            </Choice>
          </div>
          <WizardIssues show={tried} issues={issues} />
          <div className="mt-4 flex justify-end">
            <Button tone="primary" onClick={() => forward('prepare')}>
              Devam
              <ArrowRight size={14} aria-hidden />
            </Button>
          </div>
        </div>
      )}

      {step === 'prepare' && (
        <div>
          <p className="mb-3 flex items-center gap-2 text-[13px] font-semibold">
            <KeyRound size={15} className="text-info" aria-hidden />
            {live ? 'Gerçek hesapta API anahtarı oluşturun' : 'Test hesabında API anahtarı oluşturun'}
          </p>
          {live ? <LiveSteps /> : <TestnetSteps />}
          <div className="mt-4 space-y-2 rounded-md border border-line bg-base/40 p-3">
            <Check checked={form.futuresEnabled} onChange={(value) => set({ futuresEnabled: value })}>
              Anahtarda {strong('vadeli işlem (Futures)')} izni açık.
            </Check>
            <Check checked={form.withdrawalsOff} onChange={(value) => set({ withdrawalsOff: value })}>
              {strong('Para çekme')} izni kapalı.
            </Check>
            {live && (
              <Check checked={form.ipRestricted} onChange={(value) => set({ ipRestricted: value })}>
                Anahtara {strong('IP kısıtlaması')} ekledim.
              </Check>
            )}
          </div>
          <WizardIssues show={tried} issues={issues} />
          <div className="mt-4 flex justify-between gap-2">
            <Button onClick={() => go('environment')}>
              <ArrowLeft size={14} aria-hidden />
              Geri
            </Button>
            <Button tone="primary" onClick={() => forward('keys')}>
              Devam
              <ArrowRight size={14} aria-hidden />
            </Button>
          </div>
        </div>
      )}

      {step === 'keys' && (
        <form onSubmit={save} autoComplete="off">
          <p className="mb-3 flex items-start gap-1.5 text-xs text-ink-2">
            <ShieldCheck size={14} className="mt-0.5 shrink-0 text-up" aria-hidden />
            Anahtarlar sunucuda AES-256 ile şifrelenir ve bir daha gösterilmez. Para çekme yetkisi açık anahtarlar
            reddedilir.
          </p>
          <div className="grid grid-cols-1 gap-3">
            <Field
              label="API Key"
              type="password"
              required
              autoComplete="off"
              spellCheck={false}
              value={form.apiKey}
              onChange={(event) => set({ apiKey: event.target.value })}
            />
            <Field
              label="Secret Key"
              type="password"
              required
              autoComplete="new-password"
              spellCheck={false}
              value={form.apiSecret}
              onChange={(event) => set({ apiSecret: event.target.value })}
            />
            <Field
              label="Etiket (isteğe bağlı)"
              placeholder={live ? 'binance-gercek' : 'binance-test'}
              value={label}
              maxLength={64}
              onChange={(event) => setLabel(event.target.value)}
            />
          </div>
          <WizardIssues show={tried} issues={issues} />
          {error && (
            <div className="mt-3">
              <ErrorNote message={error} />
              {!form.apiKey && !form.apiSecret && (
                <p className="mt-2 text-xs text-ink-3">
                  Güvenlik için anahtar alanları her denemeden sonra temizlenir; tekrar denemek için ikisini yeniden
                  yapıştırın.
                </p>
              )}
            </div>
          )}
          <div className="mt-4 flex justify-between gap-2">
            <Button onClick={() => go('prepare')} disabled={busy}>
              <ArrowLeft size={14} aria-hidden />
              Geri
            </Button>
            <Button tone="primary" type="submit" busy={busy}>
              <Plus size={14} aria-hidden />
              Kaydet ve doğrula
            </Button>
          </div>
        </form>
      )}

      {step === 'test' && created && (
        <div className="space-y-3">
          <p className="flex flex-wrap items-center gap-2 text-[13px]">
            <CheckCircle2 size={15} className="text-up" aria-hidden />
            <span className="font-semibold">Anahtar kaydedildi.</span>
            <EnvChip environment={created.environment ?? form.environment ?? 'testnet'} />
          </p>
          <p className="text-xs text-ink-2">
            Şimdi borsaya bağlanıp bakiyenizi okuyalım. Bakiye görünüyorsa her şey hazır.
          </p>
          <AccountCheck keyId={created.id} />
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
            <button type="button" onClick={restart} className="text-xs text-ink-3 hover:text-ink">
              Başka bir anahtar ekle
            </button>
            <Link
              to="/autopilot"
              className="inline-flex items-center gap-1 text-[13px] font-semibold text-info hover:underline"
            >
              Otomatik Pilot'a geç
              <ArrowRight size={13} aria-hidden />
            </Link>
          </div>
        </div>
      )}
    </Panel>
  )
}

function WizardIssues({ show, issues }: { show: boolean; issues: string[] }) {
  if (!show || !issues.length) return null
  return (
    <ul role="alert" className="mt-3 space-y-1 rounded-md border border-warn/30 bg-warn/5 px-3 py-2 text-xs text-warn">
      {issues.map((issue) => (
        <li key={issue}>{issue}</li>
      ))}
    </ul>
  )
}

// Other exchanges (kept for existing users) ---------------------------------------------

function OtherExchangeForm({ onCreated }: { onCreated: () => void }) {
  const [exchange, setExchange] = useState<Exclude<ExchangeId, 'binance'>>('bybit')
  const [label, setLabel] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [secret, setSecret] = useState('')
  const [passphrase, setPassphrase] = useState('')
  const { busy, error, run } = useAction()

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const result = await run(() =>
      api.addExchangeKey({
        exchange,
        label: label || 'default',
        api_key: apiKey,
        api_secret: secret,
        environment: 'testnet',
        ...(passphrase ? { passphrase } : {}),
      }),
    )
    setApiKey('')
    setSecret('')
    setPassphrase('')
    if (result) {
      setLabel('')
      announceKeysChanged()
      onCreated()
    }
  }

  return (
    <form onSubmit={submit} className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2" autoComplete="off">
      <label className="block">
        <span className="mb-1 block text-xs text-ink-2">Borsa</span>
        <Select
          label="Borsa"
          value={exchange}
          onChange={setExchange}
          options={[
            { value: 'bybit', label: 'Bybit (testnet)' },
            { value: 'okx', label: 'OKX (demo)' },
            { value: 'gate', label: 'Gate.io (testnet)' },
          ]}
        />
      </label>
      <Field label="Etiket" value={label} placeholder="default" onChange={(event) => setLabel(event.target.value)} />
      <Field label="API Key" type="password" required minLength={4} value={apiKey} autoComplete="off" onChange={(event) => setApiKey(event.target.value)} />
      <Field label="API Secret" type="password" required minLength={4} value={secret} autoComplete="new-password" onChange={(event) => setSecret(event.target.value)} />
      {exchange === 'okx' && (
        <Field label="Passphrase" type="password" value={passphrase} autoComplete="new-password" onChange={(event) => setPassphrase(event.target.value)} />
      )}
      <div className="sm:col-span-2">
        <Button type="submit" busy={busy}>
          <Plus size={14} aria-hidden />
          Doğrula ve ekle
        </Button>
      </div>
      {error && (
        <div className="sm:col-span-2">
          <ErrorNote message={error} />
        </div>
      )}
    </form>
  )
}

export function ExchangeConnection() {
  const keys = useResource(api.exchangeKeys)
  const reload = () => void keys.reload()
  return (
    <div className="space-y-4">
      <Panel title="Bağlı hesaplar">
        {keys.loading && !keys.data && <p className="py-3 text-[13px] text-ink-3">Yükleniyor</p>}
        <ErrorNote message={keys.error} />
        {keys.data && keys.data.length === 0 && (
          <Empty>Henüz bağlı borsa hesabı yok. Aşağıdaki adımlarla Binance test hesabınızı bağlayın.</Empty>
        )}
        {keys.data && keys.data.length > 0 && (
          <ul className="divide-y divide-line rounded-md border border-line">
            {keys.data.map((item) => (
              <SavedKey key={item.id} item={item} onDeleted={reload} />
            ))}
          </ul>
        )}
      </Panel>

      <BinanceWizard onCreated={reload} />

      <details className="group/details rounded-lg border border-line bg-panel px-4 py-3">
        <summary className="inline-flex cursor-pointer list-none items-center gap-1 text-xs font-semibold text-ink-2 hover:text-ink">
          <ChevronRight size={13} className="transition-transform group-open/details:rotate-90" aria-hidden />
          Başka bir borsa bağla (gelişmiş)
        </summary>
        <p className="mt-2 text-xs text-ink-3">
          Otomatik Pilot için Binance Futures önerilir. Diğer borsalar yalnızca test ortamında bağlanabilir.
        </p>
        <OtherExchangeForm onCreated={reload} />
      </details>
    </div>
  )
}
