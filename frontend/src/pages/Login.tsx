import { useState, type FormEvent } from 'react'
import { Logo } from '../components/Logo'
import { Button, ErrorNote, Field } from '../components/ui'
import { api, setToken, type SystemInfo } from '../lib/api'
import { useAction } from '../lib/hooks'

const MIN_PASSWORD = 10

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

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const result = await run(() => (login ? api.login(email, password) : api.register(email, password)))
    if (result) {
      setToken(result.access_token)
      onAuthenticated()
    }
  }

  return (
    <div className="flex min-h-full flex-col items-center px-4 py-10 sm:pt-[14vh]">
      <main className="w-full max-w-[380px]">
        <Logo size={22} />
        <p className="mt-3 text-[13.5px] leading-relaxed text-ink-2">
          Kripto haberlerini okur, etkisini puanlar ve kurallarınıza uyuyorsa Binance vadeli hesabınızda işlem açar. Kendi
          bilgisayarınızda çalışır.
        </p>

        <form onSubmit={submit} className="surface mt-6 space-y-4 p-5">
          <h1 className="text-[16px] font-semibold">{login ? 'Giriş yap' : 'Hesap oluştur'}</h1>
          <Field
            label="E-posta"
            type="email"
            autoComplete="username"
            required
            autoFocus
            maxLength={254}
            value={email}
            hint={
              login
                ? undefined
                : 'Yalnızca giriş adınızdır. Doğrulama e-postası gönderilmez; adres bu sunucunun dışına çıkmaz.'
            }
            onChange={(event) => setEmail(event.target.value)}
          />
          <div>
            <Field
              key={login ? 'current' : 'new'}
              label="Parola"
              type={reveal ? 'text' : 'password'}
              autoComplete={login ? 'current-password' : 'new-password'}
              required
              minLength={login ? undefined : MIN_PASSWORD}
              maxLength={128}
              value={password}
              hint={login ? undefined : `En az ${MIN_PASSWORD} karakter. Sıfırlama e-postası yoktur, bir yere not edin.`}
              onChange={(event) => setPassword(event.target.value)}
            />
            <label className="mt-2 flex w-fit cursor-pointer items-center gap-2 text-[12px] text-ink-2">
              <input
                type="checkbox"
                checked={reveal}
                onChange={(event) => setReveal(event.target.checked)}
                className="size-3.5 accent-[var(--color-info)]"
              />
              Parolayı göster
            </label>
          </div>
          <ErrorNote message={error} />
          <Button tone="primary" type="submit" busy={busy} className="w-full py-2">
            {login ? 'Giriş yap' : 'Hesap oluştur'}
          </Button>
        </form>

        <p className="mt-4 text-[13px] text-ink-2">
          {login ? 'Hesabınız yok mu? ' : 'Hesabınız var mı? '}
          <button
            type="button"
            onClick={() => {
              setLogin(!login)
              setPassword('')
              setError(null)
            }}
            className="font-medium text-info hover:underline"
          >
            {login ? 'Hesap oluşturun' : 'Giriş yapın'}
          </button>
        </p>
        <p className="mt-8 text-[12px] leading-relaxed text-ink-3">
          {system?.execution_mode === 'mock' ? 'Demo ortamı: para ve borsa sahtedir. ' : ''}
          Yatırım danışmanı değildir. Bot önce sanal parayla çalışır; gerçek hesap, siz iki ayrı kilidi açmadan kullanılmaz.
        </p>
      </main>
    </div>
  )
}
