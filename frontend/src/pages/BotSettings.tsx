import {
  Bell,
  CheckCircle2,
  ChevronRight,
  Dices,
  KeyRound,
  OctagonAlert,
  Plus,
  Save,
  ShieldCheck,
  SlidersHorizontal,
  Trash2,
  Wallet,
} from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import { useEffect, useState, type FormEvent } from 'react'
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  Button,
  Empty,
  ErrorNote,
  Field,
  Loading,
  PageHeader,
  Panel,
  Tabs,
  Toggle,
  inputClass,
} from '../components/ui'
import {
  api,
  type ExchangeId,
  type RiskProfile,
  type RiskProfileInput,
  type Simulation,
} from '../lib/api'
import { CHAINS, compactUsd, percent, usd } from '../lib/format'
import { useAction, useResource } from '../lib/hooks'

function KillSwitch({
  profile,
  onChange,
}: {
  profile: RiskProfile
  onChange: (profile: RiskProfile) => void
}) {
  const [confirming, setConfirming] = useState(false)
  const [outcome, setOutcome] = useState<{ closed: string[]; failed: string[] } | null>(null)
  const { busy, error, run } = useAction()
  const active = profile.kill_switch_active

  const toggle = async (next: boolean) => {
    const result = await run(() => api.killSwitch(next))
    setConfirming(false)
    if (!result) return
    setOutcome(next ? result : null)
    onChange(await api.risk())
  }

  return (
    <section
      className={`rounded-lg border p-4 ${active ? 'border-down/60 bg-down/10' : 'border-line bg-panel'}`}
    >
      <div className="flex flex-wrap items-center gap-3">
        <OctagonAlert size={22} className="text-down" aria-hidden />
        <div className="min-w-0 flex-1">
          <h2 className="text-[14px] font-bold">Acil Durum Anahtarı</h2>
          <p className="text-xs text-ink-2">
            {active
              ? 'Aktif. Yeni pozisyon açılmıyor. Serbest bıraksanız da otomatik işlem kapalı kalır.'
              : 'Tüm açık emirleri iptal eder, tüm pozisyonları piyasa fiyatından kapatır.'}
          </p>
        </div>
        {active ? (
          <Button busy={busy} onClick={() => toggle(false)}>
            Serbest bırak
          </Button>
        ) : confirming ? (
          <span className="flex gap-2">
            <Button onClick={() => setConfirming(false)}>Vazgeç</Button>
            <Button tone="danger" busy={busy} onClick={() => toggle(true)}>
              Evet, hepsini kapat
            </Button>
          </span>
        ) : (
          <Button tone="danger" onClick={() => setConfirming(true)}>
            Acil durdur
          </Button>
        )}
      </div>
      {outcome && (
        <p className="mt-3 text-[13px] text-ink-2">
          Kapatılan: <span className="num text-ink">{outcome.closed.join(', ') || 'yok'}</span>
          {outcome.failed.length > 0 && (
            <span className="ml-3 font-semibold text-down">
              Kapatılamayan, borsadan elle kapatın: {outcome.failed.join(', ')}
            </span>
          )}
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

const toPercent = (value: string | null) =>
  value === null ? '' : String(Number((Number(value) * 100).toFixed(4)))
const fromPercent = (value: string) => String(Number(value) / 100)

type RiskForm = {
  max_capital: string
  leverage: string
  stop: string
  tp1: string
  tp2: string
  tp1_fraction: string
  trailing: string
  slippage: string
  daily: string
  positions: string
  score: string
  pool: string
}

/** Ready-made profiles, all inside the platform caps (2% capital, 3x, 3% of a pool). */
const PRESETS: { key: string; label: string; text: string; values: RiskForm }[] = [
  {
    key: 'careful',
    label: 'Temkinli',
    text: 'Küçük işlemler, kaldıraç yok, yalnızca güçlü sinyaller.',
    values: {
      max_capital: '1', leverage: '1', stop: '2', tp1: '4', tp2: '8', tp1_fraction: '50',
      trailing: '1.5', slippage: '0.3', daily: '2', positions: '2', score: '75', pool: '1',
    },
  },
  {
    key: 'balanced',
    label: 'Dengeli',
    text: 'Önerilen ayar: zarar %3 olunca çıkış, kâr %5 ve %10 olunca satış.',
    values: {
      max_capital: '2', leverage: '2', stop: '3', tp1: '5', tp2: '10', tp1_fraction: '50',
      trailing: '2', slippage: '0.5', daily: '4', positions: '4', score: '60', pool: '2',
    },
  },
  {
    key: 'bold',
    label: 'Agresif',
    text: 'Platform tavanında: 3x kaldıraç, daha çok sinyal, daha geniş stop.',
    values: {
      max_capital: '2', leverage: '3', stop: '4', tp1: '6', tp2: '12', tp1_fraction: '40',
      trailing: '2.5', slippage: '1', daily: '6', positions: '6', score: '50', pool: '3',
    },
  },
]

const samePreset = (form: RiskForm, values: RiskForm) =>
  (Object.keys(values) as (keyof RiskForm)[]).every(
    (key) => Number(form[key] || 0) === Number(values[key] || 0),
  )

function describe(form: RiskForm): string {
  const trailing = form.trailing
    ? ` Kâr ilerledikçe zarar durdur seviyesi fiyatın %${form.trailing} gerisinden takip eder.`
    : ''
  return (
    `Her işlemde sermayenin en fazla %${form.max_capital} kadarı, en fazla ${form.leverage}x kaldıraç. ` +
    `Zarar %${form.stop} olunca otomatik çıkış. Kâr %${form.tp1} olunca pozisyonun %${form.tp1_fraction} kadarı, ` +
    `%${form.tp2} olunca kalanı kapanır.${trailing} ` +
    `Günlük kayıp %${form.daily} olunca bot durur. Aynı anda en fazla ${form.positions} işlem açılır; ` +
    `yalnızca puanı ${form.score}/100 ve üzeri olan sinyallere girilir.`
  )
}

function RiskForm({
  profile,
  onSaved,
}: {
  profile: RiskProfile
  onSaved: (profile: RiskProfile) => void
}) {
  const [form, setForm] = useState<RiskForm>({
    max_capital: toPercent(profile.max_capital_per_trade),
    leverage: String(profile.max_leverage),
    stop: toPercent(profile.stop_loss_pct),
    tp1: toPercent(profile.tp1_pct),
    tp2: toPercent(profile.tp2_pct),
    tp1_fraction: toPercent(profile.tp1_fraction),
    trailing: toPercent(profile.trailing_stop_pct),
    slippage: String(profile.max_slippage_bps / 100),
    daily: toPercent(profile.daily_loss_limit_pct),
    positions: String(profile.max_open_positions),
    score: String(profile.min_signal_score),
    pool: toPercent(profile.dex_max_pool_share),
  })
  const [autoTrade, setAutoTrade] = useState(profile.auto_trade_enabled)
  const [saved, setSaved] = useState(false)
  const { busy, error, run } = useAction()

  useEffect(() => setAutoTrade(profile.auto_trade_enabled), [profile.auto_trade_enabled])

  const bind = (key: keyof typeof form) => ({
    value: form[key],
    onChange: (event: { target: { value: string } }) => {
      setSaved(false)
      setForm((current) => ({ ...current, [key]: event.target.value }))
    },
  })

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const body: RiskProfileInput = {
      auto_trade_enabled: autoTrade,
      max_capital_per_trade: fromPercent(form.max_capital),
      max_leverage: Number(form.leverage),
      stop_loss_pct: fromPercent(form.stop),
      tp1_pct: fromPercent(form.tp1),
      tp2_pct: fromPercent(form.tp2),
      tp1_fraction: fromPercent(form.tp1_fraction),
      trailing_stop_pct: form.trailing ? fromPercent(form.trailing) : null,
      max_slippage_bps: Math.round(Number(form.slippage) * 100),
      daily_loss_limit_pct: fromPercent(form.daily),
      max_open_positions: Number(form.positions),
      min_signal_score: Number(form.score),
      dex_max_pool_share: fromPercent(form.pool),
    }
    const result = await run(() => api.saveRisk(body))
    if (result) {
      setSaved(true)
      onSaved(result)
    }
  }

  const number = { type: 'number', step: 'any', required: true, min: 0 } as const
  const active = PRESETS.find((preset) => samePreset(form, preset.values))

  return (
    <Panel title="Risk ayarları">
      <form onSubmit={submit}>
        <div className="mb-4 flex items-center justify-between gap-3 rounded-md border border-line px-3 py-2.5">
          <div>
            <div className="text-[13px] font-semibold">Otomatik işlem</div>
            <div className="text-xs text-ink-2">Açıkken, onaylanan sinyallerde borsa hesabınızda işlem açılır.</div>
          </div>
          <Toggle
            label="Otomatik işlem"
            checked={autoTrade}
            disabled={profile.kill_switch_active}
            onChange={(value) => {
              setSaved(false)
              setAutoTrade(value)
            }}
          />
        </div>
        <div className="mb-1 text-[13px] font-semibold">Risk profili</div>
        <div role="radiogroup" aria-label="Risk profili" className="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
          {PRESETS.map((preset) => {
            const selected = active?.key === preset.key
            return (
              <button
                key={preset.key}
                type="button"
                role="radio"
                aria-checked={selected}
                onClick={() => {
                  setSaved(false)
                  setForm(preset.values)
                }}
                className={`rounded-md border p-3 text-left transition-colors ${
                  selected ? 'border-info bg-info/10' : 'border-line hover:bg-raised'
                }`}
              >
                <div className="flex items-center gap-1.5 text-[13px] font-semibold">
                  {selected && <CheckCircle2 size={14} className="text-info" aria-hidden />}
                  {preset.label}
                </div>
                <div className="mt-0.5 text-xs text-ink-2">{preset.text}</div>
              </button>
            )
          })}
        </div>
        {!active && (
          <p className="mb-2 text-xs text-ink-3">Şu an özel ayarlar kullanılıyor.</p>
        )}
        <p className="mb-3 rounded-md bg-raised px-3 py-2 text-xs leading-relaxed text-ink-2">
          {describe(form)}
        </p>

        <details className="group/details mb-1">
          <summary className="inline-flex cursor-pointer list-none items-center gap-1 text-xs font-semibold text-ink-2 hover:text-ink">
            <ChevronRight size={13} className="transition-transform group-open/details:rotate-90" aria-hidden />
            Gelişmiş ayarlar (tüm değerleri tek tek düzenle)
          </summary>
        <div className="mt-3 grid grid-cols-2 gap-3 lg:grid-cols-3">
          <Field label="İşlem başına sermaye (%)" hint="Üst sınır %2" max={2} {...number} {...bind('max_capital')} />
          <Field label="Maks. kaldıraç (x)" hint="Üst sınır 3x" type="number" required min={1} max={3} step={1} {...bind('leverage')} />
          <Field label="Stop-loss (%)" {...number} {...bind('stop')} />
          <Field label="Kâr al 1 (%)" {...number} {...bind('tp1')} />
          <Field label="Kâr al 2 (%)" {...number} {...bind('tp2')} />
          <Field label="TP1'de kapanan pay (%)" {...number} {...bind('tp1_fraction')} />
          <Field label="İz süren stop (%)" hint="Boş bırakılırsa kapalı" type="number" step="any" min={0} {...bind('trailing')} />
          <Field label="Kayma toleransı (%)" {...number} {...bind('slippage')} />
          <Field label="Günlük zarar limiti (%)" {...number} {...bind('daily')} />
          <Field label="Maks. açık pozisyon" type="number" required min={1} max={50} step={1} {...bind('positions')} />
          <Field label="Min. sinyal skoru" type="number" required min={0} max={100} step={1} {...bind('score')} />
          <Field label="DEX havuz payı (%)" hint="Üst sınır %3" max={3} {...number} {...bind('pool')} />
        </div>
        </details>
        <div className="mt-4 flex items-center gap-3">
          <Button tone="primary" type="submit" busy={busy}>
            <Save size={14} aria-hidden />
            Kaydet
          </Button>
          {saved && (
            <span className="inline-flex items-center gap-1 text-xs text-up">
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
      </form>
    </Panel>
  )
}

function ExchangeKeys() {
  const keys = useResource(api.exchangeKeys)
  const [exchange, setExchange] = useState<ExchangeId>('bybit')
  const [label, setLabel] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [secret, setSecret] = useState('')
  const [passphrase, setPassphrase] = useState('')
  const { busy, error, run } = useAction()

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const created = await run(() =>
      api.addExchangeKey({
        exchange,
        label: label || 'default',
        api_key: apiKey,
        api_secret: secret,
        ...(passphrase ? { passphrase } : {}),
      }),
    )
    if (created) {
      setApiKey('')
      setSecret('')
      setPassphrase('')
      setLabel('')
      await keys.reload()
    }
  }

  return (
    <Panel title="CEX API anahtarları">
      <p className="mb-3 flex items-start gap-1.5 text-xs text-ink-2">
        <ShieldCheck size={14} className="mt-0.5 shrink-0 text-up" aria-hidden />
        Anahtarlar AES-256 ile şifrelenir. Para çekme yetkisi açık anahtarlar reddedilir.
      </p>
      {keys.data?.length ? (
        <ul className="mb-3 divide-y divide-line rounded-md border border-line">
          {keys.data.map((key) => (
            <li key={key.id} className="flex items-center gap-3 px-3 py-2">
              <span className="text-[13px] font-semibold capitalize">{key.exchange}</span>
              <span className="num min-w-0 flex-1 truncate text-xs text-ink-2">
                {key.label} · {key.key_preview}
              </span>
              <span className={`text-xs ${key.permissions.verified ? 'text-up' : 'text-warn'}`}>
                {key.permissions.verified ? 'Doğrulandı' : 'Doğrulanmadı'}
              </span>
              <button
                type="button"
                aria-label={`${key.label} anahtarını sil`}
                className="text-ink-3 hover:text-down"
                onClick={async () => {
                  await run(() => api.deleteExchangeKey(key.id))
                  await keys.reload()
                }}
              >
                <Trash2 size={14} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        !keys.loading && <Empty>Henüz anahtar eklenmedi.</Empty>
      )}
      <form onSubmit={submit} className="grid grid-cols-2 gap-3" autoComplete="off">
        <label className="block">
          <span className="mb-1 block text-xs text-ink-2">Borsa</span>
          <select
            className={inputClass}
            value={exchange}
            onChange={(e) => setExchange(e.target.value as ExchangeId)}
          >
            <option value="binance">Binance</option>
            <option value="bybit">Bybit</option>
            <option value="okx">OKX</option>
            <option value="gate">Gate.io</option>
          </select>
        </label>
        <Field label="Etiket" value={label} placeholder="default" onChange={(e) => setLabel(e.target.value)} />
        <Field label="API Key" required minLength={4} value={apiKey} autoComplete="off" onChange={(e) => setApiKey(e.target.value)} />
        <Field label="API Secret" type="password" required minLength={4} value={secret} autoComplete="new-password" onChange={(e) => setSecret(e.target.value)} />
        {exchange === 'okx' && (
          <Field label="Passphrase" type="password" value={passphrase} autoComplete="new-password" onChange={(e) => setPassphrase(e.target.value)} />
        )}
        <div className="col-span-2">
          <Button tone="primary" type="submit" busy={busy}>
            <Plus size={14} aria-hidden />
            Doğrula ve ekle
          </Button>
        </div>
        {error && (
          <div className="col-span-2">
            <ErrorNote message={error} />
          </div>
        )}
      </form>
    </Panel>
  )
}

function DexWallets() {
  const wallets = useResource(api.wallets)
  const [chain, setChain] = useState(421614)
  const [router, setRouter] = useState('')
  const [privateKey, setPrivateKey] = useState('')
  const [slippage, setSlippage] = useState('1')
  const [gas, setGas] = useState('50')
  const { busy, error, run } = useAction()

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const created = await run(() =>
      api.addWallet({
        label: 'default',
        chain_id: chain,
        router_address: router,
        max_slippage_bps: Math.round(Number(slippage) * 100),
        max_gas_gwei: gas,
        ...(privateKey ? { private_key: privateKey } : {}),
      }),
    )
    if (created) {
      setPrivateKey('')
      await wallets.reload()
    }
  }

  return (
    <Panel title="DEX cüzdanı (yalnızca testnet)">
      {wallets.data?.length ? (
        <ul className="mb-3 divide-y divide-line rounded-md border border-line">
          {wallets.data.map((wallet) => (
            <li key={wallet.id} className="flex items-center gap-3 px-3 py-2">
              <Wallet size={14} className="shrink-0 text-ink-2" aria-hidden />
              <span className="num min-w-0 flex-1 truncate text-xs">{wallet.address}</span>
              <span className="shrink-0 text-xs text-ink-2">{CHAINS[wallet.chain_id] ?? wallet.chain_id}</span>
              <button
                type="button"
                aria-label="Cüzdanı sil"
                className="text-ink-3 hover:text-down"
                onClick={async () => {
                  await run(() => api.deleteWallet(wallet.id))
                  await wallets.reload()
                }}
              >
                <Trash2 size={14} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        !wallets.loading && <Empty>Henüz cüzdan eklenmedi.</Empty>
      )}
      <form onSubmit={submit} className="grid grid-cols-2 gap-3" autoComplete="off">
        <label className="block">
          <span className="mb-1 block text-xs text-ink-2">Ağ</span>
          <select className={inputClass} value={chain} onChange={(e) => setChain(Number(e.target.value))}>
            {Object.entries(CHAINS).map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <Field label="Router adresi" required minLength={42} maxLength={42} placeholder="0x…" value={router} onChange={(e) => setRouter(e.target.value)} />
        <Field label="Kayma toleransı (%)" type="number" step="any" min={0.01} max={5} required value={slippage} onChange={(e) => setSlippage(e.target.value)} />
        <Field label="Maks. gas (gwei)" type="number" step="any" min={0.001} required value={gas} onChange={(e) => setGas(e.target.value)} />
        <div className="col-span-2">
          <Field
            label="Özel anahtar (isteğe bağlı)"
            type="password"
            hint="Boş bırakılırsa yeni bir test cüzdanı oluşturulur."
            value={privateKey}
            autoComplete="new-password"
            onChange={(e) => setPrivateKey(e.target.value)}
          />
        </div>
        <div className="col-span-2">
          <Button tone="primary" type="submit" busy={busy}>
            <Plus size={14} aria-hidden />
            Cüzdan ekle
          </Button>
        </div>
        {error && (
          <div className="col-span-2">
            <ErrorNote message={error} />
          </div>
        )}
      </form>
    </Panel>
  )
}

function Alerts() {
  const channels = useResource(api.channels)
  const [kind, setKind] = useState<'webhook' | 'telegram'>('webhook')
  const [target, setTarget] = useState('')
  const [secret, setSecret] = useState<string | null>(null)
  const [tested, setTested] = useState<number | null>(null)
  const { busy, error, run } = useAction()

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const created = await run(() => api.addChannel({ kind, label: kind, target }))
    if (created) {
      setTarget('')
      setSecret(created.signing_secret ?? null)
      await channels.reload()
    }
  }

  return (
    <Panel title="Alarmlar">
      {channels.data?.length ? (
        <ul className="mb-3 divide-y divide-line rounded-md border border-line">
          {channels.data.map((channel) => (
            <li key={channel.id} className="flex items-center justify-between gap-3 px-3 py-2 text-[13px]">
              <span className="capitalize">{channel.kind}</span>
              <button
                type="button"
                aria-label={`${channel.kind} kanalını sil`}
                className="text-ink-3 hover:text-down"
                onClick={async () => {
                  await run(() => api.deleteChannel(channel.id))
                  await channels.reload()
                }}
              >
                <Trash2 size={14} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        !channels.loading && <Empty>Alarm kanalı yok.</Empty>
      )}
      <form onSubmit={submit} className="space-y-3">
        <label className="block">
          <span className="mb-1 block text-xs text-ink-2">Kanal</span>
          <select
            className={inputClass}
            value={kind}
            onChange={(e) => setKind(e.target.value as 'webhook' | 'telegram')}
          >
            <option value="webhook">Webhook</option>
            <option value="telegram">Telegram</option>
          </select>
        </label>
        <Field
          label={kind === 'webhook' ? 'Webhook URL (https)' : 'Telegram sohbet kimliği'}
          required
          value={target}
          onChange={(e) => setTarget(e.target.value)}
        />
        <div className="flex gap-2">
          <Button tone="primary" type="submit" busy={busy}>
            Ekle
          </Button>
          <Button
            busy={busy}
            onClick={async () => {
              const result = await run(() => api.testChannels())
              if (result) setTested(result.delivered)
            }}
          >
            Test gönder
          </Button>
        </div>
        {tested !== null && <p className="text-xs text-ink-2">{tested} kanala iletildi.</p>}
        {secret && (
          <p className="rounded-md border border-warn/40 bg-warn/10 p-2 text-xs text-warn">
            İmza anahtarı yalnızca bir kez gösterilir: <span className="num break-all">{secret}</span>
          </p>
        )}
        {error && <ErrorNote message={error} />}
      </form>
    </Panel>
  )
}

function SimulationChart({ result }: { result: Simulation }) {
  const step = result.trades_per_path / (result.curves.p50.length - 1)
  const rows = result.curves.p50.map((median, index) => ({
    trade: Math.round(index * step),
    median,
    band: [result.curves.p05[index] ?? median, result.curves.p95[index] ?? median] as [number, number],
  }))
  return (
    <div className="h-56">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={rows} margin={{ top: 6, right: 4, left: 0, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke="#1e2a3f" />
          <XAxis dataKey="trade" minTickGap={28} tick={{ fill: '#9aa9c0', fontSize: 11 }} axisLine={false} tickLine={false} />
          <YAxis
            domain={['auto', 'auto']}
            tickFormatter={(value: number) => compactUsd(value)}
            tick={{ fill: '#9aa9c0', fontSize: 11 }}
            axisLine={false}
            tickLine={false}
            width={58}
          />
          <Tooltip
            contentStyle={{ background: '#141c2d', border: '1px solid #1e2a3f', borderRadius: 6, fontSize: 12 }}
            labelStyle={{ color: '#e6edf7' }}
            itemStyle={{ color: '#9aa9c0' }}
            labelFormatter={(value) => `${value}. işlem`}
            formatter={(value) =>
              Array.isArray(value)
                ? `${usd(Number(value[0]), 0)} – ${usd(Number(value[1]), 0)}`
                : usd(Number(value), 0)
            }
          />
          <Legend
            iconSize={9}
            wrapperStyle={{ fontSize: 12 }}
            formatter={(value) => <span style={{ color: '#9aa9c0' }}>{value}</span>}
          />
          <Area
            dataKey="band"
            name="%5 – %95 aralığı"
            fill="#2f86e0"
            fillOpacity={0.18}
            stroke="none"
            isAnimationActive={false}
          />
          <Line
            dataKey="median"
            name="Medyan"
            stroke="#38b6ff"
            strokeWidth={2}
            dot={false}
            isAnimationActive={false}
          />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}

function RiskSimulator() {
  const [winRate, setWinRate] = useState('50')
  const [runner, setRunner] = useState('40')
  const [leverage, setLeverage] = useState('2')
  const [result, setResult] = useState<Simulation | null>(null)
  const { busy, error, run } = useAction()

  const simulate = async (event: FormEvent) => {
    event.preventDefault()
    const outcome = await run(() =>
      api.simulate({
        starting_equity: 10000,
        tp1_probability: Number(winRate) / 100,
        tp2_given_tp1_probability: Number(runner) / 100,
        leverage: Number(leverage),
      }),
    )
    if (outcome) setResult(outcome)
  }

  return (
    <Panel title="Risk simülatörü" aside={<Dices size={15} className="text-ink-3" aria-hidden />}>
      <form onSubmit={simulate} className="grid grid-cols-3 items-end gap-3">
        <Field label="TP1'e ulaşma (%)" type="number" min={0} max={100} required value={winRate} onChange={(e) => setWinRate(e.target.value)} />
        <Field label="TP2'ye devam (%)" type="number" min={0} max={100} required value={runner} onChange={(e) => setRunner(e.target.value)} />
        <Field label="Kaldıraç (x)" type="number" min={1} max={3} required value={leverage} onChange={(e) => setLeverage(e.target.value)} />
        <div className="col-span-3">
          <Button tone="primary" type="submit" busy={busy}>
            200 işlem, 2.000 senaryo çalıştır
          </Button>
        </div>
      </form>
      {error && (
        <div className="mt-2">
          <ErrorNote message={error} />
        </div>
      )}
      {result && (
        <div className="mt-4">
          <SimulationChart result={result} />
          <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-2 text-[13px] sm:grid-cols-4">
            {[
              ['Medyan bakiye', usd(result.median_final_equity, 0)],
              ['İşlem başına beklenti', `%${result.expected_per_trade_pct.toFixed(3).replace('.', ',')}`],
              ['Zararla bitme', percent(result.probability_of_loss)],
              ['P95 maks. düşüş', `%${result.p95_max_drawdown_pct.toFixed(1).replace('.', ',')}`],
            ].map(([term, value]) => (
              <div key={term}>
                <dt className="text-xs text-ink-2">{term}</dt>
                <dd className="num font-semibold">{value}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-2 text-[11px] text-ink-3">
            Varsayımsal olasılıklara dayalı bir modeldir; gelecekteki sonuçları göstermez.
          </p>
        </div>
      )}
    </Panel>
  )
}

const TABS = [
  { key: 'risk', label: 'Risk', icon: SlidersHorizontal },
  { key: 'keys', label: 'Borsa bağlantısı', icon: KeyRound },
  { key: 'wallet', label: 'DEX cüzdanı', icon: Wallet },
  { key: 'alerts', label: 'Bildirimler', icon: Bell },
  { key: 'simulator', label: 'Risk simülatörü', icon: Dices },
] as const

type TabKey = (typeof TABS)[number]['key']

export function BotSettingsPage({ onRiskChange }: { onRiskChange: (profile: RiskProfile) => void }) {
  const risk = useResource(api.risk)
  const [params, setParams] = useSearchParams()
  const requested = params.get('tab')
  const tab: TabKey = TABS.some((item) => item.key === requested) ? (requested as TabKey) : 'risk'

  const update = (profile: RiskProfile) => {
    risk.setData(profile)
    onRiskChange(profile)
  }

  return (
    <>
      <PageHeader
        title="Bot Ayarları"
        description="Botun ne kadar risk alacağını seçin, borsa hesabınızı bağlayın ve bildirimleri ayarlayın. Hiçbir ayar platform tavanlarını aşamaz: işlem başına en fazla %2 sermaye, 3x kaldıraç, DEX havuzunun %3'ü."
      />
      <ErrorNote message={risk.error} />
      {risk.loading && !risk.data && <Loading />}
      {risk.data && (
        <div className="space-y-4">
          <KillSwitch profile={risk.data} onChange={update} />
          <div>
            <Tabs
              tabs={[...TABS]}
              active={tab}
              onChange={(key) => setParams(key === 'risk' ? {} : { tab: key }, { replace: true })}
            />
            <div className="max-w-3xl">
              {tab === 'risk' && (
                <RiskForm key={String(risk.data.kill_switch_active)} profile={risk.data} onSaved={update} />
              )}
              {tab === 'keys' && <ExchangeKeys />}
              {tab === 'wallet' && <DexWallets />}
              {tab === 'alerts' && <Alerts />}
              {tab === 'simulator' && <RiskSimulator />}
            </div>
          </div>
        </div>
      )}
    </>
  )
}
