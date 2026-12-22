import { Component, type ReactNode } from 'react'
import { Button } from './ui'

/**
 * Keeps one broken page from blanking the whole app. Give it a new key to try again, as
 * the router does when the address changes.
 */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div role="alert" className="surface mx-auto mt-10 max-w-[460px] p-6 text-center">
        <h1 className="text-[16px] font-semibold text-ivory">Bu sayfa açılamadı</h1>
        <p className="mt-2 text-[13.5px] leading-relaxed text-ink-2">
          Beklenmeyen bir hata oluştu. İşlemleriniz ve botlar sunucuda çalışır, bundan etkilenmez.
        </p>
        <Button tone="primary" className="mx-auto mt-4 px-4 py-2" onClick={() => window.location.reload()}>
          Sayfayı yenile
        </Button>
      </div>
    )
  }
}
