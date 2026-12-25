import { defineConfig } from "@playwright/test";
import base from "./playwright.config";

// Against a real API that is already running over copies of saved runs:
//   .venv\Scripts\python.exe -B web\scripts\serve_runs.py <story run> <window run> <investigation run>
// One at a time: the tests ask and approve in the copies.
export default defineConfig({
  ...base,
  testDir: "tests/real",
  fullyParallel: false,
  workers: 1,
  timeout: 180_000,
  use: { ...base.use, baseURL: "http://127.0.0.1:8765" },
  webServer: undefined,
});
