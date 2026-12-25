// One command for new recordings: check the runs, record them, rebuild the app, look at every screen.
//
//   npm run rerecord -- STORY INVESTIGATION [WINDOW]
//
// Runs are folders, or names under runs/. See scripts/record.py for what each is used for.
import { spawnSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const web = fileURLToPath(new URL("..", import.meta.url));
const root = resolve(web, "..");
const runs = process.argv.slice(2);
if (runs.length < 2 || runs.length > 3) {
  console.error("Usage: npm run rerecord -- STORY INVESTIGATION [WINDOW]");
  process.exit(2);
}

const python = [join(root, ".venv", "Scripts", "python.exe"), join(root, ".venv", "bin", "python")].find(existsSync);
if (!python) {
  console.error("No Python found in .venv. Set up the repository first (uv sync).");
  process.exit(1);
}

const run = (command, args, options = {}) => spawnSync(command, args, { stdio: "inherit", ...options }).status ?? 1;
const npm = (...args) => run("npm", args, { cwd: web, shell: process.platform === "win32" });

const staged = mkdtempSync(join(tmpdir(), "vaidh-recordings-"));
const names = ["story_run.json", "investigation_run.json", "window_run.json"];
const kept = join(web, "recordings");
// A folder named from the repository root or from web/ both work.
const found = runs.map((name) => [resolve(web, name), resolve(root, name)].find((p) => existsSync(join(p, "state.sqlite"))) ?? name);

let status = run(python, ["-B", join(web, "scripts", "record.py"), "--out", staged, ...found], { cwd: root });
if (status === 0) {
  const before = names.map((name) => (existsSync(join(kept, name)) ? readFileSync(join(kept, name)) : null));
  mkdirSync(kept, { recursive: true });
  for (const name of names) copyFileSync(join(staged, name), join(kept, name));
  status = npm("run", "build");
  if (status !== 0) {
    names.forEach((name, i) => (before[i] ? writeFileSync(join(kept, name), before[i]) : rmSync(join(kept, name))));
    console.error("The build failed. The recordings are as they were before.");
  } else {
    status = npm("run", "test:smoke");
    console.log(
      status === 0
        ? "Done. The app holds the new recordings and every screen opened for every person."
        : "The app was rebuilt, but a screen has a problem (listed above). Look before showing it.",
    );
  }
}
rmSync(staged, { recursive: true, force: true }); // the temporary folder made above
process.exit(status);
