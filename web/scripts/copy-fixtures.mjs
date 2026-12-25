// Copies the recorded runs from docs/fixtures (read-only) into public/, so recorded mode needs no backend.
import { copyFileSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const from = new URL("../../docs/fixtures/", import.meta.url);
const to = new URL("../public/fixtures/", import.meta.url);
mkdirSync(to, { recursive: true });
for (const name of ["story_run.json", "window_run.json", "investigation_run.json"]) {
  copyFileSync(fileURLToPath(new URL(name, from)), fileURLToPath(new URL(name, to)));
}
