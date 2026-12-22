import { describe, expect, it } from 'vitest'
import { activityVerdict, gates } from './activity'
import type { BotActivity } from './api'
import { setupSteps } from './firstSteps'

const base: BotActivity = {
  hours: 24, collected: 200, read_by_ai: 180, fresh: 90, directional: 40, tradable: 30,
  above_threshold: 0, decisions: 0, executed: 0, best_impact: 62, min_impact: 70,
  last_collected_at: null, last_read_at: null,
}

describe('activityVerdict', () => {
  it('names the strongest headline when none passed the threshold', () => {
    expect(activityVerdict(base, true)).toBe(
      'Eşiği geçen haber olmadı: en güçlüsü 62 puandı, sizin eşiğiniz 70.',
    )
  })
  it('tells a switched-off bot, missing news and a silent model apart', () => {
    expect(activityVerdict(base, false)).toContain('kapalı')
    expect(activityVerdict({ ...base, collected: 0 }, true)).toContain('hiç haber toplanmadı')
    expect(activityVerdict({ ...base, read_by_ai: 0 }, true)).toContain('Gemini')
  })
  it('points to the log when a headline passed but nothing opened', () => {
    expect(activityVerdict({ ...base, above_threshold: 2 }, true)).toContain('bot günlüğünde')
    expect(activityVerdict({ ...base, above_threshold: 2, executed: 1 }, true)).toContain('1 işlem açtı')
  })
})

describe('gates', () => {
  it('lists the gates in the order the bot applies them', () => {
    expect(gates(base).map((gate) => gate.count)).toEqual([200, 180, 90, 40, 30, 0])
  })
})

describe('setupSteps', () => {
  it('marks each step from what the user has done', () => {
    const steps = setupSteps({ hasKey: true, botOn: false, positions: 2 })
    expect(steps.map((step) => step.done)).toEqual([true, false, true])
  })
})
