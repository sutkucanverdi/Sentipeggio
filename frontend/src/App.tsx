import {
  Activity,
  Bot,
  CandlestickChart,
  Compass,
  House,
  LineChart,
  LogOut,
  Radar,
  ShieldAlert,
  type LucideIcon,
} from 'lucide-react'
import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import { Navigate, NavLink, Route, Routes } from 'react-router-dom'
import { api, getToken, SESSION_EXPIRED, setToken, type RiskProfile, type SystemInfo } from './lib/api'
import { Loading } from './components/ui'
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

const NAV: { to: string; label: string; icon: LucideIcon }[] = [
  { to: '/', label: 'Özet', icon: House },
  { to: '/coins', label: 'Coin İncele', icon: Compass },
  { to: '/signals', label: 'Sinyaller', icon: Activity },
  { to: '/trade', label: 'İşlem', icon: CandlestickChart },
  { to: '/token', label: 'Token Röntgeni', icon: Radar },
  { to: '/bot', label: 'Bot Ayarları', icon: Bot },
  { to: '/history', label: 'İşlemler ve Kâr/Zarar', icon: LineChart },
]

function ModeBadge({ system }: { system: SystemInfo | null }) {
  if (!system) return null
  const label = system.execution_mode === 'mock' ? 'DEMO · SAHTE PARA' : 'TESTNET · SANAL PARA'
  return (
    <span className="num inline-flex items-center gap-1.5 rounded border border-warn/40 bg-warn/10 px-2 py-0.5 text-[11px] font-semibold text-warn">
      <span className="live-dot size-1.5 rounded-full bg-warn" aria-hidden />
      {label}
    </span>
  )
}

export default function App() {
  const [authenticated, setAuthenticated] = useState(() => Boolean(getToken()))
  const [system, setSystem] = useState<SystemInfo | null>(null)
  const [email, setEmail] = useState('')
  const [risk, setRisk] = useState<RiskProfile | null>(null)

  const refreshRisk = useCallback(() => {
    api.risk().then(setRisk).catch(() => undefined)
  }, [])

  useEffect(() => {
    let retry: number | undefined
    const loadSystem = () => {
      api.system().then(setSystem).catch(() => {
        retry = window.setTimeout(loadSystem, 3000)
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
  }, [authenticated, refreshRisk])

  if (!authenticated) {
    return <LoginPage system={system} onAuthenticated={() => setAuthenticated(true)} />
  }

  const signOut = () => {
    setToken(null)
    setAuthenticated(false)
  }

  return (
    <div className="flex min-h-full flex-col md:flex-row">
      <aside className="border-b border-line bg-panel md:sticky md:top-0 md:flex md:h-screen md:w-56 md:shrink-0 md:flex-col md:border-b-0 md:border-r">
        <div className="flex items-center justify-between gap-2 px-4 py-4">
          <span className="text-[15px] font-extrabold tracking-tight">
            Chain<span className="text-up">Pulse</span>
            <span className="ml-1 text-ink-3">AI</span>
          </span>
          <span className="md:hidden">
            <ModeBadge system={system} />
          </span>
        </div>
        <nav aria-label="Ana menü" className="flex gap-1 overflow-x-auto px-2 pb-2 [scrollbar-width:none] md:flex-1 md:flex-col md:overflow-visible [&::-webkit-scrollbar]:hidden">
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `flex shrink-0 items-center gap-2.5 rounded-md px-3 py-2 text-[13px] transition-colors ${
                  isActive ? 'bg-raised font-semibold text-ink' : 'text-ink-2 hover:text-ink'
                }`
              }
            >
              <Icon size={16} aria-hidden />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="hidden border-t border-line p-3 md:block">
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
        <div className="hidden items-center justify-end gap-3 px-6 pt-4 md:flex">
          <span className="text-xs text-ink-3">AI: {system?.llm_provider ?? '—'}</span>
          <ModeBadge system={system} />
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
        <main className="p-4 md:p-6 md:pt-2">
          <Suspense fallback={<Loading />}>
            <Routes>
              <Route path="/" element={<HomePage system={system} risk={risk} onRiskChange={setRisk} />} />
              <Route path="/coins" element={<CoinsPage system={system} risk={risk} />} />
              <Route path="/signals" element={<FeedPage system={system} />} />
              <Route path="/trade" element={<TradePage system={system} risk={risk} />} />
              <Route path="/token" element={<TokenXrayPage />} />
              <Route path="/bot" element={<BotSettingsPage onRiskChange={setRisk} />} />
              <Route path="/history" element={<HistoryPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </main>
      </div>
    </div>
  )
}
