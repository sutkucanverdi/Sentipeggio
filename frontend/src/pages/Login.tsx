import { useState, type FormEvent } from 'react'
import { Button, ErrorNote, Field } from '../components/ui'
import { api, setToken, type SystemInfo } from '../lib/api'
import { useAction } from '../lib/hooks'

const DEMO = { email: 'demo@chainpulse.ai', password: 'demo-password-123' }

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
    <div className="flex min-h-full items-center justify-center p-4">
      <div className="w-full max-w-sm">
        <p className="mb-1 text-2xl font-extrabold tracking-tight">
          Chain<span className="text-up">Pulse</span> <span className="text-ink-3">AI</span>
        </p>
        <p className="mb-6 text-[13px] text-ink-2">
          On-chain olaylar, AI analizi ve risk kontrollü otomatik işlem.
        </p>

        <form onSubmit={submit} className="space-y-3 rounded-lg border border-line bg-panel p-5">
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
          <Button tone="primary" type="submit" busy={busy} className="w-full">
            {mode === 'login' ? 'Giriş yap' : 'Hesap oluştur'}
          </Button>
          <button
            type="button"
            onClick={() => setMode(mode === 'login' ? 'register' : 'login')}
            className="w-full text-center text-xs text-ink-2 hover:text-ink"
          >
            {mode === 'login' ? 'Hesabın yok mu? Kayıt ol' : 'Zaten hesabın var mı? Giriş yap'}
          </button>
        </form>

        {system?.execution_mode === 'mock' && (
          <button
            type="button"
            onClick={() => {
              setMode('login')
              setEmail(DEMO.email)
              setPassword(DEMO.password)
            }}
            className="mt-3 w-full rounded-md border border-dashed border-line px-3 py-2 text-xs text-ink-2 hover:text-ink"
          >
            Mock ortamda demo hesabının bilgilerini doldur
          </button>
        )}
      </div>
    </div>
  )
}
