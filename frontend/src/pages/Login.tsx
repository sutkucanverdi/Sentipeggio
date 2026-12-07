import { useState, type FormEvent } from 'react'
import { Button, ErrorNote, Field } from '../components/ui'
import { api, setToken, type SystemInfo } from '../lib/api'
import { useAction } from '../lib/hooks'

const DEMO = { email: 'demo@chainpulse.ai', password: 'demo-password-123' }

const PROMISES: { title: string; text: string }[] = [
  { title: 'Gerçek haberler', text: 'Yirmiye yakın kaynaktan dakikada bir, Türkçe özetiyle.' },
  { title: 'Sizin kurallarınız', text: 'Bot ya size sorar ya da koyduğunuz sınırın içinde kalır.' },
  { title: 'Önce sanal para', text: 'Gerçek hesap, siz iki kilidi de açmadan kullanılmaz.' },
]

export function LoginPage({
  system,
  onAuthenticated,
}: {
  system: SystemInfo | null
  onAuthenticated: () => void
}) {
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const { busy, error, run } = useAction()

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const result = await run(() =>
      mode === 'login' ? api.login(email, password) : api.register(email, password),
    )
    if (result) {
      setToken(result.access_token)
      onAuthenticated()
    }
  }

  return (
    <div className="grid min-h-full lg:grid-cols-[1.1fr_1fr]">
      <section className="relative hidden flex-col justify-between overflow-hidden border-r border-line bg-panel px-14 py-12 lg:flex">
        <span className="flex items-baseline gap-1.5">
          <span className="display text-[26px] leading-none text-ivory">ChainPulse</span>
          <span className="text-[9.5px] font-semibold tracking-[0.22em] text-info">AI</span>
        </span>

        <div className="max-w-md">
          <h1 className="display text-[54px] leading-[1.02] text-ink">
            Piyasayı <em className="text-info">sakin</em> bir gözle izleyin.
          </h1>
          <p className="mt-5 text-[15px] leading-relaxed text-ink-2">
            Kripto haberlerini okuyan, ne anlama geldiğini sade Türkçeyle anlatan ve isterseniz
            sizin kurallarınızla işlem açan, kendi bilgisayarınızda çalışan bir yardımcı.
          </p>
        </div>

        <dl className="grid grid-cols-3 gap-6 border-t border-line pt-6">
          {PROMISES.map((item) => (
            <div key={item.title}>
              <dt className="text-[13px] font-medium text-ink">{item.title}</dt>
              <dd className="mt-1.5 text-[12.5px] leading-relaxed text-ink-3">{item.text}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="flex items-center justify-center px-5 py-12">
        <div className="w-full max-w-[360px]">
          <span className="mb-10 flex items-baseline gap-1.5 lg:hidden">
            <span className="display text-[26px] leading-none text-ivory">ChainPulse</span>
            <span className="text-[9.5px] font-semibold tracking-[0.22em] text-info">AI</span>
          </span>

          <h2 className="display text-[34px] leading-tight text-ink">
            {mode === 'login' ? 'Tekrar hoş geldiniz' : 'Hesap oluşturun'}
          </h2>
          <p className="mt-2 text-[13.5px] text-ink-2">
            {mode === 'login'
              ? 'Devam etmek için giriş yapın.'
              : 'Hesabınız yalnızca bu kurulumda, kendi bilgisayarınızda tutulur.'}
          </p>

          <form onSubmit={submit} className="mt-8 space-y-4">
            <Field
              label="E-posta"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
            <Field
              label="Parola"
              type="password"
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              required
              minLength={10}
              hint={mode === 'register' ? 'En az 10 karakter' : undefined}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <ErrorNote message={error} />
            <Button tone="primary" type="submit" busy={busy} className="w-full py-2.5">
              {mode === 'login' ? 'Giriş yap' : 'Hesap oluştur'}
            </Button>
          </form>

          <p className="mt-6 text-center text-[13px] text-ink-3">
            {mode === 'login' ? 'Hesabınız yok mu?' : 'Zaten hesabınız var mı?'}{' '}
            <button
              type="button"
              onClick={() => setMode(mode === 'login' ? 'register' : 'login')}
              className="font-medium text-ink underline decoration-line underline-offset-4 hover:decoration-info"
            >
              {mode === 'login' ? 'Kayıt olun' : 'Giriş yapın'}
            </button>
          </p>

          {system?.execution_mode === 'mock' && (
            <button
              type="button"
              onClick={() => {
                setMode('login')
                setEmail(DEMO.email)
                setPassword(DEMO.password)
              }}
              className="mt-6 w-full rounded-full border border-dashed border-line px-3 py-2 text-xs text-ink-3 hover:text-ink"
            >
              Mock ortamda demo hesabının bilgilerini doldur
            </button>
          )}
        </div>
      </section>
    </div>
  )
}
