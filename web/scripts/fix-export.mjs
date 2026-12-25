// On Windows, `next build` writes the per-segment page data of a static export as nested folders
// (__next.run/__PAGE__.txt), but the browser asks for dotted file names (__next.run.__PAGE__.txt).
// The 404 makes every client navigation a full page reload. This renames them; elsewhere it does nothing.
import { readdirSync, renameSync, rmSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

function flatten(folder, into, prefix) {
  for (const entry of readdirSync(folder, { withFileTypes: true })) {
    const path = join(folder, entry.name);
    if (entry.isDirectory()) flatten(path, into, `${prefix}.${entry.name}`);
    else renameSync(path, join(into, `${prefix}.${entry.name}`));
  }
}

function walk(folder) {
  for (const entry of readdirSync(folder, { withFileTypes: true })) {
    if (!entry.isDirectory()) continue;
    const path = join(folder, entry.name);
    if (entry.name.startsWith("__next.")) {
      flatten(path, folder, entry.name);
      rmSync(path, { recursive: true });
    } else if (entry.name !== "_next") {
      walk(path);
    }
  }
}

walk(fileURLToPath(new URL("../out", import.meta.url)));
