/**
 * The design palette for code that cannot read CSS variables, such as the charts.
 * It must match the tokens in index.css; theme.test.ts checks that it does.
 */
export const PALETTE = {
  base: '#101214',
  panel: '#16191c',
  raised: '#1f2327',
  line: '#2b3035',
  ink: '#e6e9eb',
  ink2: '#a9b0b7',
  ink3: '#868e96',
  ivory: '#f4f6f7',
  up: '#35b886',
  down: '#ef6461',
  accent: '#6aa5f8',
  warn: '#e0a13c',
  // Extra series colours for charts with more than gain and loss.
  slate: '#7f93ab',
  violet: '#a394d6',
  copper: '#cf8f5d',
} as const

/** Text inside the charts, which are drawn on a canvas. */
export const CHART_FONT = "'IBM Plex Sans Variable', system-ui, sans-serif"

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
