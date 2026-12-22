import type { BotActivity } from './api'

export interface Gate {
  label: string
  count: number
}

/** The bot's gates in order, from every headline collected to the ones it may trade on. */
export function gates(activity: BotActivity): Gate[] {
  return [
    { label: 'Toplanan haber', count: activity.collected },
    { label: 'Yapay zekânın okuduğu', count: activity.read_by_ai },
    { label: 'Okunduğunda 2 saatten yeni', count: activity.fresh },
    { label: 'Yükseliş ya da düşüş diyen', count: activity.directional },
    { label: 'İşlem açılabilen bir coinle ilgili', count: activity.tradable },
    { label: `Etki puanı ${activity.min_impact} ve üzeri`, count: activity.above_threshold },
  ]
}

/** One sentence on why the bot did or did not trade in the period. */
export function activityVerdict(activity: BotActivity, botOn: boolean): string {
  const { hours, min_impact: min, best_impact: best } = activity
  if (!botOn) return 'Haber botu kapalı; haberler okunuyor ama işlem açılmıyor.'
  if (activity.executed > 0) return `Bot son ${hours} saatte ${activity.executed} işlem açtı.`
  if (!activity.collected) {
    return `Son ${hours} saatte hiç haber toplanmadı. Uygulama kapalı kaldıysa bu normaldir; değilse haber kaynaklarına bakın.`
  }
  if (!activity.read_by_ai) {
    return 'Haberler geliyor ama yapay zekâ okuyamadı. Gemini anahtarı eksik ya da servis yanıt vermiyor olabilir.'
  }
  if (activity.above_threshold > 0) {
    return `${activity.above_threshold} haber eşiği geçti ama işlem açılmadı. Nedeni Otomatik Pilot sayfasındaki bot günlüğünde.`
  }
  if (best !== null && activity.tradable > 0) {
    return `Eşiği geçen haber olmadı: en güçlüsü ${best} puandı, sizin eşiğiniz ${min}.`
  }
  return 'İşlem açılabilecek türden bir haber gelmedi.'
}
