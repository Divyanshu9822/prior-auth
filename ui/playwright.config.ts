import { defineConfig } from "@playwright/test";

/** Runs against a demo stack of its own. "make test-ui" starts and removes it. */
export default defineConfig({
  testDir: "tests",
  workers: 3,
  timeout: 20_000,
  use: {
    baseURL: process.env.SITE_URL ?? "http://localhost:8180",
    timezoneId: "America/New_York",
    contextOptions: { reducedMotion: "reduce" },
    trace: "retain-on-failure",
  },
});
