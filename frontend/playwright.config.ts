import { defineConfig, devices } from "@playwright/test";

const baseURL = process.env.SCHEDORA_FRONTEND_URL ?? "http://127.0.0.1:5173";

export default defineConfig({
  testDir: "./e2e",
  forbidOnly: Boolean(process.env.CI),
  use: { baseURL, trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
