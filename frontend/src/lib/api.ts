import { serverMessage, validationMessage } from './serverText'

export type Direction = 'long' | 'short' | 'neutral'
export type SignalStatus =
  | 'detected'
  | 'awaiting_confirmation'
  | 'confirmed'
  | 'executed'
  | 'rejected'
  | 'expired'
export type RiskLevel = 'low' | 'medium' | 'high' | 'critical'
export type Severity = 'info' | 'low' | 'medium' | 'high' | 'critical'
export type ExchangeId = 'binance' | 'bybit' | 'okx' | 'gate'

export interface Signal {
  id: string
  token_symbol: string
  event_type: string
  direction: Direction
  status: SignalStatus
  source: string
  title: string
  payload: Record<string, unknown>
  rule_score: number
  llm_sentiment: number | null
  llm_risk_level: RiskLevel | null
  llm_summary: string | null
  composite_score: number
  baseline_price: string | null
  last_price: string | null
  price_move: string | null
  confirmed_at: string | null
  expires_at: string | null
  rejection_reason: string | null
  created_at: string
  updated_at: string
}

export interface Token {
  id: string
  symbol: string
  name: string
  chain: string
  cex_symbol: string | null
  price_usd: string | null
  market_cap_usd: string | null
  circulating_supply: string | null
}

export interface Unlock {
  id: string
  unlock_at: string
  category: string
  amount_tokens: string
  value_usd: string
}

export interface Proposal {
  id: string
  title: string
  summary: string
  state: 'active' | 'passed' | 'rejected' | 'closed'
  category: string
  approval_ratio: string
  ends_at: string | null
  url: string | null
}

export interface Finding {
  id: string
  auditor: string
  severity: Severity
  title: string
  description: string
  is_resolved: boolean
  report_url: string | null
}

export interface DueDiligence {
  token: Token
  risk_score: number
  risk_factors: { label: string; points: number }[]
  unlocks: Unlock[]
  proposals: Proposal[]
  findings: Finding[]
  recent_signals: Signal[]
  document_count: number
}

export interface SearchHit {
  id: string
  title: string
  source_uri: string
  content: string
  score: number
}

/** "testnet": the venue's test environment, play money. "live": real money. */
export type KeyEnvironment = 'testnet' | 'live'
/** The environment of the user's active exchange key, or "none" without one. */
export type AccountEnvironment = KeyEnvironment | 'none'

export interface ExchangeKey {
  id: string
  exchange: ExchangeId
  label: string
  key_preview: string
  permissions: { verified?: boolean }
  validated_at: string | null
  is_active: boolean
  /** Older servers leave it out; those keys are testnet keys. */
  environment?: KeyEnvironment
}

export interface AccountPosition {
  symbol: string
  /** False: it exists on the exchange but this app did not open it and does not manage it. */
  tracked: boolean
  side: string
  contracts: string | number
  entry_price: string | number | null
  unrealized_pnl: string | number | null
}

export interface ExchangeAccount {
  exchange: ExchangeId
  environment: KeyEnvironment
  equity_usdt: string | number | null
  available_usdt: string | number | null
  positions: AccountPosition[]
  checked_at: string
}

export interface DexWallet {
  id: string
  label: string
  chain_id: number
  address: string
  router_address: string
  max_slippage_bps: number
  max_gas_gwei: string
  is_active: boolean
}

export interface RiskProfile {
  auto_trade_enabled: boolean
  kill_switch_active: boolean
  kill_switch_at: string | null
  max_capital_per_trade: string
  max_leverage: number
  stop_loss_pct: string
  tp1_pct: string
  tp2_pct: string
  tp1_fraction: string
  trailing_stop_pct: string | null
  max_slippage_bps: number
  daily_loss_limit_pct: string
  max_open_positions: number
  min_signal_score: number
  dex_max_pool_share: string
}

export type RiskProfileInput = Omit<RiskProfile, 'kill_switch_active' | 'kill_switch_at'>

