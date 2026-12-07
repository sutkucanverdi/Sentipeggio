import { AlertTriangle, CheckCircle2, FileUp, Info, LoaderCircle, Search } from 'lucide-react'
import { useMemo, useRef, useState, type FormEvent } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  Button,
  DirectionBadge,
  Empty,
  ErrorNote,
  Loading,
  Meter,
  PageHeader,
  Panel,
  SeverityBadge,
  StatusLabel,
  inputClass,
} from '../components/ui'
import { api, type AskAnswer, type DueDiligence, type SearchHit, type Unlock } from '../lib/api'
import { compactUsd, percent, relativeTime, shortDate, usd } from '../lib/format'
import { useAction, useResource } from '../lib/hooks'
import { PALETTE } from '../lib/theme'

// Validated for colour-blind separation against the panel surface.
const CATEGORIES = [
  { key: 'team', label: 'Ekip', color: PALETTE.slate },
  { key: 'investors', label: 'Yatırımcı', color: PALETTE.copper },
  { key: 'community', label: 'Topluluk', color: PALETTE.violet },
] as const

const PANEL_SURFACE = PALETTE.panel

type UnlockRow = { date: string; team: number; investors: number; community: number; total: number }

function groupUnlocks(unlocks: Unlock[]): UnlockRow[] {
  const byDay = new Map<string, UnlockRow>()
  for (const unlock of unlocks) {
    const date = shortDate(unlock.unlock_at)
    const row = byDay.get(date) ?? { date, team: 0, investors: 0, community: 0, total: 0 }
    const value = Number(unlock.value_usd)
    if (unlock.category === 'team' || unlock.category === 'investors' || unlock.category === 'community') {
      row[unlock.category] += value
    }
    row.total += value
    byDay.set(date, row)
  }
  return [...byDay.values()]
}

function UnlockTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean
  payload?: readonly { dataKey?: unknown; value?: unknown; color?: string }[]
  label?: string | number
}) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-md border border-line bg-raised px-3 py-2 text-xs shadow-lg">
      <div className="mb-1 font-semibold">{label}</div>
      {payload.map((entry) => (
        <div key={String(entry.dataKey)} className="flex items-center justify-between gap-5">
          <span className="flex items-center gap-1.5 text-ink-2">
            <span className="size-2 rounded-sm" style={{ background: entry.color }} aria-hidden />
            {CATEGORIES.find((category) => category.key === entry.dataKey)?.label}
          </span>
          <span className="num text-ink">{compactUsd(Number(entry.value))}</span>
        </div>
      ))}
    </div>
  )
}

