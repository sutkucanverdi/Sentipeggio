import { createContext, useContext } from 'react'
import type { AccountEnvironment, SystemInfo } from './api'

/** Fired after an exchange key is added or removed, so the header badge can refresh. */
export const KEYS_CHANGED = 'sentipeggio:keys-changed'
export const announceKeysChanged = () => window.dispatchEvent(new Event(KEYS_CHANGED))

export interface Session {
  system: SystemInfo | null
  /** Environment of the active exchange key; null while it is still loading. */
  environment: AccountEnvironment | null
}

export const SessionContext = createContext<Session>({ system: null, environment: null })

export const useSession = () => useContext(SessionContext)
