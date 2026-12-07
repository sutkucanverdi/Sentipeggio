/**
 * The design palette for code that cannot read CSS variables, such as the charts.
 * It must match the tokens in index.css; theme.test.ts checks that it does.
 */
export const PALETTE = {
  base: '#0b0b0c',
  panel: '#131315',
  raised: '#1b1b1e',
  line: '#26262a',
  ink: '#ededec',
  ink2: '#a3a3a8',
  ink3: '#85858b',
  ivory: '#ece6da',
  up: '#4fbf8b',
  down: '#e2666d',
  accent: '#cfb27c',
  warn: '#d6a24a',
  // Extra series colours for charts with more than gain and loss.
  slate: '#8197b3',
  violet: '#a08fc9',
  copper: '#c9925a',
} as const

/** The CSS variable each palette entry mirrors (the series colours have none). */
export const TOKEN_OF: Partial<Record<keyof typeof PALETTE, string>> = {
  base: '--color-base',
  panel: '--color-panel',
  raised: '--color-raised',
  line: '--color-line',
  ink: '--color-ink',
  ink2: '--color-ink-2',
  ink3: '--color-ink-3',
  ivory: '--color-ivory',
  up: '--color-up',
  down: '--color-down',
  accent: '--color-info',
  warn: '--color-warn',
}
