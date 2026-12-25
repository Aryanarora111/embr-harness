import { defineConfig } from '@playwright/test';

// Runs against a real server that is already up: EMBR_URL. `python -m embr_twin.checks.api_metrics G_frontend`
// starts one and runs this suite. Software WebGL, because a test machine may have no GPU.
export default defineConfig({
  testDir: 'e2e',
  timeout: 150_000,
  workers: 1,
  outputDir: 'test-results',
  use: {
    baseURL: process.env.EMBR_URL ?? 'http://127.0.0.1:8770',
    viewport: { width: 1440, height: 900 },
    launchOptions: {
      executablePath: process.env.EMBR_CHROMIUM || undefined,
      args: ['--no-sandbox', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
    },
  },
});
