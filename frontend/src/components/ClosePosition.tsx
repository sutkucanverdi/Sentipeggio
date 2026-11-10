import { X } from 'lucide-react'
import { useState } from 'react'
import { api, type Position } from '../lib/api'
import { signedUsd } from '../lib/format'
import { useAction } from '../lib/hooks'
import { Button, ErrorNote } from './ui'

/** Closes one position after a second click; the others stay open. */
export function ClosePositionButton({
  position,
  onClosed,
}: {
  position: Position
  onClosed: (position: Position) => void
}) {
  const [confirming, setConfirming] = useState(false)
  const [result, setResult] = useState<Position | null>(null)
  const { busy, error, run } = useAction()
  const name = position.symbol.split('/')[0]

  if (result) {
    const pnl = Number(result.realized_pnl_usd)
    return (
      <span className={`text-xs font-semibold ${pnl >= 0 ? 'text-up' : 'text-down'}`}>
        Kapatıldı · {signedUsd(pnl)}
      </span>
    )
  }

  return (
    <span className="inline-flex flex-col items-end gap-1">
      {confirming ? (
        <span className="flex flex-wrap items-center justify-end gap-1.5">
          <span className="text-xs text-ink-2">{name} işlemi şimdi kapatılsın mı?</span>
          <Button className="px-2 py-1 text-xs" onClick={() => setConfirming(false)}>
            Vazgeç
          </Button>
          <Button
            tone="danger"
            busy={busy}
            className="px-2 py-1 text-xs"
            onClick={async () => {
              const closed = await run(() => api.closePosition(position.id))
              setConfirming(false)
              if (closed) {
                setResult(closed)
                onClosed(closed)
              }
            }}
          >
            Evet, kapat
          </Button>
        </span>
      ) : (
        <Button className="px-2 py-1 text-xs" onClick={() => setConfirming(true)}>
          <X size={13} aria-hidden />
          Kapat
        </Button>
      )}
      {error && <ErrorNote message={error} />}
    </span>
  )
}