function UnlockCalendar({ unlocks }: { unlocks: Unlock[] }) {
  const rows = useMemo(() => groupUnlocks(unlocks), [unlocks])
  if (!rows.length) return <Empty>Yaklaşan kilit açılımı yok.</Empty>
  const top = CATEGORIES[CATEGORIES.length - 1]?.key
  return (
    <>
      <div className="h-64">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} margin={{ top: 6, right: 4, left: 0, bottom: 0 }} barCategoryGap="38%">
            <CartesianGrid vertical={false} stroke={PALETTE.line} strokeWidth={1} />
            <XAxis dataKey="date" tick={{ fill: PALETTE.ink2, fontSize: 11 }} axisLine={false} tickLine={false} />
            <YAxis
              tickFormatter={(value: number) => compactUsd(value)}
              tick={{ fill: PALETTE.ink2, fontSize: 11 }}
              axisLine={false}
              tickLine={false}
              width={58}
            />
            <Tooltip content={<UnlockTooltip />} cursor={{ fill: 'rgba(154,169,192,0.08)' }} />
            <Legend
              iconType="square"
              iconSize={9}
              itemSorter={null}
              wrapperStyle={{ fontSize: 12, color: PALETTE.ink2 }}
              formatter={(value) => <span style={{ color: PALETTE.ink2 }}>{value}</span>}
            />
            {CATEGORIES.map((category) => (
              <Bar
                key={category.key}
                dataKey={category.key}
                name={category.label}
                stackId="unlock"
                fill={category.color}
                stroke={PANEL_SURFACE}
                strokeWidth={2}
                radius={category.key === top ? [4, 4, 0, 0] : 0}
                isAnimationActive={false}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className="mt-3 text-xs text-ink-2">
        <summary className="cursor-pointer select-none">Tablo olarak göster</summary>
        <table className="num mt-2 w-full text-left">
          <thead className="text-ink-3">
            <tr>
              <th className="py-1 font-medium">Tarih</th>
              {CATEGORIES.map((category) => (
                <th key={category.key} className="py-1 text-right font-medium">
                  {category.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.date} className="border-t border-line">
                <td className="py-1">{row.date}</td>
                {CATEGORIES.map((category) => (
                  <td key={category.key} className="py-1 text-right">
                    {compactUsd(row[category.key])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </>
  )
}

function RiskSummary({ data }: { data: DueDiligence }) {
  const tone = data.risk_score >= 60 ? 'down' : data.risk_score >= 30 ? 'warn' : 'up'
  const label = data.risk_score >= 60 ? 'Yüksek' : data.risk_score >= 30 ? 'Orta' : 'Düşük'
  const color = { down: 'text-down', warn: 'text-warn', up: 'text-up' }[tone]
  return (
    <Panel title="Risk skoru">
      <div className="flex items-baseline gap-2">
        <span className="num text-4xl font-semibold">{data.risk_score}</span>
        <span className="num text-sm text-ink-3">/ 100</span>
        <span className={`ml-auto text-[13px] font-semibold ${color}`}>{label}</span>
      </div>
      <div className="mt-2">
        <Meter value={data.risk_score} tone={tone} label="Token risk skoru" />
      </div>
      {data.risk_factors.length ? (
        <ul className="mt-3 space-y-1.5 text-[13px]">
          {data.risk_factors.map((factor) => (
            <li key={factor.label} className="flex justify-between gap-3">
              <span className="text-ink-2">{factor.label}</span>
              <span className="num shrink-0 text-ink">+{factor.points}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-3 text-[13px] text-ink-2">Kayıtlı bir risk faktörü yok.</p>
      )}
    </Panel>
  )
}

const ASK_EXAMPLES = [
  'Bu projenin en büyük riski ne?',
  'Audit raporunda kritik bulgu var mı?',
  'Ekibin tokenları ne zaman açılıyor?',
]

const ASK_ERRORS: Record<string, string> = {
  ask_answer_failed: 'Yapay zekâ şu anda yanıt veremedi. Biraz sonra tekrar deneyin.',
  ask_search_failed: 'Belgelerde arama yapılamadı. Biraz sonra tekrar deneyin.',
}

const OFFLINE_MODEL = 'offline-extract'

function AskNote({ tone, children }: { tone: 'warn' | 'info'; children: string }) {
  const Icon = tone === 'warn' ? AlertTriangle : Info
  const color = tone === 'warn' ? 'border-warn/30 bg-warn/10 text-warn' : 'border-line text-ink-2'
  return (
    <p className={`flex items-start gap-1.5 rounded-md border px-2.5 py-2 text-xs ${color}`}>
      <Icon size={14} className="mt-0.5 shrink-0" aria-hidden />
      <span className="min-w-0">{children}</span>
    </p>
  )
}

function AskDocuments({ symbol }: { symbol: string }) {
  const [question, setQuestion] = useState('')
  const [result, setResult] = useState<AskAnswer | null>(null)
  const { busy, error, run } = useAction()

  const ask = async (text: string) => {
    const cleaned = text.trim()
    if (cleaned.length < 3 || busy) return
    setQuestion(cleaned)
    setResult(null)
    const answer = await run(() => api.ask(symbol, cleaned))
    if (answer) setResult(answer)
  }

  const noDocuments = result?.documents_searched === 0

  return (
    <Panel title="Belgelere sor">
      <p className="mb-2 text-xs text-ink-2">
        Sorunuzu yazın; yanıt yalnızca bu token için eklenen belgelerden hazırlanır.
      </p>
      <form
        className="flex gap-2"
        onSubmit={(event: FormEvent) => {
          event.preventDefault()
          void ask(question)
        }}
      >
        <input
          className={`${inputClass} min-w-0`}
          aria-label="Belgelere sorulacak soru"
          placeholder="Sorunuzu yazın"
          value={question}
          minLength={3}
          maxLength={500}
          required
          onChange={(e) => setQuestion(e.target.value)}
        />
        <Button type="submit" tone="primary" className="shrink-0" busy={busy}>
          Sor
        </Button>
      </form>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {ASK_EXAMPLES.map((example) => (
          <button
            key={example}
            type="button"
            disabled={busy}
            onClick={() => void ask(example)}
            className="rounded-md border border-line px-2 py-1 text-left text-xs text-ink-2 transition-colors hover:text-ink disabled:opacity-50"
          >
            {example}
          </button>
        ))}
      </div>

      {busy && (
        <p role="status" className="mt-3 flex items-center gap-2 text-xs text-ink-2">
          <LoaderCircle size={14} className="animate-spin" aria-hidden />
          Belgeler okunuyor, yanıt hazırlanıyor
        </p>
      )}
      {error && (
        <div className="mt-3">
          <ErrorNote message={ASK_ERRORS[error] ?? error} />
        </div>
      )}

      {result && (
        <div className="mt-3 space-y-2" aria-live="polite">
          {noDocuments ? (
            <AskNote tone="warn">{result.answer}</AskNote>
          ) : (
            <>
              {result.model === OFFLINE_MODEL && (
                <AskNote tone="info">
                  Yapay zekâ anahtarı tanımlı değil; belgelerden ilgili bölümler gösteriliyor.
                </AskNote>
              )}
              <p className="break-words whitespace-pre-line text-[13px] leading-relaxed text-ink">
                {result.answer}
              </p>
              {result.answerable && !result.grounded && (
                <AskNote tone="warn">
                  Bu yanıt belgelerdeki bir bölüme dayandırılamadı. Yanlış olabilir; güvenmeden önce belgeleri kendiniz kontrol edin.
                </AskNote>
              )}
              {!result.answerable && result.model !== OFFLINE_MODEL && (
                <AskNote tone="info">
                  Belgelerde bu sorunun yanıtı bulunamadı. Soruyu farklı sözcüklerle sormayı ya da ilgili belgeyi eklemeyi deneyin.
                </AskNote>
              )}
              {result.citations.length > 0 && (
                <div>
                  <div className="mb-1 text-xs font-semibold text-ink-2">
                    {result.answerable ? 'Yanıtın dayandığı bölümler' : 'En yakın bölümler'}
                  </div>
                  <ul className="space-y-1.5">
                    {result.citations.map((citation, index) => (
                      <li key={citation.id}>
                        <details className="rounded-md border border-line px-2.5 py-2 text-xs">
                          <summary className="cursor-pointer select-none break-words font-medium">
                            {index + 1}. {citation.title || 'Adsız belge'}
                          </summary>
                          <p className="mt-1.5 break-words text-ink-2">{citation.snippet}</p>
                          {citation.source_uri && (
                            <p className="mt-1 break-all text-[11px] text-ink-3">
                              Kaynak: {citation.source_uri}
                            </p>
                          )}
                        </details>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <p className="text-[11px] text-ink-3">
                Bu, belgelerin kısa bir özetidir; yatırım tavsiyesi değildir.
              </p>
            </>
          )}
        </div>
      )}
    </Panel>
  )
}

function Documents({ symbol, count, onAdded }: { symbol: string; count: number; onAdded: () => void }) {
  const [query, setQuery] = useState('')
  const [hits, setHits] = useState<SearchHit[] | null>(null)
  const [uploaded, setUploaded] = useState<number | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const { busy, error, run } = useAction()

  const search = async (event: FormEvent) => {
    event.preventDefault()
    const result = await run(() => api.search(symbol, query))
    if (result) setHits(result)
  }

  return (
    <Panel
      title="Doküman analizi"
      aside={<span className="num text-xs text-ink-3">{count} parça</span>}
    >
      <form onSubmit={search} className="flex gap-2">
        <input
          className={inputClass}
          aria-label="Dokümanlarda ara"
          placeholder="Örn. ekip vesting takvimi"
          value={query}
          minLength={2}
          required
          onChange={(e) => setQuery(e.target.value)}
        />
        <Button type="submit" busy={busy} aria-label="Ara">
          <Search size={14} aria-hidden />
        </Button>
      </form>
      <input
        ref={fileInput}
        type="file"
        accept="application/pdf"
        className="hidden"
        aria-label="PDF audit raporu yükle"
        onChange={async (e) => {
          const file = e.target.files?.[0]
          e.target.value = ''
          if (!file) return
          const result = await run(() => api.uploadPdf(symbol, file))
          if (result) {
            setUploaded(result.chunks_added)
            onAdded()
          }
        }}
      />
      <Button className="mt-2 w-full" busy={busy} onClick={() => fileInput.current?.click()}>
        <FileUp size={14} aria-hidden />
        PDF audit raporu yükle
      </Button>
      {uploaded !== null && (
        <p className="mt-2 flex items-center gap-1.5 text-xs text-up">
          <CheckCircle2 size={14} aria-hidden />
          {uploaded ? `${uploaded} parça eklendi` : 'Bu doküman zaten kayıtlı'}
        </p>
      )}
      {error && (
        <div className="mt-2">
          <ErrorNote message={error} />
        </div>
      )}
      {hits && (
        <ul className="mt-3 space-y-2">
          {!hits.length && <Empty>Sonuç bulunamadı.</Empty>}
          {hits.map((hit) => (
            <li key={hit.id} className="rounded-md border border-line p-2.5">
              <div className="flex justify-between gap-2 text-xs">
                <span className="font-semibold">{hit.title}</span>
                <span className="num text-ink-3">{hit.score.toFixed(2)}</span>
              </div>
              <p className="mt-1 line-clamp-3 text-xs text-ink-2">{hit.content}</p>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}

const proposalState = {
  active: { label: 'Oylamada', className: 'text-info' },
  passed: { label: 'Kabul', className: 'text-up' },
  rejected: { label: 'Red', className: 'text-down' },
  closed: { label: 'Kapandı', className: 'text-ink-3' },
}

export function TokenXrayPage() {
  const tokens = useResource(api.tokens)
  const [selected, setSelected] = useState<string | null>(null)
  const symbol = selected ?? tokens.data?.[0]?.symbol ?? null
  const report = useResource<DueDiligence | null>(
    () => (symbol ? api.dueDiligence(symbol) : Promise.resolve(null)),
    [symbol],
  )
  const data = report.data

  return (
    <>
      <PageHeader
        title="Token Röntgeni"
        description="Kilit takvimi, yönetişim kararları, audit bulguları ve dokümanlardan oluşan tek ekranlık inceleme."
      />

      <div className="mb-4 flex flex-wrap gap-1.5" role="tablist" aria-label="Token seçimi">
        {tokens.data?.map((token) => (
          <button
            key={token.symbol}
            type="button"
            role="tab"
            aria-selected={token.symbol === symbol}
            onClick={() => setSelected(token.symbol)}
            className={`num rounded-md border px-3 py-1 text-[13px] transition-colors ${
              token.symbol === symbol
                ? 'border-ivory bg-ivory text-[#0b0b0c]'
                : 'border-line text-ink-2 hover:border-ink-3/50 hover:text-ink'
            }`}
          >
            {token.symbol}
          </button>
        ))}
      </div>

      <ErrorNote message={tokens.error ?? report.error} />
      {report.loading && !data && <Loading />}

      {data && (
        <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
          <div className="min-w-0 space-y-4">
            <div className="grid grid-cols-2 gap-x-6 gap-y-1 rounded-lg border border-line bg-panel px-4 py-3 sm:grid-cols-4">
              <div>
                <div className="text-xs text-ink-2">Token</div>
                <div className="text-[15px] font-semibold">{data.token.name}</div>
              </div>
              <div>
                <div className="text-xs text-ink-2">Fiyat</div>
                <div className="num text-[15px] font-semibold">{usd(data.token.price_usd, 2)}</div>
              </div>
              <div>
                <div className="text-xs text-ink-2">Piyasa değeri</div>
                <div className="num text-[15px] font-semibold">{compactUsd(data.token.market_cap_usd)}</div>
              </div>
              <div>
                <div className="text-xs text-ink-2">Dolaşım</div>
                <div className="num text-[15px] font-semibold">
                  {data.token.circulating_supply
                    ? compactUsd(data.token.circulating_supply).replace('$', '')
                    : '—'}
                </div>
              </div>
            </div>

            <Panel title="Kilit açılım takvimi (USD)">
              <UnlockCalendar unlocks={data.unlocks} />
            </Panel>

            <Panel title="DAO önergeleri">
              {!data.proposals.length && <Empty>Önerge bulunamadı.</Empty>}
              <ul className="space-y-3">
                {data.proposals.map((proposal) => (
                  <li key={proposal.id}>
                    <div className="flex items-start justify-between gap-3">
                      <span className="text-[13px] font-medium">{proposal.title}</span>
                      <span className={`shrink-0 text-xs font-semibold ${proposalState[proposal.state].className}`}>
                        {proposalState[proposal.state].label}
                      </span>
                    </div>
                    <div className="mt-1.5 flex items-center gap-3">
                      <Meter
                        value={Number(proposal.approval_ratio) * 100}
                        tone="info"
                        label={`${proposal.title} kabul oranı`}
                      />
                      <span className="num w-14 shrink-0 text-right text-xs">
                        {percent(proposal.approval_ratio, 0)}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            </Panel>

            <Panel title="Audit bulguları">
              {!data.findings.length && <Empty>Kayıtlı audit bulunamadı.</Empty>}
              <ul className="divide-y divide-line">
                {data.findings.map((finding) => (
                  <li key={finding.id} className="flex items-start gap-3 py-2.5 first:pt-0 last:pb-0">
                    <SeverityBadge severity={finding.severity} />
                    <div className="min-w-0 flex-1">
                      <div className="text-[13px] font-medium">{finding.title}</div>
                      <div className="text-xs text-ink-3">{finding.auditor}</div>
                    </div>
                    <span className={`shrink-0 text-xs ${finding.is_resolved ? 'text-up' : 'text-warn'}`}>
                      {finding.is_resolved ? 'Çözüldü' : 'Açık'}
                    </span>
                  </li>
                ))}
              </ul>
            </Panel>
          </div>

          <div className="space-y-4">
            <RiskSummary data={data} />
            <AskDocuments key={data.token.symbol} symbol={data.token.symbol} />
            <Documents symbol={data.token.symbol} count={data.document_count} onAdded={report.reload} />
            <Panel title="Son sinyaller">
              {!data.recent_signals.length && <Empty>Henüz sinyal yok.</Empty>}
              <ul className="space-y-2.5">
                {data.recent_signals.map((signal) => (
                  <li key={signal.id}>
                    <div className="flex items-center justify-between gap-2">
                      <DirectionBadge direction={signal.direction} />
                      <span className="text-xs text-ink-3">{relativeTime(signal.created_at)}</span>
                    </div>
                    <p className="mt-1 text-xs text-ink-2">{signal.title}</p>
                    <div className="mt-0.5">
                      <StatusLabel status={signal.status} />
                    </div>
                  </li>
                ))}
              </ul>
            </Panel>
          </div>
        </div>
      )}
    </>
  )
}
