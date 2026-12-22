export interface SetupStep {
  title: string
  text: string
  to: string
  done: boolean
}

/** What still stands between a new account and a working bot, in order. */
export function setupSteps(state: { hasKey: boolean; botOn: boolean; positions: number }): SetupStep[] {
  return [
    {
      title: 'Binance test hesabını bağlayın',
      text: 'Fiyatlar gerçek, para sanal. Para çekme yetkisi olan anahtarlar kabul edilmez.',
      to: '/bot?tab=keys',
      done: state.hasKey,
    },
    {
      title: 'Haber botunu açın',
      text: 'İsterseniz her işlemi önce size sorar.',
      to: '/autopilot',
      done: state.botOn,
    },
    {
      title: 'Elle bir deneme işlemi açın',
      text: 'Zarar durdur ve kâr al emirleri kendiliğinden kurulur.',
      to: '/trade',
      done: state.positions > 0,
    },
  ]
}
