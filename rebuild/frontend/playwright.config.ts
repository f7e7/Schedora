import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  outputDir: process.env.SCHEDORA_BROWSER_ARTIFACTS ?? "test-results",
  use: {
    baseURL: process.env.SCHEDORA_WEB_URL ?? "http://127.0.0.1:5174",
    channel: process.env.SCHEDORA_BROWSER_CHANNEL,
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    {
      name: "tablet",
      testMatch: /(?:live-persian|live-dashboards)\.spec\.ts/,
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 820, height: 1180 },
        hasTouch: true,
      },
    },
    {
      name: "mobile",
      use: { ...devices["Pixel 7"], defaultBrowserType: "chromium" },
    },
  ],
});
