// Holds for any recording: no names or numbers of a particular run appear here.
import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { raw } from "../raw";

const story = JSON.parse(readFileSync(new URL("../../public/fixtures/story.json", import.meta.url), "utf-8")) as {
  actors: { actor_id: string }[];
};
const SCREENS = ["/", "/ask/", "/run/", "/approvals/", "/break/", "/investigation/", "/time/", "/experiments/"];

for (const { actor_id: actor } of story.actors) {
  test(`every screen opens as ${actor}`, async ({ page }) => {
    const problems: string[] = [];
    page.on("pageerror", (error) => problems.push(`page error: ${error.message}`));
    page.on("response", (response) => {
      const path = new URL(response.url()).pathname;
      if (response.status() >= 400) problems.push(`${response.status()} ${path}`);
      const own = /^\/fixtures\/\w+\.(.+)\.json$/.exec(path);
      if (own && own[1] !== actor) problems.push(`fetched another person's records: ${path}`);
    });
    await page.addInitScript((who) => {
      localStorage.setItem("vaidh.mode", "recorded");
      localStorage.setItem("vaidh.actor", who);
    }, actor);
    for (const path of SCREENS) {
      await page.goto(path);
      await expect(page.locator("main"), path).toContainText(/\w/);
      await expect(page.locator("main .animate-spin")).toHaveCount(0);
      const alerts = await page.locator("main [role=alert]").allInnerTexts();
      expect(alerts, path).toEqual([]);
      // Experiments names its approaches and cases as the results file does.
      if (path !== "/experiments/") expect(await raw(page), path).toEqual([]);
      expect(await page.getByLabel("Viewing as").inputValue(), path).toBe(actor);
    }
    expect(problems).toEqual([]);
  });
}
