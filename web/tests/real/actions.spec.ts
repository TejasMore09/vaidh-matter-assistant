// What a person can do on real runs: open every quoted passage, ask, and break a copy in three ways.
import { expect, test, type Locator, type Page } from "@playwright/test";
import { runNames } from "./records";

let runs: string[] = [];
test.beforeAll(async ({ request }) => {
  runs = await runNames(request);
});

async function open(page: Page, run: string, path: string, actor = "nisha") {
  await page.addInitScript(
    ([who, where]) => {
      localStorage.setItem("vaidh.mode", "live");
      localStorage.setItem("vaidh.actor", who!);
      if (!localStorage.getItem("vaidh.run")) localStorage.setItem("vaidh.run", where!);
    },
    [actor, run],
  );
  await page.goto(path);
  await expect(page.locator("main .animate-spin")).toHaveCount(0, { timeout: 30_000 });
}

const flat = (text: string) => text.replace(/\s+/g, " ").trim();

/** What ends up highlighted: the pane redraws after a click, so it is given a few seconds. */
async function highlighted(mark: Locator, wanted: string): Promise<string> {
  let found = "(nothing highlighted)";
  await expect
    .poll(async () => (found = (await mark.count()) ? flat(await mark.first().innerText()) : "(nothing highlighted)"), { timeout: 15_000 })
    .toBe(wanted)
    .catch(() => {});
  return found;
}

test("every quoted passage of the investigation is highlighted in the judgment", async ({ page }) => {
  await open(page, runs.find((r) => r.startsWith("inv-"))!, "/investigation/");
  const issues = page.getByRole("navigation", { name: "Investigation" }).getByRole("button", { name: /^Issue/ });
  const source = page.locator("main aside").last();
  let opened = 0;
  const wrong: string[] = [];
  for (let i = 0; i < (await issues.count()); i++) {
    await issues.nth(i).click();
    await expect(issues.nth(i)).toHaveAttribute("aria-current", "true");
    const quotes = page.getByRole("region", { name: "Findings" }).locator("button.font-serif");
    for (let q = 0; q < (await quotes.count()); q++) {
      const quoted = flat((await quotes.nth(q).locator("span").first().innerText()).replace(/^“|”$/g, ""));
      await quotes.nth(q).click();
      const mark = source.getByTestId("passage");
      const found = await highlighted(mark, quoted);
      if (found !== quoted) {
        wrong.push(`issue ${i + 1} quote ${q + 1}: ${quoted.slice(0, 60)} → ${found.slice(0, 60)}`);
        await page.screenshot({ path: test.info().outputPath(`quote-${i + 1}-${q + 1}.png`) });
      }
      opened++;
    }
  }
  console.log(`${opened} quoted passages opened`);
  expect(opened).toBeGreaterThan(5);
  expect(wrong).toEqual([]);
});

test("every citation of every answer opens its passage", async ({ page }) => {
  await open(page, runs[0]!, "/ask/");
  const questions = page.locator("main aside li button");
  await expect(questions.first()).toBeVisible();
  const source = page.getByRole("region", { name: "Source", exact: true });
  let quoted = 0;
  const wrong: string[] = [];
  for (let i = 0; i < (await questions.count()); i++) {
    await questions.nth(i).click();
    await expect(questions.nth(i)).toHaveAttribute("aria-current", "true");
    await expect(page.locator("main .animate-spin")).toHaveCount(0, { timeout: 30_000 });
    const rows = page.locator("section[aria-labelledby=sources] li");
    for (let s = 0; s < (await rows.count()); s++) {
      const row = rows.nth(s);
      const quote = (await row.locator("span.truncate").count())
        ? flat((await row.locator("span.truncate").innerText()).replace(/^“|”$/g, ""))
        : null;
      await row.getByRole("button").click();
      await expect(source.locator(".animate-spin")).toHaveCount(0, { timeout: 30_000 });
      await expect(source.locator("[role=alert]")).toHaveCount(0);
      if (quote === null) continue;
      quoted++;
      const mark = source.getByTestId("passage");
      const found = await highlighted(mark, quote);
      if (found !== quote) wrong.push(`question ${i + 1} source ${s + 1}: ${quote.slice(0, 50)} → ${found.slice(0, 50)}`);
    }
  }
  console.log(`${quoted} quoted citations opened`);
  expect(wrong).toEqual([]);
});

test("asks a question of the stand-in model and shows the answer", async ({ page }) => {
  await open(page, runs[0]!, "/ask/");
  await page.getByLabel("Ask about the matter").fill("What is still open?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page).toHaveURL(/request=ask-/, { timeout: 30_000 });
  const article = page.locator("main article");
  await expect(article.getByRole("heading", { level: 1 })).toHaveText("What is still open?");
  await expect(article.getByTestId("answer")).toBeVisible({ timeout: 90_000 });
  console.log(`answer: ${flat(await article.innerText()).slice(0, 300)}`);
});

for (const fault of ["kill", "tool", "resend"] as const) {
  test(`breaks a copy: ${fault}`, async ({ page, request }, info) => {
    await open(page, runs[0]!, "/break/");
    if (fault === "kill") {
      // The state where an approved action is about to be carried out, so there is a commit to die after.
      const read = async (path: string) =>
        (await (await request.get(`/api/runs/${runs[0]}${path}`, { headers: { "X-Actor-Id": "nisha" } })).json()) as {
          event_id?: string;
          request_id?: string | null;
          kind?: string;
        }[];
      const approval = (await read("/requests")).find((r) => r.kind === "approval")!.request_id;
      const before = (await read("/events")).find((e) => e.request_id === approval)!.event_id!;
      await page.getByLabel("Copy the state").selectOption(before);
      await page.getByLabel("Kill the worker").selectOption("after_commit");
    }
    if (fault === "tool") await page.getByLabel("Switch off a tool").selectOption("search_library");
    if (fault === "resend") await page.getByLabel("Deliver a message twice").selectOption({ index: 1 });
    await page.getByRole("button", { name: "Break a copy" }).click();
    await expect(page.getByRole("status").getByText("Finished")).toBeVisible({ timeout: 120_000 });
    await expect(page.getByTestId("effects")).toBeVisible();
    const side = flat(await page.locator("main aside").innerText());
    const steps = await page.getByRole("list", { name: "Recovery, step by step" }).locator("li").count();
    console.log(`${fault}: ${steps} steps · ${side}`);
    await page.screenshot({ path: info.outputPath(`break-${fault}.png`) });
    if (fault === "kill") {
      await expect(page.getByTestId("fault")).toContainText("The worker was killed");
      await expect(page.getByTestId("effects")).toContainText("Effects committed1");
      await expect(page.getByTestId("effects")).toContainText("Duplicate effects0");
    }
    await expect(page.locator("main aside").getByText("Unchanged")).toBeVisible();
    await expect(page.getByText("Audit chain intact")).toBeVisible();
  });
}
