import { defineConfig, devices } from "@playwright/test";

// Tests run against the built files in web/out (run `npm run build` first), in the Edge or Chrome
// already installed, so nothing has to be downloaded. PW_CHANNEL=chromium uses Playwright's own.
const channel = process.env.PW_CHANNEL ?? (process.platform === "win32" ? "msedge" : "chrome");

export default defineConfig({
  testDir: "tests/e2e",
  fullyParallel: true,
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:4173",
    ...devices["Desktop Chrome"],
    channel: channel === "chromium" ? undefined : channel,
    viewport: { width: 1280, height: 800 },
  },
  webServer: { command: "node scripts/serve-out.mjs", url: "http://127.0.0.1:4173", reuseExistingServer: false },
});
