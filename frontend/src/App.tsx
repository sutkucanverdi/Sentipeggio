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
  PanelLeftClose,
  PanelLeftOpen,
} from 'lucide-react'
import { lazy, Suspense, useCallback, useEffect, useState, type ReactNode } from 'react'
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
import { Landscape } from './components/Landscape'
import { Logo, LogoMark } from './components/Logo'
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

// The loading screen plays in full once per browser tab; a reload only flashes it.
const SPLASH_SEEN = 'sentipeggio.splash-seen'
const SPLASH_FIRST_MS = 2200
const SPLASH_AGAIN_MS = 900

function splashMinimum(): number {
  try {
    return sessionStorage.getItem(SPLASH_SEEN) ? SPLASH_AGAIN_MS : SPLASH_FIRST_MS
  } catch {
    return SPLASH_FIRST_MS
  }
}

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
        <kbd className="rounded-md bg-white/[0.07] px-1.5 py-px font-sans text-[10.5px] text-ink-3 ring-1 ring-white/10">{SHORTCUT}</kbd>
      </span>
    </RailTip>
  )
}

/** The name beside a rail icon, shown on hover or keyboard focus while the menu is folded. */
function RailTip({ children }: { children: ReactNode }) {
  return (
    <span
      aria-hidden
      className="pointer-events-none absolute left-full top-1/2 z-40 ml-3 hidden -translate-x-1 -translate-y-1/2 whitespace-nowrap rounded-lg bg-raised/95 px-2.5 py-1.5 text-[12px] font-normal text-ink opacity-0 shadow-[0_10px_30px_-12px_rgb(0_0_0/0.8)] ring-1 ring-white/10 backdrop-blur-md transition-all duration-200 group-hover:translate-x-0 group-hover:opacity-100 group-focus-visible:translate-x-0 group-focus-visible:opacity-100 md:block"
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
            `group relative flex shrink-0 items-center gap-3 whitespace-nowrap rounded-xl px-3 py-2 text-[13.5px] ${
              collapsed ? 'md:justify-center md:px-0' : ''
            } ${
              isActive
                ? 'bg-gradient-to-r from-info/[0.17] via-info/[0.06] to-transparent font-medium text-ivory shadow-[inset_0_0_0_1px_rgb(207_178_124/0.16)]'
                : 'text-ink-2 hover:bg-white/[0.04] hover:text-ink'
            }`
          }
        >
          <Icon size={16} strokeWidth={1.6} className="shrink-0 text-ink-3 group-aria-[current=page]:text-info" aria-hidden />
          <span className={collapsed ? 'md:hidden' : 'rail-label'}>{label}</span>
          {collapsed && <RailTip>{label}</RailTip>}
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
  const [minimum, setMinimum] = useState(splashMinimum)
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
  const splash = useSplash(authenticated, ready, minimum, 6000)

  useEffect(() => {
    if (splash !== 'done' || !authenticated) return
    try {
      sessionStorage.setItem(SPLASH_SEEN, '1')
    } catch {
      // Private windows may refuse storage; the screen then plays in full each time.
    }
  }, [splash, authenticated])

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
    return (
      <LoginPage
        system={system}
        onAuthenticated={() => {
          setMinimum(SPLASH_FIRST_MS)
          setAuthenticated(true)
        }}
      />
    )
  }

  const signOut = () => {
    setToken(null)
    setAuthenticated(false)
    setEnvironment(null)
    setRisk(null)
    setEmail('')
  }

  const badge = <EnvironmentBadge mode={system?.execution_mode} environment={environment} />

  return (
    <SessionContext.Provider value={{ system, environment }}>
    <Landscape ambient />
    {splash !== 'done' && <Splash phase={splash} />}
    <div className="relative flex min-h-full flex-col md:flex-row">
      <aside
        className={`sticky top-0 z-30 border-b border-white/[0.05] bg-base/70 backdrop-blur-xl transition-[width] duration-300 ease-[cubic-bezier(0.2,0.7,0.2,1)] md:top-3 md:m-3 md:mr-0 md:flex md:h-[calc(100vh-1.5rem)] md:shrink-0 md:flex-col md:rounded-[22px] md:border-b-0 md:bg-panel/50 md:shadow-[inset_0_1px_0_rgb(255_255_255/0.06),0_0_0_1px_rgb(255_255_255/0.05),0_24px_56px_-30px_rgb(0_0_0/0.85)] ${
          collapsed ? 'md:w-[76px]' : 'md:w-60'
        }`}
      >
        <div className={`flex items-center justify-between gap-2 px-5 pb-5 pt-6 ${collapsed ? 'md:justify-center md:px-0' : 'md:pl-5 md:pr-3'}`}>
          <span className={collapsed ? 'flex md:hidden' : 'rail-label flex'}>
            <Logo size={24} />
          </span>
          {collapsed ? (
            <button
              type="button"
              onClick={toggleSidebar}
              aria-label="Menüyü aç"
              aria-expanded={false}
              className="group relative hidden size-11 items-center justify-center rounded-xl hover:bg-white/[0.05] md:flex"
            >
              <LogoMark size={30} decorative className="transition duration-200 group-hover:scale-75 group-hover:opacity-0 group-focus-visible:scale-75 group-focus-visible:opacity-0" />
              <PanelLeftOpen
                size={18}
                strokeWidth={1.6}
                aria-hidden
                className="absolute scale-75 text-ivory opacity-0 transition duration-200 group-hover:scale-100 group-hover:opacity-100 group-focus-visible:scale-100 group-focus-visible:opacity-100"
              />
              <ToggleTip>Menüyü aç</ToggleTip>
            </button>
          ) : (
            <button
              type="button"
              onClick={toggleSidebar}
              aria-label="Menüyü daralt"
              aria-expanded
              className="rail-label group relative hidden size-8 items-center justify-center rounded-lg text-ink-3 hover:bg-white/[0.05] hover:text-ivory md:flex"
            >
              <PanelLeftClose size={17} strokeWidth={1.6} aria-hidden />
              <ToggleTip>Menüyü daralt</ToggleTip>
            </button>
          )}
          <span className="md:hidden">{badge}</span>
        </div>
        <nav aria-label="Ana menü" className={`flex gap-1 overflow-x-auto px-2 pb-2 [scrollbar-width:none] md:flex-1 md:flex-col md:overflow-visible [&::-webkit-scrollbar]:hidden ${collapsed ? 'md:px-3' : ''}`}>
          <NavItems items={NAV_MAIN} collapsed={collapsed} />
          <span aria-hidden className="mx-1 my-2 w-px shrink-0 bg-line md:hidden" />
          {collapsed ? (
            <span aria-hidden className="mx-auto my-4 hidden h-px w-6 bg-white/10 md:block" />
          ) : (
            <span className="eyebrow rail-label hidden whitespace-nowrap px-3 pb-1.5 pt-6 md:block">Gelişmiş</span>
          )}
          <NavItems items={NAV_ADVANCED} collapsed={collapsed} />
        </nav>
        <div
          className={`mx-3 mb-3 hidden items-center gap-3 rounded-2xl bg-white/[0.03] md:flex ${
            collapsed ? 'flex-col p-2' : 'p-3'
          }`}
        >
          <span
            title={collapsed ? email : undefined}
            aria-hidden
            className="flex size-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-ivory to-info text-[13px] font-semibold uppercase text-[#0b0b0c] shadow-[0_6px_18px_-8px_rgb(207_178_124/0.7)]"
          >
            {email.charAt(0) || '·'}
          </span>
          {collapsed ? (
            <button
              type="button"
              onClick={signOut}
              aria-label="Çıkış yap"
              className="group relative flex size-8 items-center justify-center rounded-full text-ink-3 hover:bg-white/[0.05] hover:text-ink"
            >
              <LogOut size={14} aria-hidden />
              <RailTip>Çıkış yap</RailTip>
            </button>
          ) : (
            <div className="rail-label min-w-0 flex-1">
              <div className="truncate text-[12px] text-ink" title={email}>
                {email}
              </div>
              <button
                type="button"
                onClick={signOut}
                className="mt-0.5 inline-flex items-center gap-1 text-[11.5px] text-ink-3 hover:text-ink"
              >
                <LogOut size={12} aria-hidden />
                Çıkış yap
              </button>
            </div>
          )}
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
