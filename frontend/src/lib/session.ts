import { createContext, useContext } from 'react'
import type { AccountEnvironment, BotSettings, SystemInfo } from './api'

/** Fired after an exchange key is added or removed, so the header badge can refresh. */
export const KEYS_CHANGED = 'sentipeggio:keys-changed'
export const announceKeysChanged = () => window.dispatchEvent(new Event(KEYS_CHANGED))

export interface Session {
  system: SystemInfo | null
  /** Environment of the active exchange key; null while it is still loading. */
  environment: AccountEnvironment | null
  /** The news bot's settings, shared so its switch looks the same on every page. */
  bot: BotSettings | null
  setBot: (settings: BotSettings) => void
}

export const SessionContext = createContext<Session>({
  system: null,
  environment: null,
  bot: null,
  setBot: () => undefined,
})

export const useSession = () => useContext(SessionContext)
