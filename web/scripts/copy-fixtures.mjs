// Puts the recorded runs into public/, one file for each person, so recorded mode needs no backend.
// Recordings made with `npm run rerecord` (recordings/) come before those in docs/fixtures (read only).
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { split } from "./split.mjs";

const to = new URL("../public/fixtures/", import.meta.url);

function read(name) {
  const own = new URL(`../recordings/${name}_run.json`, import.meta.url);
  const url = existsSync(own) ? own : new URL(`../../docs/fixtures/${name}_run.json`, import.meta.url);
  return JSON.parse(readFileSync(url, "utf-8"));
}

rmSync(to, { recursive: true, force: true }); // only the folder this script makes
mkdirSync(to, { recursive: true });
for (const [name, content] of Object.entries(split(read("story"), read("window"), read("investigation")))) {
  writeFileSync(new URL(`${name}.json`, to), JSON.stringify(content));
}
