import { describe, expect, it } from 'vitest'
import { migrateStorage } from './storageMigration'

class MemoryStorage implements Storage {
  private items = new Map<string, string>()
  get length() {
    return this.items.size
  }
  clear() {
    this.items.clear()
  }
  getItem(key: string) {
    return this.items.get(key) ?? null
  }
  key(index: number) {
    return [...this.items.keys()][index] ?? null
  }
  removeItem(key: string) {
    this.items.delete(key)
  }
  setItem(key: string, value: string) {
    this.items.set(key, value)
  }
}

describe('migrateStorage', () => {
  it('moves values from the old keys to the new ones', () => {
    const store = new MemoryStorage()
    store.setItem('chainpulse.session', 'token')
    store.setItem('chainpulse.sidebar', 'collapsed')
    store.setItem('other', 'kept')
    migrateStorage([store])
    expect(store.getItem('sentipeggio.session')).toBe('token')
    expect(store.getItem('sentipeggio.sidebar')).toBe('collapsed')
    expect(store.getItem('chainpulse.session')).toBeNull()
    expect(store.getItem('other')).toBe('kept')
  })

  it('keeps a value already saved under the new key', () => {
    const store = new MemoryStorage()
    store.setItem('chainpulse.sidebar', 'collapsed')
    store.setItem('sentipeggio.sidebar', 'open')
    migrateStorage([store])
    expect(store.getItem('sentipeggio.sidebar')).toBe('open')
    expect(store.getItem('chainpulse.sidebar')).toBeNull()
  })

  it('skips a store that throws', () => {
    const broken = {
      get length(): number {
        throw new Error('blocked')
      },
    } as unknown as Storage
    expect(() => migrateStorage([broken])).not.toThrow()
  })
})