export interface Position {
  id: string
  signal_id: string | null
  symbol: string
  venue_type: 'cex' | 'dex'
  venue: string
  direction: Direction
  status: 'open' | 'closed'
  entry_price: string
  amount: string
  remaining_amount: string
  leverage: number
  margin_usd: string
  stop_price: string
  tp1_price: string | null
  tp2_price: string | null
  tp1_filled: boolean
  realized_pnl_usd: string
  fees_usd: string
  close_reason: string | null
  opened_at: string
  closed_at: string | null
}

export interface Order {
  id: string
  symbol: string
  venue: string
  execution_mode: string
  side: 'buy' | 'sell'
  role: 'entry' | 'stop_loss' | 'take_profit' | 'close'
  order_type: string
  status: string
  amount: string
  trigger_price: string | null
  avg_fill_price: string | null
  error: string | null
  position_id: string | null
  created_at: string
  updated_at: string
}

export interface PositionMark {
  id: string
  last_price: string | null
  unrealized_pnl_usd?: string | null
  total_pnl_usd?: string | null
  return_on_margin?: string | null
}

export interface PnlSummary {
  total_realized_usd: string
  total_fees_usd: string
  closed_trades: number
  wins: number
  losses: number
  win_rate: number
  average_win_usd: string
  average_loss_usd: string
  profit_factor: number | null
  max_drawdown_usd: string
  open_positions: number
  curve: { time: string; cumulative_pnl: string }[]
}

export interface Candle {
  time: string
  open: string
  high: string
  low: string
  close: string
  volume: string
}

export interface CandleSet {
  symbol: string
  timeframe: Timeframe
  simulated: boolean
  candles: Candle[]
}

export type Timeframe = '15m' | '1h' | '4h' | '1d'

export interface ManualTradeResult {
  /** "filled", "pending" (a limit entry resting on the exchange), "blocked", ... */
  status: string
  reason: string
  position: Position | null
}

/** A limit entry resting on the exchange; its bracket goes on when it fills. */
export interface PendingEntry {
  id: string
  symbol: string
  direction: 'long' | 'short'
  price: string
  amount: string
  filled_amount: string
  leverage: number
  stop_loss_pct: string
  tp1_pct: string
  tp2_pct: string
  created_at: string
}

export interface Simulation {
  paths: number
  trades_per_path: number
  expected_per_trade_pct: number
  median_final_equity: number
  p05_final_equity: number
  p95_final_equity: number
  median_max_drawdown_pct: number
  p95_max_drawdown_pct: number
  probability_of_loss: number
  probability_of_halving: number
  curves: { p05: number[]; p50: number[]; p95: number[] }
}

export interface Channel {
  id: string
  kind: 'webhook' | 'telegram'
  label: string
  is_active: boolean
  signing_secret?: string | null
}

export interface SystemInfo {
  execution_mode: 'mock' | 'testnet'
  llm_provider: string
  /** True only when the server runs with LIVE_TRADING_ENABLED=true. */
  live_trading_enabled?: boolean
  /** Older name of the same flag. */
  live_trading_available?: boolean
  real_prices?: boolean
}

export const liveTradingEnabled = (system: SystemInfo | null | undefined): boolean =>
  Boolean(system?.live_trading_enabled ?? system?.live_trading_available)

// News -------------------------------------------------------------------------------
export type NewsDirection = 'long' | 'short' | 'neutral'

export interface NewsItem {
  id: string
  source: string
  title: string
  url: string | null
  summary: string
  published_at: string | null
  fetched_at: string
  coins: string[]
  analyzed: boolean
  /** False when simple word rules scored it because the model could not be reached. */
  read_by_ai: boolean
  impact: number | null
  direction: NewsDirection | null
  main_coin: string | null
  summary_tr: string
}

export interface NewsSource {
  name: string
  kind: 'rss' | 'binance' | 'cryptopanic'
  enabled: boolean
  last_ok_at: string | null
  last_error: string | null
  items_24h: number
}

