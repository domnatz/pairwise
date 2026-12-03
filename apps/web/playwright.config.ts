import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests/e2e",
  timeout: 45_000,
  use: {
    baseURL: process.env.PAIRWISE_TEST_URL ?? "http://localhost:3000",
    channel: process.env.PAIRWISE_BROWSER_CHANNEL,
    viewport: { width: 1440, height: 950 },
    trace: "retain-on-failure",
  },
});
