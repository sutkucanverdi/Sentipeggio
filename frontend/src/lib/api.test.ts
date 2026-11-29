import { describe, expect, it } from 'vitest'
import { ApiError, RATE_LIMITED_MESSAGE, responseError } from './api'

describe('responseError', () => {
  it('turns a 429 into a plain Turkish note', () => {
    const error = responseError(429, 'rate limit exceeded')
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(429)
    expect(error.code).toBe('rate_limited')
    expect(error.message).toBe(RATE_LIMITED_MESSAGE)
  })

  it('keeps a specific Turkish limit message from the server', () => {
    const error = responseError(429, 'Çok sık rapor istendi; lütfen biraz sonra tekrar deneyin.')
    expect(error.status).toBe(429)
    expect(error.message).toBe('Çok sık rapor istendi; lütfen biraz sonra tekrar deneyin.')
    expect(responseError(429, 'too many attempts, slow down').message).toBe(RATE_LIMITED_MESSAGE)
    expect(responseError(429, undefined).message).toBe(RATE_LIMITED_MESSAGE)
  })

  it('keeps the server detail for other errors', () => {
    expect(responseError(503, 'fiyatlara ulaşılamıyor').message).toBe('fiyatlara ulaşılamıyor')
    const risk = responseError(422, { code: 'max_leverage', message: 'Kaldıraç çok yüksek' })
    expect(risk.code).toBe('max_leverage')
    expect(risk.message).toBe('Kaldıraç çok yüksek')
  })
})
