import { MoonStar, Sun, Sunrise, Sunset, type LucideIcon } from 'lucide-react'
import type { SceneTime } from '../lib/scene'

const CHOICES: { time: SceneTime; label: string; icon: LucideIcon }[] = [
  { time: 'dawn', label: 'Şafak', icon: Sunrise },
  { time: 'day', label: 'Gündüz', icon: Sun },
  { time: 'dusk', label: 'Akşam', icon: Sunset },
  { time: 'night', label: 'Gece', icon: MoonStar },
]

/** Picks the light of the scenery. Pressing the picked one again follows the clock. */
export function ScenePicker({
  time,
  picked,
  onPick,
}: {
  time: SceneTime
  picked: SceneTime | null
  onPick: (time: SceneTime | null) => void
}) {
  return (
    <div role="group" aria-label="Manzaranın saati" className="flex gap-0.5">
      {CHOICES.map(({ time: choice, label, icon: Icon }) => (
        <button
          key={choice}
          type="button"
          aria-label={label}
          aria-pressed={picked === choice}
          title={picked === choice ? `${label} seçili. Saate göre değişsin diye tekrar basın.` : label}
          onClick={() => onPick(picked === choice ? null : choice)}
          className={`flex size-8 items-center justify-center rounded-full hover:bg-white/15 ${
            time === choice ? 'text-white' : 'text-white/55 hover:text-white'
          } ${picked === choice ? 'bg-white/15' : ''}`}
        >
          <Icon size={16} strokeWidth={1.6} aria-hidden />
        </button>
      ))}
    </div>
  )
}