export interface NewsQuery {
  coin?: string
  limit?: number
  min_impact?: number
  before?: string
}

// Bot --------------------------------------------------------------------------------
export type ApprovalMode = 'auto' | 'always' | 'threshold'

export interface BotSettings {
  news_trading_enabled: boolean
  min_news_impact: number
  approval_mode: ApprovalMode
  approval_above_margin_usd: string | number
  approval_above_leverage: number
  max_leverage: number
  kill_switch_active: boolean
  environment: AccountEnvironment
  live_trading_available: boolean
}

/** How many headlines reached each of the bot's gates; every count is part of the one before. */
export interface BotActivity {
  hours: number
  collected: number
  read_by_ai: number
  fresh: number
  directional: number
  tradable: number
  above_threshold: number
  decisions: number
  executed: number
  best_impact: number | null
  min_impact: number
  last_collected_at: string | null
  last_read_at: string | null
}

export interface BotSettingsInput {
  news_trading_enabled: boolean
  min_news_impact: number
  approval_mode: ApprovalMode
  approval_above_margin_usd: number
  approval_above_leverage: number
}

export type DecisionStatus =
  | 'skipped'
  | 'awaiting_approval'
  | 'approved'
  | 'rejected'
  | 'expired'
  | 'executed'
  | 'blocked'
  | 'failed'

export interface BotDecision {
  id: string
  article: {
    id: string
    title: string
    source: string
    url: string | null
    impact: number | null
    direction: NewsDirection | null
  } | null
  symbol: string
  direction: 'long' | 'short' | 'none'
  leverage: number
  /** 0-100 */
  confidence: number
  margin_usd: string | number | null
  reasoning_tr: string
  status: DecisionStatus
  reason: string
  position_id: string | null
  created_at: string
  expires_at: string | null
  decided_at: string | null
}

export interface BotReport {
  id: string
  period_start: string
  period_end: string
  body_tr: string
  model: string
  created_at: string
}

export type TrackHorizon = '1h' | '4h' | '24h'

export interface TrackStats {
  count: number
  hits: number
  hit_rate: number | null
  hit_low: number | null
  hit_high: number | null
  avg_return: number | null
  always_long_return: number | null
}

export interface TrackGroup {
  key: 'threshold' | 'all' | 'traded' | 'skipped'
  label: string
  horizons: Record<TrackHorizon, TrackStats>
}

export interface TrackRecent {
  symbol: string
  direction: 'long' | 'short'
  impact: number
  title: string
  source: string
  entry_at: string
  entry_price: string | null
  moves: Record<TrackHorizon, number | null>
}

export interface TrackRecord {
  min_impact: number
  fee_round_trip: number
  verdict: string
  verdict_level: 'waiting' | 'no_edge' | 'edge'
  groups: TrackGroup[]
  recent: TrackRecent[]
  recorded: number
  pending: number
}

export interface CoinCard {
  symbol: string
  name: string
  price: string | null
  change_24h: number | null
  tradable: boolean
}

export type Outcome = 'up' | 'flat' | 'down'

export interface PriceAlert {
  id: string
  symbol: string
  direction: 'above' | 'below'
  price: string
  note: string
  is_active: boolean
  created_at: string
  triggered_at: string | null
  triggered_price: string | null
  delivered: number | null
}

export type DcaCurrency = 'TRY' | 'USD'
export type DcaFrequency = 'week' | 'month'

export interface DcaResult {
  symbol: string
  currency: DcaCurrency
  amount: number
  frequency: DcaFrequency
  start: string
  buys: number
  invested: number
  coins: number
  value: number
  profit: number
  profit_pct: number
  average_cost: number
  current_price: number
  worst_pct: number
  lump_sum_value: number
  usd_hold_value: number | null
  points: { date: string; invested: number; value: number }[]
}

export interface Odds {
  up: number
  flat: number
  down: number
  most_likely: Outcome
}

