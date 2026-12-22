export interface SetupStep {
  title: string
  text: string
  to: string
  /** What the link says. */
  action: string
  done: boolean
}

/** What still stands between a new account and a working bot, in order. */
export function setupSteps(state: { hasKey: boolean; botOn: boolean; positions: number }): SetupStep[] {
  return [
    {
      title: 'Binance test hesabını bağlayın',
      text: 'Fiyatlar gerçek, para sanal. Para çekme yetkisi olan anahtarlar kabul edilmez.',
      to: '/bot?tab=keys',
      action: 'Test hesabını bağla',
      done: state.hasKey,
    },
    {
      title: 'Haber botunu açın',
      text: 'İsterseniz her işlemi önce size sorar.',
      to: '/autopilot',
      action: 'Otomatik Pilot’a git',
      done: state.botOn,
    },
    {
      title: 'Elle bir deneme işlemi açın',
      text: 'Zarar durdur ve kâr al emirleri kendiliğinden kurulur.',
      to: '/trade',
      action: 'Elle işlem aç',
      done: state.positions > 0,
    },
  ]
}
