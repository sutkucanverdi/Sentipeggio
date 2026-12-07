import { defineConfig } from 'vitest/config'

// Unit tests cover pure helpers only, so they run in plain Node without a DOM.
export default defineConfig({
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
    // theme.test.ts reads the design tokens from index.css; other CSS stays stubbed.
    css: { include: [/index\.css/] },
  },
})
