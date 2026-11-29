import { describe, expect, it } from 'vitest'
import { backoffDelay, parseSse } from './sse'

describe('parseSse', () => {
  it('reads a named event and keeps the unfinished tail', () => {
    const { events, rest } = parseSse('event: news\ndata: {"id":"1"}\n\nevent: news\ndata: {"id"')
    expect(events).toEqual([{ event: 'news', data: '{"id":"1"}' }])
    expect(rest).toBe('event: news\ndata: {"id"')
  })

  it('skips ping comments and frames without data', () => {
    const { events, rest } = parseSse(': ping\n\nevent: news\n\n')
    expect(events).toEqual([])
    expect(rest).toBe('')
  })

  it('joins multi-line data and defaults the event name', () => {
    const { events } = parseSse('data: first\ndata: second\n\n')
    expect(events).toEqual([{ event: 'message', data: 'first\nsecond' }])
  })

  it('accepts CRLF line endings and fields without a space', () => {
    const { events } = parseSse('event:news\r\ndata:{"a":1}\r\n\r\n')
    expect(events).toEqual([{ event: 'news', data: '{"a":1}' }])
  })

  it('works across chunk boundaries', () => {
    const first = parseSse('event: news\nda')
    expect(first.events).toEqual([])
    const second = parseSse(`${first.rest}ta: x\n\n`)
    expect(second.events).toEqual([{ event: 'news', data: 'x' }])
  })
})

describe('backoffDelay', () => {
  it('doubles from one second and caps at thirty', () => {
    expect([0, 1, 2, 3, 4, 5, 10].map((attempt) => backoffDelay(attempt))).toEqual([
      1000, 2000, 4000, 8000, 16000, 30000, 30000,
    ])
  })

  it('treats nonsense attempts as the first one', () => {
    expect(backoffDelay(-3)).toBe(1000)
  })
})
