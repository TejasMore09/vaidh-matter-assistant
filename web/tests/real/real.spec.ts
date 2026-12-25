// Every screen over real saved runs, as each person. See playwright.real.config.ts for how to start the API.
import { expect, test, type Page } from "@playwright/test";
import { raw } from "../raw";
import { corpus, PEOPLE, RESTRICTED, runNames, strings } from "./records";

const SCREENS = ["/", "/ask/", "/run/", "/approvals/", "/break/", "/investigation/", "/time/", "/experiments/"];

interface Watch {
  problems: string[];
  bodies: string[];
  actors: Set<string>;
}

async function watch(page: Page): Promise<Watch> {
  const found: Watch = { problems: [], bodies: [], actors: new Set() };
  page.on("pageerror", (error) => found.problems.push(`page error: ${error.message}`));
  page.on("request", (request) => {
    const actor = request.headers()["x-actor-id"];
    if (actor) found.actors.add(actor);
  });
  page.on("response", async (response) => {
    const url = new URL(response.url());
    if (url.origin !== "http://127.0.0.1:8765") found.problems.push(`external request: ${response.url()}`);
    if (response.status() >= 400) found.problems.push(`${response.status()} ${url.pathname}${url.search}`);
    // The stream never ends; its rows are the trace rows, read above.
    if (url.pathname.startsWith("/api/") && !url.pathname.endsWith("/stream")) {
      found.bodies.push(await response.text().catch(() => ""));
    }
  });
  return found;
}

async function settle(page: Page) {
  await expect(page.locator("main .animate-spin")).toHaveCount(0, { timeout: 30_000 });
  await page.waitForTimeout(600);
}

async function as(page: Page, actor: string, run: string) {
  await page.addInitScript(
    ([who, where]) => {
      localStorage.setItem("vaidh.mode", "live");
      localStorage.setItem("vaidh.actor", who!);
      localStorage.setItem("vaidh.run", where!);
    },
    [actor, run],
  );
}

/** All that a person can read on the page, tooltips and labels included. */
const shown = (page: Page) =>
  page.evaluate(() => {
    const extra = [...document.querySelectorAll("*")].flatMap((e) =>
      ["title", "aria-label", "value", "href"].map((name) => e.getAttribute(name) ?? ""),
    );
    const options = [...document.querySelectorAll("option")].map((o) => o.textContent ?? "");
    return `${document.body.innerText} ${options.join(" ")} ${extra.join(" ")}`.replace(/\s+/g, " ");
  });

/** A scroll area inside another scroll area. */
const nested = (page: Page) =>
  page.evaluate(() => {
    const scrolls = (e: Element) =>
      /(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 1;
    return [...document.querySelectorAll("main *")]
      .filter(scrolls)
      .filter((e) => {
        for (let up = e.parentElement; up; up = up.parentElement) if (scrolls(up)) return true;
        return false;
      })
      .map((e) => `${e.tagName.toLowerCase()} ${e.getAttribute("aria-label") ?? e.className}`);
  });

let runs: string[] = [];
test.beforeAll(async ({ request }) => {
  runs = await runNames(request);
});

for (const actor of PEOPLE) {
  test(`every screen of every run as ${actor}`, async ({ page }, info) => {
    const seen = await watch(page);
    const report: string[] = [];
    await page.setViewportSize({ width: 1280, height: 800 });
    for (const run of runs) {
      await as(page, actor, run);
      for (const path of SCREENS) {
        await page.goto(path);
        await settle(page);
        const at = `${run} ${path}`;
        // Experiments names its approaches and cases as the results file does.
        if (path !== "/experiments/") for (const id of await raw(page)) report.push(`${at}: raw "${id}"`);
        for (const area of await nested(page)) report.push(`${at}: nested scroll ${area}`);
        const alert = await page.locator("main [role=alert]").allInnerTexts();
        if (alert.length) report.push(`${at}: alert ${alert.join(" / ").replace(/\s+/g, " ")}`);
        if (actor === "nisha") await page.screenshot({ path: info.outputPath(`${run}${path.replaceAll("/", "-")}.png`) });
      }
    }
    console.log(`${actor}\n${[...new Set(report)].join("\n")}`);
    expect(seen.problems).toEqual([]);
    expect([...seen.actors]).toEqual([actor]);
  });
}

for (const actor of RESTRICTED) {
  test(`${actor} never receives or sees what only others may`, async ({ page, request }) => {
    const seen = await watch(page);
    await page.setViewportSize({ width: 1280, height: 800 });
    let checked = 0;
    for (const run of runs) {
      const own = JSON.stringify([...strings(await corpus(request, run, actor))]);
      const others = strings((await Promise.all(["nisha", "arjun", "kavya", "dev"].map((p) => corpus(request, run, p)))).flat());
      const forbidden = [...others].filter((s) => !own.includes(JSON.stringify(s).slice(1, -1)));
      checked += forbidden.length;

      // First as a lawyer, so anything kept from that session would show up after the switch.
      await as(page, "nisha", run);
      await page.goto("/");
      await settle(page);
      const lawyerLinks: string[] = [];
      for (const path of SCREENS) {
        await page.goto(path);
        await settle(page);
        lawyerLinks.push(page.url().replace("as=nisha", `as=${actor}`));
      }
      seen.bodies.length = 0;
      await page.getByLabel("Viewing as").selectOption(actor);
      await settle(page);

      const texts: string[] = [];
      const visit = async () => {
        await settle(page);
        texts.push(await shown(page));
      };
      for (const path of SCREENS) {
        await page.getByRole("navigation", { name: "Screens" }).locator(`a[href="${path}"]`).click();
        await visit();
      }
      // Addresses a lawyer was at, and ones that name a lawyer's records outright.
      await as(page, actor, run);
      for (const url of [...lawyerLinks, `/ask/?request=S01&as=${actor}`, `/approvals/?item=AP-A-01&as=${actor}`, `/investigation/?inquiry=1&as=${actor}`]) {
        await page.goto(url);
        await visit();
      }
      const everything = `${texts.join(" ")} ${seen.bodies.join(" ").replace(/\\n/g, " ").replace(/\s+/g, " ")}`;
      expect(forbidden.filter((s) => everything.includes(s)).slice(0, 8), `${run} as ${actor}`).toEqual([]);
    }
    console.log(`${actor}: ${checked} strings that only others may see were looked for`);
    expect(seen.problems.filter((p) => !/^404 /.test(p))).toEqual([]);
  });
}