export interface CoinOutlook {
  symbol: string
  name: string
  horizon_days: number
  generated_at: string
  source: string
  facts: {
    price: number
    change_24h: number | null
    change_7d: number | null
    change_30d: number | null
    volatility: 'sakin' | 'normal' | 'hareketli'
    weekly_swing: number
    trend: 'up' | 'down'
  }
  price_only: {
    odds: Odds
    low: number
    high: number
    band: number
    similar_days: number
    reasons: string[]
  }
  with_news: Odds
  news: {
    available: boolean
    score: number
    summary: string
    positives: string[]
    negatives: string[]
    model: string
    shift: number
    headlines: { title: string; link: string | null; source: string; published_at: string | null }[]
  }
  replay: {
    days: number
    hit_rate: number | null
    baseline_hit_rate: number | null
    brier: number
    baseline_brier: number
    range_rate: number | null
  }
  track: Record<'price' | 'news', { resolved: number; hits: number; pending: number }>
  tradable: boolean
}

const TOKEN_KEY = 'sentipeggio.session'

// sessionStorage can throw in locked-down browsers; the app then keeps the token in memory.
let memoryToken: string | null = null

export function getToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY) ?? memoryToken
  } catch {
    return memoryToken
  }
}

export function setToken(token: string | null): void {
  memoryToken = token
  try {
    if (token) sessionStorage.setItem(TOKEN_KEY, token)
    else sessionStorage.removeItem(TOKEN_KEY)
  } catch {
    // memoryToken already holds it
  }
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string | undefined

  constructor(status: number, message: string, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

export const SESSION_EXPIRED = 'sentipeggio:session-expired'

function detailMessage(detail: unknown): { message: string; code?: string } {
  if (typeof detail === 'string') return { message: serverMessage(detail) }
  if (Array.isArray(detail)) {
    return { message: validationMessage(detail[0]) }
  }
  if (detail && typeof detail === 'object') {
    const object = detail as { message?: string; code?: string }
    return { message: serverMessage(object.message ?? 'İstek başarısız'), code: object.code }
  }
  return { message: 'İstek başarısız' }
}

export const RATE_LIMITED_MESSAGE = 'Çok sık istek gönderildi. Bir dakika bekleyip yeniden deneyin.'

// The server's generic limit messages are English; specific ones are already Turkish.
const GENERIC_LIMIT_DETAILS = new Set(['rate limit exceeded', 'too many attempts, slow down'])

/** The error for a failed response: the server's detail, or a plain note for a generic 429. */
export function responseError(status: number, detail: unknown): ApiError {
  if (status === 429 && (typeof detail !== 'string' || GENERIC_LIMIT_DETAILS.has(detail))) {
    return new ApiError(429, RATE_LIMITED_MESSAGE, 'rate_limited')
  }
  // A proxy's error page has no detail: the API is down or restarting.
  if (status >= 500 && detail === undefined) {
    return new ApiError(status, 'Sunucu şu an yanıt vermiyor. Biraz sonra yeniden deneyin.')
  }
  const { message, code } = detailMessage(detail)
  return new ApiError(status, message, code)
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')

  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, { ...init, headers })
  } catch {
    throw new ApiError(0, 'Sunucuya ulaşılamıyor')
  }

  if (response.status === 401 && token) {
    setToken(null)
    window.dispatchEvent(new Event(SESSION_EXPIRED))
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { detail?: unknown }
    throw responseError(response.status, body.detail)
  }
  return (response.status === 204 ? undefined : await response.json()) as T
}

/** "?a=1&b=x" from the defined, non-empty values; "" when there are none. */
export function queryString(query: object): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query) as [string, unknown][]) {
    if (value === undefined || value === null || value === '') continue
    params.set(key, String(value))
  }
  const text = params.toString()
  return text ? `?${text}` : ''
}

const post = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) })

