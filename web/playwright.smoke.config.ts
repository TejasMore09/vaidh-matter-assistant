import { defineConfig } from "@playwright/test";
import base from "./playwright.config";

// Opens every screen of the built app as every person, whatever was recorded. Used by `npm run rerecord`.
export default defineConfig({ ...base, testDir: "tests/smoke" });
