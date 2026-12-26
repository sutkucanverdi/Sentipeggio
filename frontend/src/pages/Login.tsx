import { CircleAlert, Eye, EyeOff, LoaderCircle } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Logo } from '../components/Logo'
import { Scenery } from '../components/Scenery'
import { ScenePicker } from '../components/ScenePicker'
import { api, setToken, type SystemInfo } from '../lib/api'
import { useAction } from '../lib/hooks'
import { SOURCE_URL } from '../lib/source'
import { useScene } from '../lib/useScene'

const MIN_PASSWORD = 10

const field =
  'bar-field h-12 w-full min-w-0 bg-transparent px-5 text-[16px] text-white placeholder:text-white/70 sm:text-[15px] focus:outline-none'

export function LoginPage({
  system,
  onAuthenticated,
}: {
  system: SystemInfo | null
  onAuthenticated: () => void
}) {
  const [login, setLogin] = useState(true)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [reveal, setReveal] = useState(false)
  const { busy, error, run, setError } = useAction()
  const { time, picked, pick } = useScene()

  const choose = (next: boolean) => {
    if (next === login) return
    setLogin(next)
    setPassword('')
    setReveal(false)
    setError(null)
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const result = await run(() => (login ? api.login(email, password) : api.register(email, password)))
    if (result) {
      setToken(result.access_token)
      onAuthenticated()
    }
  }

  return (
    <div className="relative isolate flex min-h-full flex-col">
      <Scenery time={time} horizon={0.73} className="-z-10" />
      {/* Keeps the words readable whatever the sky does behind them. */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 -z-10 bg-[linear-gradient(180deg,rgb(8_13_22/0.42),rgb(8_13_22/0.24)_40%,transparent_60%,transparent_74%,rgb(6_10_18/0.62))]"
      />

      <header className="flex items-center justify-between gap-4 px-5 py-5 md:px-9 md:py-7">
        <Logo size={20} />
        <nav aria-label="Hesap" className="flex items-center gap-1 text-[13.5px]">
          {[
            { value: true, label: 'Giriş yap' },
            { value: false, label: 'Hesap oluştur' },
          ].map(({ value, label }) => (
            <button
              key={label}
              type="button"
              aria-pressed={login === value}
              onClick={() => choose(value)}
              className={`whitespace-nowrap rounded-full px-3.5 py-1.5 ${
                login === value
                  ? 'hidden bg-white/15 font-medium text-white sm:block'
                  : 'bg-white/15 text-white hover:bg-white/25 sm:bg-transparent sm:text-white/85 sm:[text-shadow:0_1px_12px_rgb(6_10_18/0.6)]'
              }`}
            >
              {label}
            </button>
          ))}
        </nav>
      </header>

      <main className="flex flex-1 flex-col items-center px-5 pb-[27vh] pt-[3vh] text-center md:pb-[34vh] md:pt-[8vh]">
        <h1 className="display on-sky max-w-[860px] text-balance text-[44px] leading-[1.02] text-white sm:text-[62px] lg:text-[80px]">
          Piyasayı sakin bir gözle izleyin
        </h1>
        <p className="on-sky mt-5 max-w-[520px] text-pretty text-[15px] leading-relaxed text-white/90 md:text-[16.5px]">
          Kripto haberlerini okur, etkisini puanlar ve isterseniz sizin kurallarınızla işlem açar. Kendi
          bilgisayarınızda çalışır.
        </p>

        <form onSubmit={submit} className="mt-7 w-full max-w-[660px] md:mt-9" aria-label={login ? 'Giriş yap' : 'Hesap oluştur'}>
          <div className="flex flex-col rounded-[26px] border border-white/20 bg-[rgb(10_15_24/0.62)] p-1.5 backdrop-blur-md focus-within:border-white/45 sm:flex-row sm:items-center sm:rounded-full">
            <input
              type="email"
              autoComplete="username"
              required
              autoFocus
              maxLength={254}
              placeholder="E-posta"
              aria-label="E-posta"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className={`${field} sm:flex-[1.15]`}
            />
            <span aria-hidden className="mx-5 h-px bg-white/15 sm:mx-0 sm:h-6 sm:w-px" />
            <span className="flex min-w-0 items-center sm:flex-1">
              <input
                key={login ? 'current' : 'new'}
                type={reveal ? 'text' : 'password'}
                autoComplete={login ? 'current-password' : 'new-password'}
                required
                minLength={login ? undefined : MIN_PASSWORD}
                maxLength={128}
                placeholder={login ? 'Parola' : `Parola (en az ${MIN_PASSWORD})`}
                aria-label="Parola"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                className={`${field} pr-1`}
              />
              <button
                type="button"
                onClick={() => setReveal(!reveal)}
                aria-label={reveal ? 'Parolayı gizle' : 'Parolayı göster'}
                aria-pressed={reveal}
                className="mr-1.5 flex size-9 shrink-0 items-center justify-center rounded-full text-white/70 hover:text-white"
              >
                {reveal ? <EyeOff size={17} aria-hidden /> : <Eye size={17} aria-hidden />}
              </button>
            </span>
            <button
              type="submit"
              disabled={busy}
              className="mt-1 inline-flex h-12 shrink-0 items-center justify-center gap-2 rounded-full bg-ivory px-6 text-[14.5px] font-semibold text-[#101214] hover:bg-white disabled:opacity-60 sm:mt-0"
            >
              {busy && <LoaderCircle size={15} className="animate-spin" aria-hidden />}
              {login ? 'Giriş yap' : 'Hesap oluştur'}
            </button>
          </div>

          {error && (
            <p
              role="alert"
              className="mx-auto mt-3 flex w-fit max-w-full items-start gap-2 rounded-[14px] bg-[rgb(40_12_14/0.82)] px-4 py-2 text-left text-[13.5px] text-[#ffc9c7]"
            >
              <CircleAlert size={15} className="mt-0.5 shrink-0" aria-hidden />
              {error}
            </p>
          )}
          {!login && (
            <p className="mx-auto mt-3 w-fit max-w-[540px] rounded-[14px] bg-[rgb(10_15_24/0.62)] px-4 py-2 text-[13px] leading-relaxed text-white/90">
              E-posta yalnızca giriş adınızdır; doğrulama postası gönderilmez, adres bu sunucudan çıkmaz. Parola
              sıfırlama e-postası da yoktur, parolanızı bir yere not edin.
            </p>
          )}
        </form>
      </main>

      <footer className="absolute inset-x-0 bottom-0 flex flex-col items-center gap-3 px-5 pb-5 md:flex-row md:items-end md:justify-between md:px-9 md:pb-6">
        <p className="on-sky max-w-[560px] text-center text-[12.5px] leading-relaxed text-white/80 md:text-left">
          {system?.execution_mode === 'mock' ? 'Demo ortamı: para ve borsa sahtedir. ' : ''}
          Yatırım danışmanı değildir. Bot önce sanal parayla çalışır; gerçek hesap, siz iki ayrı kilidi açmadan
          kullanılmaz.{' '}
          <a href={SOURCE_URL} target="_blank" rel="noreferrer" className="underline underline-offset-2 hover:text-white">
            Kaynak kodu
          </a>
        </p>
        <ScenePicker time={time} picked={picked} onPick={pick} />
      </footer>
    </div>
  )
}
