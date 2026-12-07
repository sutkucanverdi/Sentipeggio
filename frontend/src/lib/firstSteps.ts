// Small per-browser memory for the "first steps" card. Storage can be blocked (private
// windows, strict settings), so every access is guarded and the card still works without it.

const VISITED = 'sentipeggio.first.coins'
const DISMISSED = 'sentipeggio.first.dismissed'

function read(key: string): boolean {
  try {
    return localStorage.getItem(key) === '1'
  } catch {
    return false
  }
}

function write(key: string): void {
  try {
    localStorage.setItem(key, '1')
  } catch {
    // Nothing to do: the card simply shows the step as not done yet.
  }
}

export const markCoinsVisited = () => write(VISITED)
export const hasVisitedCoins = () => read(VISITED)
export const dismissFirstSteps = () => write(DISMISSED)
export const firstStepsDismissed = () => read(DISMISSED)

export interface FirstStep {
  title: string
  text: string
  to: string
  action: string
  done: boolean
}

export function firstSteps(state: { visited: boolean; alerts: number; positions: number }): FirstStep[] {
  return [
    {
      title: 'Bir coin inceleyin',
      text: 'Fiyatına, önümüzdeki 7 günün senaryolarına ve haberlere bakın.',
      to: '/coins',
      action: 'Coin İncele',
      done: state.visited,
    },
    {
      title: 'Bir fiyat alarmı kurun',
      text: 'Fiyat istediğiniz seviyeye gelince size haber verilsin.',
      to: '/coins',
      action: 'Alarm kur',
      done: state.alerts > 0,
    },
    {
      title: 'İlk işleminizi test hesabında açın',
      text: 'Binance test hesabında fiyat gerçek, para sanal. Zarar sınırı otomatik kurulur.',
      to: '/coins',
      action: 'İşlem aç',
      done: state.positions > 0,
    },
  ]
}
