const OLD_PREFIX = 'chainpulse.'
const NEW_PREFIX = 'sentipeggio.'

/**
 * Carries settings saved under the project's former name over to the new keys, so a rename
 * does not sign anyone out or reset their sidebar. A value already under the new key wins.
 */
export function migrateStorage(stores: Storage[]): void {
  for (const store of stores) {
    try {
      const keys: string[] = []
      for (let index = 0; index < store.length; index++) {
        const key = store.key(index)
        if (key?.startsWith(OLD_PREFIX)) keys.push(key)
      }
      for (const key of keys) {
        const value = store.getItem(key)
        const next = NEW_PREFIX + key.slice(OLD_PREFIX.length)
        if (value !== null && store.getItem(next) === null) store.setItem(next, value)
        store.removeItem(key)
      }
    } catch {
      // Storage can be blocked entirely; there is nothing to carry over then.
    }
  }
}

/** Runs the migration on the browser's own stores, if it can reach them. */
export function migrateBrowserStorage(): void {
  const stores: Storage[] = []
  try {
    stores.push(localStorage, sessionStorage)
  } catch {
    return
  }
  migrateStorage(stores)
}
