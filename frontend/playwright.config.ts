import { defineConfig } from "@playwright/test";
import { resolve } from "node:path";

const baselineOnly = process.env.ATENDEFLOW_BASELINE_ONLY === "1";
const python = process.env.ATENDEFLOW_PYTHON ?? resolve("..", ".venv", "Scripts", "python.exe");
export const backend = "http://127.0.0.1:8765";
export const dashboard = "http://127.0.0.1:3100";

export default defineConfig({
  testDir: "./tests",
  workers: 1,
  timeout: 75_000,
  expect: { timeout: 6500 },
  reporter: "list",
  use: {
    channel: "chrome", baseURL: dashboard, locale: "pt-BR", timezoneId: "America/Sao_Paulo",
    colorScheme: "light", trace: "retain-on-failure", actionTimeout: 12_000,
  },
  projects: [
    { name: "desktop", use: { viewport: { width: 1440, height: 960 } } },
    { name: "mobile", use: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } },
  ],
  webServer: [
    { command: '"' + python + '" -u tests/fixture.py', url: backend + "/api/business", timeout: 90_000 },
    ...(baselineOnly ? [] : [{
      command: "npm run start -- --port 3100", url: dashboard, timeout: 90_000,
      env: { ATENDEFLOW_BACKEND_URL: backend, NEXT_TELEMETRY_DISABLED: "1" },
    }]),
  ],
});
