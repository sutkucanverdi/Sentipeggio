import { describe, expect, it } from 'vitest'
import { responseError } from './api'
import { serverMessage, validationMessage } from './serverText'

describe('server text', () => {
  it('translates what it knows and leaves the rest', () => {
    expect(serverMessage('token not found')).toBe('Bu coin bulunamadı.')
    expect(serverMessage('Bu coin için görünüm yok.')).toBe('Bu coin için görünüm yok.')
    expect(serverMessage('constructor')).toBe('constructor')
  })
  it('names the field of a failed form check', () => {
    expect(validationMessage({ type: 'less_than_equal', loc: ['body', 'max_leverage'], msg: 'Input should be…' })).toBe('Kaldıraç izin verilen aralığın dışında.')
    expect(validationMessage({ type: 'value_error', loc: ['body'], msg: 'Value error, TP1 must be below TP2' })).toMatch('İkinci kâr al')
    expect(validationMessage({ type: 'value_error', loc: ['body', 'email'], msg: 'value is not a valid email address' })).toBe('E-posta geçersiz.')
    expect(validationMessage(undefined)).toBe('Bir alan geçersiz.')
  })
  it('reaches the errors the panel shows', () => {
    expect(responseError(404, 'alert not found').message).toMatch('Alarm bulunamadı')
    expect(responseError(422, [{ type: 'string_too_short', loc: ['body', 'password'], msg: 'x' }]).message).toBe('Parola boş ya da çok kısa.')
    expect(responseError(502, undefined).message).toMatch('Sunucu')
  })
})
