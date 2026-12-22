import { useEffect } from 'react'
import { activityVerdict, gates } from '../lib/activity'
import { api } from '../lib/api'
import { relativeTime } from '../lib/format'
import { useResource } from '../lib/hooks'
import { useSession } from '../lib/session'
import { ErrorNote, Panel, Skeleton } from './ui'

/** Why the bot traded or stayed quiet: how many headlines got through each of its gates. */
export function BotActivityPanel() {
  const { bot, system } = useSession()
  const activity = useResource(() => api.botActivity(24), [bot?.min_news_impact])
  const reload = activity.reload
  useEffect(() => {
    const timer = window.setInterval(() => void reload(), 60_000)
    return () => window.clearInterval(timer)
  }, [reload])

  const data = activity.data
  const on = Boolean(bot?.news_trading_enabled && !bot.kill_switch_active)
  const most = Math.max(1, data?.collected ?? 1)
  return (
    <Panel title="Haber botu, son 24 saat">
      <ErrorNote message={activity.error} />
      {!data && !activity.error && <Skeleton className="h-40" />}
      {data && (
        <>
          <p className="text-[13px] leading-relaxed">{activityVerdict(data, on)}</p>
          <ol className="mt-3 space-y-2">
            {gates(data).map((gate) => (
              <li key={gate.label}>
                <div className="flex items-baseline justify-between gap-3 text-[12px]">
                  <span className="text-ink-2">{gate.label}</span>
                  <span className="num font-medium">{gate.count}</span>
                </div>
                <div aria-hidden className="mt-1 h-1.5 bg-raised">
                  <div className="h-full bg-info" style={{ width: `${(gate.count / most) * 100}%` }} />
                </div>
              </li>
            ))}
          </ol>
          <p className="mt-3 text-[12px] text-ink-3">
            Son haber {data.last_collected_at ? relativeTime(data.last_collected_at) : 'henüz yok'}
            {system?.llm_provider ? ` · yorumlayan: ${system.llm_provider}` : ''}
          </p>
        </>
      )}
    </Panel>
  )
}
