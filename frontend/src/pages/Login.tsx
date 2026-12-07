import { ArrowLeft, CircleAlert, Eye, EyeOff, LoaderCircle } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Landscape } from '../components/Landscape'
import { api, setToken, type SystemInfo } from '../lib/api'
import { useAction } from '../lib/hooks'

const DEMO = { email: 'demo@chainpulse.ai', password: 'demo-password-123' }
const MIN_PASSWORD = 10

type Mode = 'login' | 'register'

export function LoginPage({
  system,
  onAuthenticated,
}: {
  system: SystemInfo | null
  onAuthenticated: () => void
}) {
  const [mode, setMode] = useState<Mode>('login')
  const [step, setStep] = useState<'email' | 'password'>('email')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [reveal, setReveal] = useState(false)
  const { busy, error, run } = useAction()
  const login = mode === 'login'

  const choose = (next: Mode) => {
    setMode(next)
    setStep('email')
    setPassword('')
    setReveal(false)
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (step === 'email') {
      setStep('password')
      return
    }
    const result = await run(() => (login ? api.login(email, password) : api.register(email, password)))
    if (result) {
      setToken(result.access_token)
      onAuthenticated()
    }
  }

  const ready = step === 'email' ? email.length > 0 : password.length >= (login ? 1 : MIN_PASSWORD)

  return (
    <div className="relative min-h-full">
      <Landscape />

      <div className="relative flex min-h-screen flex-col">
        <header className="flex items-center justify-between gap-4 px-5 py-5 md:px-9">
          <span className="flex items-baseline gap-1.5">
            <span className="display text-[24px] leading-none text-ivory">ChainPulse</span>
            <span className="text-[9.5px] font-semibold tracking-[0.22em] text-info">AI</span>
          </span>
          <nav className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => choose('login')}
              aria-pressed={login}
              className={`rounded-full px-4 py-2 text-[13px] backdrop-blur-md ${
                login ? 'bg-white/[0.1] text-ink ring-1 ring-white/15' : 'text-ink-2 hover:text-ink'
              }`}
            >
              Giriş yap
            </button>
            <button
              type="button"
              onClick={() => choose('register')}
              aria-pressed={!login}
              className={`rounded-full px-4 py-2 text-[13px] font-medium ${
                login ? 'bg-ivory text-[#0b0b0c] hover:bg-white' : 'bg-white/[0.1] text-ink ring-1 ring-white/15 backdrop-blur-md'
              }`}
            >
              Hesap oluştur
            </button>
          </nav>
        </header>

        <main className="flex flex-1 flex-col items-center px-5 pt-[11vh] text-center">
          <div className="page-enter flex w-full max-w-[640px] flex-col items-center">
            <h1 className="display text-[46px] leading-[1.02] text-ivory [text-shadow:0_2px_30px_rgb(0_0_0/0.45)] md:text-[76px]">
              Piyasayı sakin bir gözle izleyin
            </h1>
            <p className="mt-5 max-w-[520px] text-[15px] leading-relaxed text-ink/80 md:text-[17px]">
              Kripto haberlerini okuyan, sade Türkçeyle anlatan ve isterseniz sizin kurallarınızla işlem
              açan, kendi bilgisayarınızda çalışan bir yardımcı.
            </p>

            <form onSubmit={submit} className="mt-10 w-full max-w-[460px]">
              <div className="mb-3 flex h-5 items-center justify-center text-[12.5px] text-ink/80">
                {step === 'password' ? (
                  <button
                    type="button"
                    onClick={() => setStep('email')}
                    className="inline-flex items-center gap-1.5 hover:text-ink"
                  >
                    <ArrowLeft size={13} aria-hidden />
                    {email}
                  </button>
                ) : login ? (
                  'Hesabınıza giriş yapın'
                ) : (
                  'Yeni bir hesap oluşturun'
                )}
              </div>

              <div className="flex items-center gap-1 rounded-full bg-black/30 p-1.5 pl-5 shadow-[0_20px_50px_-20px_rgb(0_0_0/0.6)] ring-1 ring-white/[0.14] backdrop-blur-xl transition-shadow focus-within:ring-info/40">
                {step === 'email' ? (
                  <input
                    key="email"
                    type="email"
                    autoComplete="email"
                    required
                    autoFocus
                    placeholder="E-posta adresiniz"
                    aria-label="E-posta"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="capsule-field min-w-0 flex-1 bg-transparent py-2 text-[14.5px] text-ink placeholder:text-ink/55 focus:outline-none"
                  />
                ) : (
                  <>
                    {/* Lets password managers pair the password with the address. */}
                    <input type="email" autoComplete="username" value={email} readOnly hidden />
                    <input
                      key="password"
                      type={reveal ? 'text' : 'password'}
                      autoComplete={login ? 'current-password' : 'new-password'}
                      required
                      minLength={login ? undefined : MIN_PASSWORD}
                      autoFocus
                      placeholder={login ? 'Parolanız' : `Parola (en az ${MIN_PASSWORD} karakter)`}
                      aria-label="Parola"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      className="capsule-field min-w-0 flex-1 bg-transparent py-2 text-[14.5px] text-ink placeholder:text-ink/55 focus:outline-none"
                    />
                    <button
                      type="button"
                      onClick={() => setReveal(!reveal)}
                      aria-label={reveal ? 'Parolayı gizle' : 'Parolayı göster'}
                      aria-pressed={reveal}
                      className="flex size-9 shrink-0 items-center justify-center rounded-full text-ink-2 hover:text-ink"
                    >
                      {reveal ? <EyeOff size={16} aria-hidden /> : <Eye size={16} aria-hidden />}
                    </button>
                  </>
                )}
                <button
                  type="submit"
                  disabled={!ready || busy}
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-ivory px-5 py-2.5 text-[13.5px] font-medium text-[#0b0b0c] hover:bg-white disabled:opacity-50"
                >
                  {busy && <LoaderCircle size={14} className="animate-spin" aria-hidden />}
                  {step === 'email' ? 'Devam et' : login ? 'Giriş yap' : 'Hesap oluştur'}
                </button>
              </div>

              {error && (
                <p
                  role="alert"
                  className="mx-auto mt-4 flex w-fit max-w-full items-center gap-2 rounded-full bg-black/45 px-4 py-2 text-[13px] text-[#f2a7ab] ring-1 ring-down/25 backdrop-blur-xl"
                >
                  <CircleAlert size={14} className="shrink-0" aria-hidden />
                  {error}
                </p>
              )}

              {system?.execution_mode === 'mock' && (
                <button
                  type="button"
                  onClick={() => {
                    choose('login')
                    setEmail(DEMO.email)
                    setPassword(DEMO.password)
                    setStep('password')
                  }}
                  className="mt-4 rounded-full px-4 py-1.5 text-[12.5px] text-ink-2 hover:bg-white/[0.06] hover:text-ink"
                >
                  Demo hesabıyla doldur
                </button>
              )}
            </form>
          </div>
        </main>

        <footer className="flex justify-center px-4 pb-6 pt-10">
          <p className="max-w-[760px] rounded-2xl bg-black/35 px-5 py-3 text-center text-[12px] leading-relaxed text-ink/85 ring-1 ring-white/[0.06] backdrop-blur-xl">
            ChainPulse bir yatırım danışmanı değildir. Bot önce sanal parayla çalışır; gerçek hesap,
            siz iki kilidi de açmadan kullanılmaz.
          </p>
        </footer>
      </div>
    </div>
  )
}
