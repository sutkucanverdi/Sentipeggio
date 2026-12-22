import {
  Activity,
  Bot,
  CandlestickChart,
  CircleUser,
  Compass,
  House,
  LineChart,
  LogOut,
  Newspaper,
  Radar,
  Settings,
  ShieldAlert,
  type LucideIcon,
  PanelLeftClose,
  PanelLeftOpen,
} from 'lucide-react'
import { lazy, Suspense, useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link, Navigate, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import {
  api,
  ApiError,
  getToken,
  SESSION_EXPIRED,
  setToken,
  type AccountEnvironment,
  type BotSettings,
  type RiskProfile,
  type SystemInfo,
} from './lib/api'
import { environmentOf } from './lib/bot'
import { KEYS_CHANGED, SessionContext } from './lib/session'
import { ErrorBoundary } from './components/ErrorBoundary'
import { Logo, LogoMark } from './components/Logo'
import { MarketStrip } from './components/MarketStrip'
import { Splash, useSplash } from './components/Splash'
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

// Long enough not to flicker; a slow start keeps it up until the data is there.
const SPLASH_MS = 350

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

// The desktop menu can fold down to a rail of icons; the choice is remembered.
const SIDEBAR_KEY = 'sentipeggio.sidebar'

function storedCollapsed(): boolean {
  try {
    return localStorage.getItem(SIDEBAR_KEY) === 'collapsed'
  } catch {
    return false
  }
}

const SHORTCUT = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘B' : 'Ctrl B'

/** Ctrl+B (⌘B on a Mac) folds the menu, except while typing. */
function isSidebarShortcut(event: KeyboardEvent): boolean {
  if (event.key.toLowerCase() !== 'b' || !(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey) return false
  const target = event.target as HTMLElement | null
  return !target?.closest('input, textarea, select, [contenteditable="true"]')
}

/** The label of the fold button, with its shortcut. */
function ToggleTip({ children }: { children: string }) {
  return (
    <RailTip>
      <span className="flex items-center gap-2">
        {children}
        <kbd className="rounded-sm border border-line px-1 font-sans text-[11px] text-ink-2">{SHORTCUT}</kbd>
      </span>
    </RailTip>
  )
}

/** The name beside a rail icon, shown on hover or keyboard focus while the menu is folded. */
function RailTip({ children }: { children: ReactNode }) {
  return (
    <span
      aria-hidden
      className="pointer-events-none absolute left-full top-1/2 z-40 ml-2 hidden -translate-y-1/2 whitespace-nowrap rounded-md border border-line bg-raised px-2 py-1 text-[12px] font-normal text-ink md:group-hover:block md:group-focus-visible:block"
    >
      {children}
    </span>
  )
}

function NavItems({ items, collapsed }: { items: NavItem[]; collapsed: boolean }) {
  return (
    <>
      {items.map(({ to, label, icon: Icon }) => (
        <NavLink
          key={to}
          to={to}
          end={to === '/'}
          aria-label={collapsed ? label : undefined}
          className={({ isActive }) =>
            `group relative flex shrink-0 items-center gap-2.5 whitespace-nowrap rounded-md px-2.5 py-1.5 text-[13px] ${
              collapsed ? 'md:justify-center md:px-0' : ''
            } ${
              isActive
                ? 'bg-raised font-medium text-ivory'
                : 'text-ink-2 hover:bg-raised/60 hover:text-ink'
            }`
          }
        >
          <Icon size={16} strokeWidth={1.75} className="shrink-0 text-ink-3 group-aria-[current=page]:text-info" aria-hidden />
          <span className={collapsed ? 'md:hidden' : ''}>{label}</span>
          {collapsed && <RailTip>{label}</RailTip>}
        </NavLink>
      ))}
    </>
  )
}

/** What the bots are doing right now, on every page. */
function BotState({ bot, risk }: { bot: BotSettings | null; risk: RiskProfile | null }) {
  if (!bot || !risk) return null
  const running = [bot.news_trading_enabled && 'haber', risk.auto_trade_enabled && 'olay'].filter(Boolean)
  const [dot, text] = risk.kill_switch_active
    ? ['bg-down', 'Botlar acil durdurmada']
    : running.length
      ? ['bg-up', running.length === 2 ? 'İki bot da açık' : `Bot açık (${running[0]})`]
      : ['bg-ink-3', 'Bot kapalı']
  return (
    <Link to="/autopilot" className="inline-flex items-center gap-1.5 whitespace-nowrap text-[12px] text-ink-2 hover:underline">
      <span className={`size-2 rounded-[1px] ${dot}`} aria-hidden />
      {text}
    </Link>
  )
}

export default function App() {
  const { pathname } = useLocation()
  const [authenticated, setAuthenticated] = useState(() => Boolean(getToken()))
  const [system, setSystem] = useState<SystemInfo | null>(null)
  const [email, setEmail] = useState('')
  const [risk, setRisk] = useState<RiskProfile | null>(null)
  const [environment, setEnvironment] = useState<AccountEnvironment | null>(null)
  const [bot, setBotState] = useState<BotSettings | null>(null)
  const [collapsed, setCollapsed] = useState(storedCollapsed)
  const toggleSidebar = useCallback(() => {
    setCollapsed((current) => {
      try {
        localStorage.setItem(SIDEBAR_KEY, current ? 'open' : 'collapsed')
      } catch {
        // Without storage the menu simply opens expanded next time.
      }
      return !current
    })
  }, [])
  useEffect(() => {
    if (!authenticated) return
    const onKey = (event: KeyboardEvent) => {
      if (!isSidebarShortcut(event)) return
      event.preventDefault()
      toggleSidebar()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [authenticated, toggleSidebar])

  const ready = system !== null && risk !== null && environment !== null && email !== ''
  const splash = useSplash(authenticated, ready, SPLASH_MS, 6000)

  const setBot = useCallback((settings: BotSettings) => {
    setBotState(settings)
    setEnvironment(settings.environment)
  }, [])

  // The bot settings carry the server's view of the active key; the key list is the fallback.
  const refreshEnvironment = useCallback(() => {
    api
      .botSettings()
      .then(setBot)
      .catch(() =>
        api
          .exchangeKeys()
          .then((keys) => setEnvironment(environmentOf(keys)))
          .catch(() => undefined),
      )
  }, [setBot])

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

  const session = useMemo(() => ({ system, environment, bot, setBot }), [system, environment, bot, setBot])

  if (!authenticated) {
    return (
      <LoginPage
        system={system}
        onAuthenticated={() => setAuthenticated(true)}
      />
    )
  }

  const signOut = () => {
    setToken(null)
    setAuthenticated(false)
    setEnvironment(null)
    setRisk(null)
    setBotState(null)
    setEmail('')
  }

  // The emergency switch turns both bots off on the server, so read that back.
  const riskChanged = (profile: RiskProfile) => {
    setRisk(profile)
    refreshEnvironment()
  }

  return (
    <SessionContext.Provider value={session}>
      {splash !== 'done' && <Splash phase={splash} />}
      <div className="flex min-h-full flex-col md:flex-row">
        <aside
          className={`z-30 border-b border-line bg-panel md:sticky md:top-0 md:flex md:h-screen md:shrink-0 md:flex-col md:border-b-0 md:border-r ${
            collapsed ? 'md:w-14' : 'md:w-52'
          }`}
        >
          <div className={`flex h-12 items-center justify-between gap-2 px-4 ${collapsed ? 'md:justify-center md:px-0' : 'md:pr-2'}`}>
            <span className={collapsed ? 'flex md:hidden' : 'flex'}>
              <Logo />
            </span>
            {collapsed ? (
              <button
                type="button"
                onClick={toggleSidebar}
                aria-label="Menüyü aç"
                aria-expanded={false}
                className="group relative hidden size-9 items-center justify-center rounded-md hover:bg-raised md:flex"
              >
                <LogoMark size={20} decorative className="group-hover:hidden group-focus-visible:hidden" />
                <PanelLeftOpen size={17} strokeWidth={1.75} aria-hidden className="hidden text-ink group-hover:block group-focus-visible:block" />
                <ToggleTip>Menüyü aç</ToggleTip>
              </button>
            ) : (
              <button
                type="button"
                onClick={toggleSidebar}
                aria-label="Menüyü daralt"
                aria-expanded
                className="group relative hidden size-8 items-center justify-center rounded-md text-ink-3 hover:bg-raised hover:text-ink md:flex"
              >
                <PanelLeftClose size={16} strokeWidth={1.75} aria-hidden />
                <ToggleTip>Menüyü daralt</ToggleTip>
              </button>
            )}
            <button type="button" onClick={signOut} className="text-[12px] text-ink-2 hover:text-ink md:hidden">
              Çıkış yap
            </button>
          </div>
          <nav
            aria-label="Ana menü"
            className="flex gap-0.5 overflow-x-auto px-2 pb-2 no-scrollbar md:flex-1 md:flex-col md:overflow-visible md:pt-1"
          >
            <NavItems items={NAV_MAIN} collapsed={collapsed} />
            <span aria-hidden className="mx-1 my-1.5 w-px shrink-0 bg-line md:mx-2.5 md:my-2.5 md:h-px md:w-auto" />
            <NavItems items={NAV_ADVANCED} collapsed={collapsed} />
          </nav>
          <div className="hidden border-t border-line p-2 md:block">
            <Link
              to="/bot?tab=account"
              aria-label={`Hesap: ${email}`}
              className="group relative flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[12px] text-ink-2 hover:bg-raised/60 hover:text-ink"
            >
              <CircleUser size={16} strokeWidth={1.75} className="shrink-0 text-ink-3" aria-hidden />
              {collapsed ? <RailTip>{email}</RailTip> : <span className="truncate" title={email}>{email}</span>}
            </Link>
            <button
              type="button"
              onClick={signOut}
              aria-label="Çıkış yap"
              className="group relative flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[12px] text-ink-2 hover:bg-raised/60 hover:text-ink"
            >
              <LogOut size={16} strokeWidth={1.75} className="shrink-0 text-ink-3" aria-hidden />
              {collapsed ? <RailTip>Çıkış yap</RailTip> : 'Çıkış yap'}
            </button>
          </div>
        </aside>

        <div className="min-w-0 flex-1">
          <div className="sticky top-0 z-20 flex min-h-12 flex-wrap items-center justify-between gap-x-6 gap-y-1 border-b border-line bg-base px-4 py-2 md:px-6">
            <MarketStrip enabled={system !== null && system.real_prices !== false} />
            <div className="flex items-center gap-4">
              <BotState bot={bot} risk={risk} />
              <EnvironmentBadge mode={system?.execution_mode} environment={environment} />
            </div>
          </div>
          {risk?.kill_switch_active && (
            <p role="status" className="flex items-center gap-2 border-b border-down/40 bg-down/12 px-4 py-2 text-[13px] font-medium text-down md:px-6">
              <ShieldAlert size={15} aria-hidden />
              Acil durum anahtarı açık: yeni işlem açılmıyor.
              <Link to="/bot" className="underline">
                Ayarlara git
              </Link>
            </p>
          )}
          <main className="mx-auto max-w-[1360px] px-4 pb-10 pt-5 md:px-6">
            <ErrorBoundary key={pathname}>
              <Suspense fallback={<Loading />}>
                <Routes>
                  <Route path="/" element={<HomePage system={system} risk={risk} onRiskChange={setRisk} />} />
                  <Route path="/news" element={<NewsPage />} />
                  <Route path="/autopilot" element={<AutopilotPage risk={risk} />} />
                  <Route path="/coins" element={<CoinsPage system={system} risk={risk} />} />
                  <Route path="/signals" element={<FeedPage system={system} />} />
                  <Route path="/trade" element={<TradePage system={system} risk={risk} />} />
                  <Route path="/token" element={<TokenXrayPage />} />
                  <Route
                    path="/bot"
                    element={<BotSettingsPage email={email} onRiskChange={riskChanged} onAccountDeleted={signOut} />}
                  />
                  <Route path="/history" element={<HistoryPage />} />
                  <Route path="*" element={<Navigate to="/" replace />} />
                </Routes>
              </Suspense>
            </ErrorBoundary>
          </main>
        </div>
      </div>
    </SessionContext.Provider>
  )
}
