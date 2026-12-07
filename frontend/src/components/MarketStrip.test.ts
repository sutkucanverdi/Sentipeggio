import { describe, expect, it } from 'vitest'
import { greeting } from './MarketStrip'

describe('greeting', () => {
  it('follows the hour of the day', () => {
    expect(greeting(5)).toBe('Günaydın')
    expect(greeting(11)).toBe('Günaydın')
    expect(greeting(12)).toBe('İyi günler')
    expect(greeting(17)).toBe('İyi günler')
    expect(greeting(18)).toBe('İyi akşamlar')
    expect(greeting(22)).toBe('İyi akşamlar')
    expect(greeting(23)).toBe('İyi geceler')
    expect(greeting(0)).toBe('İyi geceler')
    expect(greeting(4)).toBe('İyi geceler')
  })
})
