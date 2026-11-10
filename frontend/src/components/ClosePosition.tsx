import { X } from 'lucide-react'
import { useState } from 'react'
import { api, type Position, type PositionMark } from '../lib/api'
import { price, signedUsd } from '../lib/format'
import { useAction } from '../lib/hooks'
import { Button, ErrorNote } from './ui'

const PARTS = [
  { fraction: 0.25, label: '%25' },
  { fraction: 0.5, label: '%50' },
  { fraction: 1, label: 'Tamamı' },
] as const

function newRequestId(): string {
  try {
    return crypto.randomUUID()
  } catch {
    return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
  }
}

/** "Şu an +$12,34 (%6,2)": the open trade's result if it were closed at the live price. */
export function LivePnl({ mark }: { mark: PositionMark | undefined }) {
  if (!mark) return <span className="text-xs text-ink-3">anlık sonuç yükleniyor…</span>
  if (mark.last_price === null || mark.total_pnl_usd == null) {
    return <span className="text-xs text-ink-3">anlık fiyat alınamadı</span>
  }
  const total = Number(mark.total_pnl_usd)
  const roe = mark.return_on_margin == null ? null : Number(mark.return_on_margin) * 100
  return (
    <span className="num inline-flex items-baseline gap-1.5 text-xs">
      <span className="text-ink-3">şu an</span>
      <span className="text-ink-2">{price(mark.last_price)}</span>
      <span className={`text-[13px] font-bold ${total > 0 ? 'text-up' : total < 0 ? 'text-down' : 'text-ink'}`}>
        {signedUsd(total)}
      </span>
      {roe !== null && (
        <span className={total > 0 ? 'text-up' : total < 0 ? 'text-down' : 'text-ink-2'}>
          ({roe > 0 ? '+' : ''}
          {roe.toFixed(1).replace('.', ',')}%)
        </span>
      )}
    </span>
  )
}

/** Closes all or part of one position after a confirmation; the others stay open. */
export function ClosePositionButton({
  position,
  onClosed,
}: {
  position: Position
  onClosed: (position: Position, fraction: number) => void
}) {
  const [choice, setChoice] = useState<{ fraction: number; label: string; requestId: string } | null>(null)
  const [picking, setPicking] = useState(false)
  const { busy, error, run } = useAction()
  const name = position.symbol.split('/')[0]

  const reset = () => {
    setChoice(null)
    setPicking(false)
  }

  return (
    <span className="inline-flex flex-col items-end gap-1">
      {choice ? (
        <span className="flex flex-wrap items-center justify-end gap-1.5">
          <span className="text-xs text-ink-2">
            {name}: {choice.fraction === 1 ? 'tamamı' : `${choice.label} kadarı`} şimdi kapatılsın mı?
          </span>
          <Button className="px-2 py-1 text-xs" onClick={reset}>
            Vazgeç
          </Button>
          <Button
            tone="danger"
            busy={busy}
            className="px-2 py-1 text-xs"
            onClick={async () => {
              const closed = await run(() =>
                api.closePosition(position.id, choice.fraction, choice.requestId),
              )
              const fraction = choice.fraction
              reset()
              if (closed) onClosed(closed, fraction)
            }}
          >
            Evet, kapat
          </Button>
        </span>
      ) : picking ? (
        <span className="flex flex-wrap items-center justify-end gap-1.5" role="group" aria-label="Ne kadarı kapatılsın">
          <span className="text-xs text-ink-2">Ne kadarı?</span>
          {PARTS.map((part) => (
            <Button
              key={part.label}
              className="px-2 py-1 text-xs"
              onClick={() => setChoice({ ...part, requestId: newRequestId() })}
            >
              {part.label}
            </Button>
          ))}
          <Button className="px-2 py-1 text-xs" aria-label="Vazgeç" onClick={reset}>
            <X size={13} aria-hidden />
          </Button>
        </span>
      ) : (
        <Button className="px-2 py-1 text-xs" onClick={() => setPicking(true)}>
          <X size={13} aria-hidden />
          Kapat
        </Button>
      )}
      {error && <ErrorNote message={error} />}
    </span>
  )
}

export function closedMessage(position: Position, fraction: number): string {
  const name = position.symbol.split('/')[0]
  const result = signedUsd(position.realized_pnl_usd)
  return position.status === 'closed'
    ? `${name} işlemi kapatıldı. Net sonuç: ${result} (ücretler dahil).`
    : `${name} işleminin %${Math.round(fraction * 100)} kadarı kapatıldı. Şimdiye kadar gerçekleşen: ${result}. Kalan kısım için zarar durdur ve kâr al emirleri yeni miktarla kuruldu.`
}
