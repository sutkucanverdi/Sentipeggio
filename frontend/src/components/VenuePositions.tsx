import { useState } from 'react'
import { api, type AccountPosition } from '../lib/api'
import { amount, price, signedUsd } from '../lib/format'
import { useAction } from '../lib/hooks'
import { Button, ErrorNote } from './ui'

function Row({ keyId, position, onClosed }: { keyId: string; position: AccountPosition; onClosed: (name: string) => void }) {
  const [confirming, setConfirming] = useState(false)
  const { busy, error, run } = useAction()
  const name = position.symbol.split('/')[0] ?? position.symbol
  const pnl = Number(position.unrealized_pnl ?? 0)

  const close = async () => {
    const done = await run(async () => {
      await api.closeVenuePosition(keyId, position.symbol)
      return true
    })
    setConfirming(false)
    if (done) onClosed(name)
  }

  return (
    <li className="py-2">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[13px]">
        <span className="font-semibold">{name}</span>
        <span className="text-ink-2">{position.side === 'short' ? 'Short' : 'Long'}</span>
        <span className="num text-ink-2">{amount(position.contracts)} adet</span>
        <span className="num text-ink-2">giriş {price(position.entry_price)}</span>
        <span className={`num font-medium ${pnl > 0 ? 'text-up' : pnl < 0 ? 'text-down' : 'text-ink-2'}`}>
          {signedUsd(position.unrealized_pnl)}
        </span>
        <span className="ml-auto flex items-center gap-2">
          {confirming ? (
            <>
              <span className="text-[12px] text-ink-2">Piyasa fiyatından kapatılsın mı?</span>
              <Button onClick={() => setConfirming(false)} disabled={busy}>
                Vazgeç
              </Button>
              <Button tone="danger" busy={busy} onClick={() => void close()}>
                Evet, kapat
              </Button>
            </>
          ) : (
            <Button onClick={() => setConfirming(true)}>Kapat</Button>
          )}
        </span>
      </div>
      {error && (
        <div className="mt-2">
          <ErrorNote message={error} />
        </div>
      )}
    </li>
  )
}

/**
 * Positions the exchange reports but the app does not manage: opened on Binance itself, or
 * left behind by an entry that was never confirmed. Nothing here protects them.
 */
export function VenuePositions({
  keyId,
  positions,
  onChanged,
}: {
  keyId: string
  positions: AccountPosition[]
  onChanged: () => void
}) {
  const [note, setNote] = useState<string | null>(null)
  const foreign = positions.filter((position) => !position.tracked)
  if (!foreign.length) {
    return note ? (
      <p role="status" className="border border-line bg-panel px-3.5 py-2.5 text-[13px]">
        {note}
      </p>
    ) : null
  }
  return (
    <section className="border border-l-[3px] border-line border-l-warn bg-panel px-4 py-3">
      <h2 className="text-[13px] font-semibold">Borsada, uygulamanın yönetmediği {foreign.length} pozisyon var</h2>
      <p className="mt-0.5 max-w-3xl text-[13px] text-ink-2">
        Bunlar için uygulama zarar durdur ya da kâr al emri kurmaz. Kapatana kadar aynı coinde yeni işlem de açılmaz.
      </p>
      <ul className="mt-1 divide-y divide-line">
        {foreign.map((position) => (
          <Row
            key={`${position.symbol}-${position.side}`}
            keyId={keyId}
            position={position}
            onClosed={(name) => {
              setNote(`${name} pozisyonu borsada kapatıldı.`)
              onChanged()
            }}
          />
        ))}
      </ul>
    </section>
  )
}
