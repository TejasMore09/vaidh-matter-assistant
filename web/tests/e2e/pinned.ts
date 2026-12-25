// The browser tests name records of one recording. They are given that recording (tests/fixtures),
// whatever the app was built with, so they keep their meaning after `npm run rerecord`.
import { test as base } from "@playwright/test";
import { readFileSync } from "node:fs";
import { split } from "../../scripts/split.mjs";

export const read = (name: string) =>
  JSON.parse(readFileSync(new URL(`../fixtures/${name}.json`, import.meta.url), "utf-8"));

const files = split(read("story_run"), read("window_run"), read("investigation_run"));

export const test = base.extend<{ pinned: void }>({
  pinned: [
    async ({ context }, use) => {
      await context.route("**/fixtures/*.json", (route) => {
        const name = new URL(route.request().url()).pathname.split("/").at(-1)!.replace(/\.json$/, "");
        return name in files ? route.fulfill({ json: files[name] }) : route.fulfill({ status: 404, body: "" });
      });
      const { rows, ...results } = read("results_data");
      const data = { ...results, rows: rows.map((row: object) => ({ ...row, raw: undefined })) };
      await context.route("**/results/data.json", (route) => route.fulfill({ json: data }));
      const links = rows.map((row: { raw: string | null }) => row.raw);
      await context.route("**/results/links.json", (route) => route.fulfill({ json: links }));
      await use();
    },
    { auto: true },
  ],
});

export { expect } from "@playwright/test";
