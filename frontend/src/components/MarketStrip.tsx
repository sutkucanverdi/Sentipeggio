import { Link } from 'react-router-dom'
import { percent, price } from '../lib/format'
import { useLivePrices } from '../lib/livePrices'

export const STRIP_COINS = ['BTC', 'ETH', 'SOL', 'BNB', 'XRP'] as const

/** Greeting for the hour: morning, day, evening or night. */
export function greeting(hour: number): string {
  if (hour >= 5 && hour < 12) return 'Günaydın'
  if (hour >= 12 && hour < 18) return 'İyi günler'
  if (hour >= 18 && hour < 23) return 'İyi akşamlar'
  return 'İyi geceler'
}

/** Live prices of the biggest coins, straight from Binance's public stream. */
export function MarketStrip({ enabled }: { enabled: boolean }) {
  const { ticks, status } = useLivePrices(STRIP_COINS, enabled)
  if (!enabled) return null

  return (
    <div className="mt-7">
      <div className="mb-3 flex items-center gap-2 text-[11.5px] text-ink-3">
        <span
          aria-hidden
          className={`size-1.5 rounded-full ${status === 'live' ? 'live-dot bg-up' : 'bg-ink-3'}`}
        />
        {status === 'live' ? 'Canlı piyasa · Binance' : 'Piyasaya bağlanılıyor'}
      </div>
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-5">
        {STRIP_COINS.map((symbol) => {
          const tick = ticks[symbol]
          const change = tick?.change24h ?? null
          const tone = change === null ? 'text-ink-3' : change >= 0 ? 'text-up' : 'text-down'
          return (
            <Link
              key={symbol}
              to={`/coins?coin=${symbol}`}
              className="surface surface-interactive group block px-4 py-3 last:col-span-2 sm:last:col-span-1"
            >
              <div className="flex items-center justify-between">
                <span className="text-[12px] font-medium tracking-[0.06em] text-ink-2 group-hover:text-ink">
                  {symbol}
                </span>
                <span className={`num text-[11.5px] ${tone}`}>
                  {change === null ? '—' : `${change >= 0 ? '+' : '−'}${percent(Math.abs(change), 2)}`}
                </span>
              </div>
              {tick ? (
                <div className="num mt-1.5 text-[19px] leading-none tracking-[-0.01em] text-ivory">
                  ${price(tick.price)}
                </div>
              ) : (
                <div aria-hidden className="shimmer mt-1.5 h-[19px] w-24 rounded-md" />
              )}
            </Link>
          )
        })}
      </div>
    </div>
  )
}
