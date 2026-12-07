import { describe, expect, it } from 'vitest'
import css from '../index.css?raw'
import { PALETTE, TOKEN_OF } from './theme'

/** The hex value a CSS custom property is set to in index.css, or null. */
function tokenValue(token: string): string | null {
  const match = css.match(new RegExp(`${token}:\\s*(#[0-9a-fA-F]{6})`))
  return match?.[1]?.toLowerCase() ?? null
}

describe('PALETTE', () => {
  it.each(Object.entries(TOKEN_OF))('%s matches its CSS token', (key, token) => {
    const value = tokenValue(token)
    expect(value, `${token} missing from index.css`).not.toBeNull()
    expect(PALETTE[key as keyof typeof PALETTE].toLowerCase()).toBe(value)
  })
})