export const api = {
  system: () => request<SystemInfo>('/system'),
  login: (email: string, password: string) =>
    post<{ access_token: string }>('/auth/login', { email, password }),
  register: (email: string, password: string) =>
    post<{ access_token: string }>('/auth/register', { email, password }),
  changePassword: (current_password: string, new_password: string) =>
    post<{ access_token: string }>('/auth/password', { current_password, new_password }),
  deleteAccount: (password: string) => post<void>('/auth/delete-account', { password }),
  me: () => request<{ id: string; email: string }>('/auth/me'),

  signals: (limit = 60) => request<Signal[]>(`/signals?limit=${limit}`),
  demoSignal: (scenario: string, symbol: string) =>
    post<Signal>('/demo/signals', { scenario, symbol }),
  demoMove: (id: string, body: { move_pct?: string; with_signal?: boolean } = {}) =>
    post<Signal>(`/demo/signals/${id}/market-move`, body),

  tokens: () => request<Token[]>('/tokens'),
  coins: () => request<CoinCard[]>('/outlook'),
  outlook: (symbol: string) => request<CoinOutlook>(`/outlook/${symbol}`),
  dca: (
    symbol: string,
    query: { amount: number; currency: DcaCurrency; frequency: DcaFrequency; months: number },
  ) =>
    request<DcaResult>(
      `/outlook/${symbol}/dca?amount=${encodeURIComponent(query.amount)}&currency=${query.currency}` +
        `&frequency=${query.frequency}&months=${query.months}`,
    ),
  alerts: () => request<PriceAlert[]>('/alerts'),
  addAlert: (body: { symbol: string; direction: 'above' | 'below'; price: string; note?: string }) =>
    post<PriceAlert>('/alerts', body),
  deleteAlert: (id: string) => request<void>(`/alerts/${id}`, { method: 'DELETE' }),
  dueDiligence: (symbol: string) => request<DueDiligence>(`/tokens/${symbol}/due-diligence`),
  search: (symbol: string, q: string) =>
    request<SearchHit[]>(`/tokens/${symbol}/search?q=${encodeURIComponent(q)}`),
  ask: (symbol: string, question: string) =>
    post<AskAnswer>(`/tokens/${symbol}/ask`, { question }),
  uploadPdf: (symbol: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<{ chunks_added: number }>(`/tokens/${symbol}/documents/pdf`, {
      method: 'POST',
      body: form,
    })
  },

  exchangeKeys: () => request<ExchangeKey[]>('/exchange-keys'),
  addExchangeKey: (body: {
    exchange: ExchangeId
    label: string
    api_key: string
    api_secret: string
    passphrase?: string
    environment?: KeyEnvironment
  }) => post<ExchangeKey>('/exchange-keys', body),
  deleteExchangeKey: (id: string) => request<void>(`/exchange-keys/${id}`, { method: 'DELETE' }),
  exchangeAccount: (id: string) =>
    request<ExchangeAccount>(`/exchange-keys/${encodeURIComponent(id)}/account`),
  closeVenuePosition: (id: string, symbol: string) =>
    post<void>(`/exchange-keys/${encodeURIComponent(id)}/positions/close`, { symbol }),

  news: (query: NewsQuery = {}) => request<NewsItem[]>(`/news${queryString(query)}`),
  newsSources: () => request<NewsSource[]>('/news/sources'),

  botSettings: () => request<BotSettings>('/bot/settings'),
  botActivity: (hours = 24) => request<BotActivity>(`/bot/activity?hours=${hours}`),
  saveBotSettings: (body: BotSettingsInput) =>
    request<BotSettings>('/bot/settings', { method: 'PUT', body: JSON.stringify(body) }),
  decisions: (query: { status?: DecisionStatus; limit?: number } = {}) =>
    request<BotDecision[]>(`/bot/decisions${queryString(query)}`),
  approveDecision: (id: string) =>
    post<BotDecision>(`/bot/decisions/${encodeURIComponent(id)}/approve`),
  rejectDecision: (id: string) =>
    post<BotDecision>(`/bot/decisions/${encodeURIComponent(id)}/reject`),
  reports: (limit = 10) => request<BotReport[]>(`/bot/reports?limit=${limit}`),
  createReport: () => post<BotReport>('/bot/reports'),
  trackRecord: () => request<TrackRecord>('/bot/track-record'),

  wallets: () => request<DexWallet[]>('/dex-wallets'),
  addWallet: (body: {
    label: string
    chain_id: number
    router_address: string
    private_key?: string
    max_slippage_bps: number
    max_gas_gwei: string
  }) => post<DexWallet>('/dex-wallets', body),
  deleteWallet: (id: string) => request<void>(`/dex-wallets/${id}`, { method: 'DELETE' }),

  risk: () => request<RiskProfile>('/risk/profile'),
  saveRisk: (body: RiskProfileInput) =>
    request<RiskProfile>('/risk/profile', { method: 'PUT', body: JSON.stringify(body) }),
  killSwitch: (active: boolean) =>
    post<{ kill_switch_active: boolean; closed: string[]; failed: string[] }>('/risk/kill-switch', {
      active,
    }),
  simulate: (body: Record<string, number>) => post<Simulation>('/risk/simulate', body),

  positions: () => request<Position[]>('/trades/positions'),
  orders: () => request<Order[]>('/trades/orders?limit=50'),
  pnl: () => request<PnlSummary>('/trades/pnl'),
  manualTrade: (body: {
    symbol: string
    direction: 'long' | 'short'
    leverage: number
    request_id: string
    /** Optional; omitted values come from the risk profile. */
    margin_usdt?: string
    stop_loss_pct?: string
    tp1_pct?: string
    tp2_pct?: string
    /** Set: a limit entry rests at this price instead of entering at the market. */
    limit_price?: string
  }) => post<ManualTradeResult>('/trades/manual', body),
  pendingEntries: () => request<PendingEntry[]>('/trades/orders/pending'),
  cancelEntry: (id: string) =>
    post<ManualTradeResult>(`/trades/orders/${encodeURIComponent(id)}/cancel`, {}),
  closePosition: (id: string, fraction = 1, requestId = 'full') =>
    post<Position>(`/trades/positions/${id}/close`, { fraction: String(fraction), request_id: requestId }),
  liveMarks: () => request<PositionMark[]>('/trades/positions/live'),
  ordersFor: (market: string) =>
    request<Order[]>(`/trades/orders?limit=200&symbol=${encodeURIComponent(market)}`),
  candles: (symbol: string, timeframe: Timeframe, limit = 120) =>
    request<CandleSet>(`/tokens/${symbol}/candles?timeframe=${timeframe}&limit=${limit}`),

  channels: () => request<Channel[]>('/notifications'),
  addChannel: (body: { kind: string; label: string; target: string }) =>
    post<Channel>('/notifications', body),
  deleteChannel: (id: string) => request<void>(`/notifications/${id}`, { method: 'DELETE' }),
  testChannels: () => post<{ delivered: number }>('/notifications/test'),
}

/** Server-sent signal updates over fetch, so the token can stay in a header. */
export async function streamSignals(onSignal: (signal: Signal) => void, abort: AbortSignal) {
  const response = await fetch('/api/v1/signals/stream', {
    headers: { Authorization: `Bearer ${getToken() ?? ''}` },
    signal: abort,
  })
  if (!response.ok || !response.body) throw new ApiError(response.status, 'Akış açılamadı')

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) return
    buffer += value
    const frames = buffer.split('\n\n')
    buffer = frames.pop() ?? ''
    for (const frame of frames) {
      const data = frame.split('\n').find((line) => line.startsWith('data: '))
      if (frame.startsWith('event: signal') && data) onSignal(JSON.parse(data.slice(6)) as Signal)
    }
  }
}

export interface AskCitation {
  id: string
  title: string
  source_uri: string
  snippet: string
  score: number
}

export interface AskAnswer {
  answer: string
  answerable: boolean
  /** False when the answer claims something but points to none of the documents. */
  grounded: boolean
  /** 'offline-extract' when no AI key is configured; empty when no document was searched. */
  model: string
  citations: AskCitation[]
  documents_searched: number
}
