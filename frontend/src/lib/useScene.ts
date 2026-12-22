import { useEffect, useState } from 'react'
import { storedScene, storeScene, timeOfDay, type SceneTime } from './scene'

/** The scene to show: the one somebody picked, or else the one that fits the clock. */
export function useScene() {
  const [picked, setPicked] = useState(storedScene)
  const [hour, setHour] = useState(() => new Date().getHours())
  useEffect(() => {
    const timer = window.setInterval(() => setHour(new Date().getHours()), 60_000)
    return () => window.clearInterval(timer)
  }, [])
  const pick = (time: SceneTime | null) => {
    storeScene(time)
    setPicked(time)
  }
  return { time: picked ?? timeOfDay(hour), picked, pick }
}
