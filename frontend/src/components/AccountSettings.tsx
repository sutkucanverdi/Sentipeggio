import { useState, type FormEvent } from 'react'
import { api, setToken } from '../lib/api'
import { useAction } from '../lib/hooks'
import { NOTICES_URL, PACKAGE_LICENSES_URL, SOURCE_URL } from '../lib/source'
import { Button, ErrorNote, Field, Panel } from './ui'

function PasswordForm({ email }: { email: string }) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [saved, setSaved] = useState(false)
  const { busy, error, run } = useAction()

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setSaved(false)
    const result = await run(() => api.changePassword(current, next))
    if (!result) return
    setToken(result.access_token)
    setCurrent('')
    setNext('')
    setSaved(true)
  }

  return (
    <Panel title="Parola">
      <form onSubmit={submit} className="max-w-sm space-y-3">
        <input type="email" autoComplete="username" value={email} readOnly hidden />
        <Field
          label="Mevcut parola"
          type="password"
          autoComplete="current-password"
          required
          value={current}
          onChange={(event) => setCurrent(event.target.value)}
        />
        <Field
          label="Yeni parola"
          type="password"
          autoComplete="new-password"
          required
          minLength={10}
          maxLength={128}
          hint="En az 10 karakter. Diğer cihazlardaki oturumlar kapanır."
          value={next}
          onChange={(event) => setNext(event.target.value)}
        />
        <Button tone="primary" type="submit" busy={busy}>
          Parolayı değiştir
        </Button>
        {saved && (
          <p role="status" className="text-[13px] text-up">
            Parola değişti, diğer oturumlar kapatıldı.
          </p>
        )}
        <ErrorNote message={error} />
      </form>
    </Panel>
  )
}

function DeleteAccount({ onDeleted }: { onDeleted: () => void }) {
  const [asking, setAsking] = useState(false)
  const [password, setPassword] = useState('')
  const { busy, error, run } = useAction()

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const done = await run(async () => {
      await api.deleteAccount(password)
      return true
    })
    if (done) onDeleted()
  }

  return (
    <Panel title="Hesabı sil">
      <p className="max-w-xl text-[13px] text-ink-2">
        Hesabınız, borsa anahtarlarınız, işlem geçmişiniz, alarmlarınız ve bildirim kanallarınız bu sunucudan kalıcı olarak
        silinir. Binance hesabınıza dokunulmaz; oradaki API anahtarını ayrıca silin.
      </p>
      {asking ? (
        <form onSubmit={submit} className="mt-3 max-w-sm space-y-3">
          <Field
            label="Onaylamak için parolanız"
            type="password"
            autoComplete="current-password"
            required
            autoFocus
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          <div className="flex gap-2">
            <Button
              disabled={busy}
              onClick={() => {
                setAsking(false)
                setPassword('')
              }}
            >
              Vazgeç
            </Button>
            <Button tone="danger" type="submit" busy={busy}>
              Hesabımı kalıcı olarak sil
            </Button>
          </div>
          <ErrorNote message={error} />
        </form>
      ) : (
        <Button tone="danger" className="mt-3" onClick={() => setAsking(true)}>
          Hesabı sil
        </Button>
      )}
    </Panel>
  )
}

function About() {
  const link = 'text-info hover:underline'
  return (
    <Panel title="Hakkında">
      <p className="max-w-xl text-[13px] text-ink-2">
        Sentipeggio açık kaynaktır ve GNU AGPL v3.0 lisansıyla, hiçbir garanti verilmeden sunulur. Binance, Google ya da
        haber siteleriyle bir bağı yoktur.
      </p>
      <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[13px]">
        <a href={SOURCE_URL} target="_blank" rel="noreferrer" className={link}>
          Kaynak kodu
        </a>
        <a href={NOTICES_URL} target="_blank" rel="noreferrer" className={link}>
          Lisans bildirimleri
        </a>
        <a href={PACKAGE_LICENSES_URL} target="_blank" rel="noreferrer" className={link}>
          Kullanılan paketler
        </a>
      </p>
    </Panel>
  )
}

export function AccountSettings({ email, onDeleted }: { email: string; onDeleted: () => void }) {
  return (
    <div className="space-y-4">
      <Panel title="Giriş adı">
        <p className="text-[13px] font-medium wrap-anywhere">{email}</p>
        <p className="mt-0.5 text-[12px] text-ink-2">
          Yalnızca giriş için kullanılır; bu adrese e-posta gönderilmez ve gerçek olup olmadığı denetlenmez.
        </p>
      </Panel>
      <PasswordForm email={email} />
      <DeleteAccount onDeleted={onDeleted} />
      <About />
    </div>
  )
}
