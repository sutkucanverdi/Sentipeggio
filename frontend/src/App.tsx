import {
  Activity,
  Bot,
  CandlestickChart,
  Compass,
  House,
  LineChart,
  LogOut,
  Newspaper,
  Radar,
  Settings,
  ShieldAlert,
  type LucideIcon,
} from 'lucide-react'
import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import { Navigate, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import {
  api,
  ApiError,
  getToken,
  SESSION_EXPIRED,
  setToken,
  type AccountEnvironment,
  type RiskProfile,
  type SystemInfo,
} from './lib/api'
import { environmentOf } from './lib/bot'
import { KEYS_CHANGED, SessionContext } from './lib/session'
import { EnvironmentBadge, Loading } from './components/ui'
import { FeedPage } from './pages/Feed'
import { HomePage } from './pages/Home'
import { LoginPage } from './pages/Login'

// The chart libraries are heavy, so the pages that use them load on demand.
const TokenXrayPage = lazy(() =>
  import('./pages/TokenXray').then((module) => ({ default: module.TokenXrayPage })),
)
const BotSettingsPage = lazy(() =>
  import('./pages/BotSettings').then((module) => ({ default: module.BotSettingsPage })),
)
const TradePage = lazy(() =>
  import('./pages/Trade').then((module) => ({ default: module.TradePage })),
)
const CoinsPage = lazy(() =>
  import('./pages/Coins').then((module) => ({ default: module.CoinsPage })),
)
const HistoryPage = lazy(() =>
  import('./pages/History').then((module) => ({ default: module.HistoryPage })),
)
const NewsPage = lazy(() => import('./pages/News').then((module) => ({ default: module.NewsPage })))
const AutopilotPage = lazy(() =>
  import('./pages/Autopilot').then((module) => ({ default: module.AutopilotPage })),
)

type NavItem = { to: string; label: string; icon: LucideIcon }

// What most people need, in the order they meet it.
const NAV_MAIN: NavItem[] = [
  { to: '/', label: 'Özet', icon: House },
  { to: '/news', label: 'Canlı Haberler', icon: Newspaper },
  { to: '/coins', label: 'Coin İncele', icon: Compass },
  { to: '/autopilot', label: 'Otomatik Pilot', icon: Bot },
  { to: '/history', label: 'İşlemlerim', icon: LineChart },
  { to: '/bot', label: 'Bot Ayarları', icon: Settings },
]

// Tools for people who already know what they are looking at.
const NAV_ADVANCED: NavItem[] = [
  { to: '/trade', label: 'Grafik ve Elle İşlem', icon: CandlestickChart },
  { to: '/signals', label: 'Olay Sinyalleri', icon: Activity },
  { to: '/token', label: 'Token Röntgeni', icon: Radar },
]

function NavItems({ items }: { items: NavItem[] }) {
  return (
    <>
      {items.map(({ to, label, icon: Icon }) => (
        <NavLink
          key={to}
          to={to}
          end={to === '/'}
          className={({ isActive }) =>
            `group flex shrink-0 items-center gap-3 rounded-lg px-3 py-2 text-[13.5px] transition-colors ${
              isActive ? 'bg-white/[0.06] font-medium text-ink' : 'text-ink-2 hover:bg-white/[0.03] hover:text-ink'
            }`
          }
        >
          <Icon size={16} strokeWidth={1.6} className="text-ink-3 group-aria-[current=page]:text-info" aria-hidden />
          {label}
        </NavLink>
      ))}
    </>
  )
}

export default function App() {
  // Keys the page wrapper, so each page settles in when the route changes.
  const location = useLocation()
  const [authenticated, setAuthenticated] = useState(() => Boolean(getToken()))
  const [system, setSystem] = useState<SystemInfo | null>(null)
  const [email, setEmail] = useState('')
  const [risk, setRisk] = useState<RiskProfile | null>(null)
  const [environment, setEnvironment] = useState<AccountEnvironment | null>(null)

  // The bot settings carry the server's view of the active key; the key list is the fallback.
  const refreshEnvironment = useCallback(() => {
    api
      .botSettings()
      .then((settings) => setEnvironment(settings.environment))
      .catch(() =>
        api
          .exchangeKeys()
          .then((keys) => setEnvironment(environmentOf(keys)))
          .catch(() => undefined),
      )
  }, [])

  const refreshRisk = useCallback(() => {
    api.risk().then(setRisk).catch(() => undefined)
  }, [])

  useEffect(() => {
    let retry: number | undefined
    const loadSystem = () => {
      api.system().then(setSystem).catch((error: unknown) => {
        // A rate-limited server is not helped by a retry every 3 seconds.
        const wait = error instanceof ApiError && error.status === 429 ? 30_000 : 3000
        retry = window.setTimeout(loadSystem, wait)
      })
    }
    loadSystem()
    const expire = () => setAuthenticated(false)
    window.addEventListener(SESSION_EXPIRED, expire)
    return () => {
      window.clearTimeout(retry)
      window.removeEventListener(SESSION_EXPIRED, expire)
    }
  }, [])

  useEffect(() => {
    if (!authenticated) return
    api.me().then((user) => setEmail(user.email)).catch(() => undefined)
    refreshRisk()
    refreshEnvironment()
    window.addEventListener(KEYS_CHANGED, refreshEnvironment)
    return () => window.removeEventListener(KEYS_CHANGED, refreshEnvironment)
  }, [authenticated, refreshRisk, refreshEnvironment])

  if (!authenticated) {
    return <LoginPage system={system} onAuthenticated={() => setAuthenticated(true)} />
  }

  const signOut = () => {
    setToken(null)
    setAuthenticated(false)
    setEnvironment(null)
  }

  const badge = <EnvironmentBadge mode={system?.execution_mode} environment={environment} />

  return (
    <SessionContext.Provider value={{ system, environment }}>
    <div className="flex min-h-full flex-col md:flex-row">
      <aside className="sticky top-0 z-30 border-b border-white/[0.05] bg-base/75 backdrop-blur-xl md:flex md:h-screen md:w-60 md:shrink-0 md:flex-col md:border-b-0 md:border-r md:border-white/[0.04] md:bg-transparent md:backdrop-blur-none">
        <div className="flex items-center justify-between gap-2 px-5 pb-5 pt-6">
          <span className="flex items-baseline gap-1.5">
            <span className="display text-[24px] leading-none text-ivory">ChainPulse</span>
            <span className="text-[9.5px] font-semibold tracking-[0.22em] text-info">AI</span>
          </span>
          <span className="md:hidden">{badge}</span>
        </div>
        <nav aria-label="Ana menü" className="flex gap-1 overflow-x-auto px-2 pb-2 [scrollbar-width:none] md:flex-1 md:flex-col md:overflow-visible [&::-webkit-scrollbar]:hidden">
          <NavItems items={NAV_MAIN} />
          <span aria-hidden className="mx-1 my-2 w-px shrink-0 bg-line md:hidden" />
          <span className="eyebrow hidden px-3 pb-1.5 pt-6 md:block">Gelişmiş</span>
          <NavItems items={NAV_ADVANCED} />
        </nav>
        <div className="hidden border-t border-white/[0.04] px-5 py-4 md:block">
          <div className="mb-2 truncate text-xs text-ink-3" title={email}>
            {email}
          </div>
          <button
            type="button"
            onClick={signOut}
            className="inline-flex items-center gap-1.5 text-xs text-ink-2 hover:text-ink"
          >
            <LogOut size={13} aria-hidden />
            Çıkış yap
          </button>
        </div>
      </aside>

      <div className="min-w-0 flex-1">
        <div className="sticky top-0 z-20 hidden items-center justify-end gap-4 bg-gradient-to-b from-base/85 via-base/60 to-transparent px-10 pb-4 pt-5 backdrop-blur-md md:flex">
          <span className="text-[12px] text-ink-3">Yapay zekâ: {system?.llm_provider ?? '—'}</span>
          {badge}
        </div>
        {risk?.kill_switch_active && (
          <div
            role="status"
            className="mx-4 mt-4 flex items-center gap-2 rounded-md border border-down/40 bg-down/10 px-3 py-2 text-[13px] font-semibold text-down md:mx-6"
          >
            <ShieldAlert size={16} aria-hidden />
            Acil durum anahtarı aktif: yeni pozisyon açılmıyor.
          </div>
        )}
        <main className="mx-auto max-w-[1240px] p-4 md:px-10 md:pb-12 md:pt-2">
          <Suspense fallback={<Loading />}>
            <div key={location.pathname} className="page-enter">
            <Routes>
              <Route path="/" element={<HomePage system={system} risk={risk} onRiskChange={setRisk} />} />
              <Route path="/news" element={<NewsPage />} />
              <Route path="/autopilot" element={<AutopilotPage risk={risk} onEnvironment={setEnvironment} />} />
              <Route path="/coins" element={<CoinsPage system={system} risk={risk} />} />
              <Route path="/signals" element={<FeedPage system={system} />} />
              <Route path="/trade" element={<TradePage system={system} risk={risk} />} />
              <Route path="/token" element={<TokenXrayPage />} />
              <Route path="/bot" element={<BotSettingsPage onRiskChange={setRisk} />} />
              <Route path="/history" element={<HistoryPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
            </div>
          </Suspense>
        </main>
      </div>
    </div>
    </SessionContext.Provider>
  )
}
