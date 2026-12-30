import type { Page } from "@playwright/test";
import { expect, test } from "./pinned";

/** Nothing may leave the machine, and nothing may fail in the console. */
test.beforeEach(async ({ page }, info) => {
  const problems: string[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.protocol !== "data:" && url.hostname !== "127.0.0.1") problems.push(`external request ${url}`);
  });
  // A missing file of the export makes a navigation a full reload. Only the API probe may be absent.
  page.on("response", (response) => {
    if (response.status() >= 400 && !response.url().endsWith("/api/health")) {
      problems.push(`${response.status()} ${response.url()}`);
    }
  });
  page.on("pageerror", (error) => problems.push(error.message));
  info.annotations.push({ type: "watch", description: "" });
  (page as Page & { problems?: string[] }).problems = problems;
});
test.afterEach(async ({ page }) => {
  expect((page as Page & { problems?: string[] }).problems).toEqual([]);
});

const viewAs = (page: Page, person: string) => page.getByLabel("Viewing as").selectOption(person);

async function openFirstAnswer(page: Page) {
  await page.goto("/ask/");
  await expect(page.getByText("Recorded run", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Prepare this matter for review/ }).click();
  await expect(page.getByTestId("answer")).toContainText("working brief has been prepared");
}

test("ask a question and open a citation", async ({ page }) => {
  await page.goto("/ask/");
  await page.getByLabel("Ask about the matter").fill("Is the hearing tomorrow?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByText("answers only the questions listed below")).toBeVisible();

  await page
    .getByLabel("Ask about the matter")
    .fill("Prepare this matter for review. Give me a numbered brief covering both accounts, useful authorities, what evidence is missing and the team's next steps.");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByTestId("answer")).toContainText("working brief has been prepared");

  const claim = page.locator('li[data-standing="claim"]').first();
  await expect(claim).toContainText("Party claim, not proven");
  await claim.getByRole("button", { name: /^Source 1:/ }).click();
  await expect(page.getByTestId("passage")).toHaveText(
    /The petitioner says it has received only INR 80,000\.\s+It says INR 400,000 remains unpaid\./,
  );
  await expect(page.getByRole("region", { name: "Source", exact: true })).toContainText("Petition v1");
});

test("the recorded run plays to the end", async ({ page }) => {
  await page.goto("/run/");
  await page.getByLabel("Speed").selectOption("16");
  await expect(page.getByTestId("task-t2")).toHaveAttribute("data-status", "done", { timeout: 30_000 });
  await expect(page.getByRole("button", { name: "Replay" })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("progress")).toHaveText(/step (\d+) of \1$/);
  await expect(page.getByTestId("task-t1")).toHaveAttribute("data-status", "done");
  await page.getByTestId("task-t2").click();
  const task = page.getByRole("region", { name: "Selected task" });
  await expect(task).toContainText("in the library: 5 passages");
  await task.getByRole("button", { name: "Show raw" }).click();
  await expect(task).toContainText("search_library");
});

test("a stale approval cannot be approved", async ({ page }) => {
  await page.goto("/approvals/");
  await page.getByTestId("approval-AP-A-01").click();
  await expect(page.getByText("This approval no longer holds: an approved source has been replaced")).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toBeDisabled();
  await expect(page.getByText("Replaced since by v2")).toBeVisible();

  // Once the court notice is amended, the earlier proposal is gone and the old approval stays stale.
  await page.getByLabel("Moment in the recording").selectOption("E08");
  await expect(page.getByTestId("proposal-hearing-reminder-01")).toHaveCount(0);
  await expect(page.getByTestId("approval-AP-A-01")).toContainText("No longer holds");
  await page.getByLabel("Moment in the recording").selectOption("");

  await page.getByTestId("approval-AP-A-02").click();
  await expect(page.getByTestId("receipt")).toContainText("Matches the approval");
});

test("only a permitted approver can approve a waiting proposal", async ({ page }) => {
  await page.goto("/approvals/");
  await page.getByLabel("Moment in the recording").selectOption("E06");
  await page.getByTestId("proposal-act-56ca98c763").click();
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toBeEnabled();

  await viewAs(page, "dev");
  await page.getByLabel("Moment in the recording").selectOption("E06");
  await page.getByTestId("proposal-act-56ca98c763").click();
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toBeDisabled();
  await expect(page.getByText("You may not approve actions on this matter.")).toBeVisible();
});

test("switching person clears the previous person's records", async ({ page }) => {
  await openFirstAnswer(page);
  await page.getByRole("button", { name: /^Source 1:/ }).first().click();
  // The first source is open already, so wait for the choice to reach the address.
  await expect(page).toHaveURL(/source=1/);
  await expect(page.getByTestId("passage")).toBeVisible();

  // Watches every change after the switch: none of matter A's records may appear for Farah.
  await page.evaluate(() => {
    const leaks: string[] = [];
    (window as unknown as { leaks: string[] }).leaks = leaks;
    const select = document.querySelector<HTMLSelectElement>('select[aria-label="Viewing as"]')!;
    new MutationObserver(() => {
      if (select.value !== "farah") return;
      const shown = document.querySelector("main")!.textContent ?? "";
      for (const hidden of ["400,000", "petitioner", "working brief", "Horizon"]) {
        if (shown.includes(hidden)) leaks.push(hidden);
      }
    }).observe(document.body, { subtree: true, childList: true, characterData: true });
  });
  await viewAs(page, "farah");
  await expect(page.getByRole("button", { name: /Malabar workspace/ })).toBeVisible();
  // Farah's own question opens, about her own matter.
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Malabar");
  expect(await page.evaluate(() => (window as unknown as { leaks: string[] }).leaks)).toEqual([]);

  // A link carrying the other person's selection is ignored.
  await page.goto("/ask/?request=S01&source=1&as=nisha");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Malabar");
  await expect(page.locator("main")).not.toContainText("400,000");
});

test("plays the recorded examples of breaking a run", async ({ page }) => {
  await page.goto("/break/");
  await expect(page.getByRole("heading", { name: "Worker killed: after the commit, before the reply" })).toBeVisible();
  await page.getByRole("button", { name: "Skip to end" }).click();
  await expect(page.getByTestId("effects")).toContainText("Duplicate effects0");
  await expect(page.getByTestId("original")).toContainText("Unchanged");
  await expect(page.getByTestId("original").getByRole("row", { name: /^Trace rows/ })).toBeVisible();

  await page.getByRole("button", { name: /Reply lost after a write/ }).click();
  await page.getByRole("button", { name: "Skip to end" }).click();
  await expect(page.getByRole("list", { name: "Recovery, step by step" })).toContainText("Check action");
  await expect(page.getByTestId("effects")).toContainText("Effects committed1");

  // The sandbox recording belongs to Nisha; another person is not given it.
  await viewAs(page, "farah");
  await expect(page.getByRole("heading", { name: "Recorded examples" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Sandbox copy/ })).toHaveCount(0);
  await expect(page.locator("main")).not.toContainText("sandbox-ada124");
});

test("shows both sides, verdicts and what would change a conclusion", async ({ page }) => {
  await page.goto("/investigation/");
  await expect(page.getByText("Position for")).toBeVisible();
  await expect(page.getByText("Position against")).toBeVisible();
  await expect(page.getByTestId("evidence-against").getByRole("button").first()).toBeVisible();

  await page.getByTestId("evidence-for").getByRole("button").first().click();
  await expect(page.getByRole("region", { name: "Source", exact: true })).toContainText("National Insurance");

  await page.getByRole("button", { name: /^Issue 2 / }).click();
  await expect(page.getByTestId("conclusion-K2")).toContainText("Reconsidered: substance changed");
  await expect(page.getByTestId("claim-C3")).toContainText("Rejected because:");

  await page.getByRole("button", { name: /Authorities cited but not available/ }).click();
  await expect(page.getByText("(2011) 12 SCC 349", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /What would change the conclusions/ }).click();
  await expect(page.getByText("The underlying contract document", { exact: false }).first()).toBeVisible();

  await viewAs(page, "arjun");
  await expect(page.getByText("No investigation to show")).toBeVisible();
  await expect(page.locator("main")).not.toContainText("no-dues");
});

test("time travel shows what a change made stale and what it left alone", async ({ page }) => {
  await page.goto("/time/");
  const moment = page.getByTestId("moment");
  await expect(moment).toHaveAttribute("title", "E08");
  await expect(moment).toContainText("Documents arrived");
  const impact = page.getByTestId("impact-matter-a-court-notice");
  await expect(impact).toContainText("Became stale (1)");
  await expect(impact).toContainText("Approval of Hearing preparation");
  await expect(impact).toContainText("Left alone");
  await expect(page.getByTestId("window")).toContainText("Reviewed at once");

  // Before the amendment the approval still held.
  await page.getByRole("button", { name: "Previous event" }).click();
  await expect(moment).toHaveAttribute("title", "E07");
  const stood = page.getByRole("region", { name: "The matter as it stood" });
  const approval = stood.locator("li", { hasText: "Approval of" });
  await expect(approval).toContainText("Holds");

  await page.getByRole("slider", { name: "Event" }).press("ArrowRight");
  await expect(moment).toHaveAttribute("title", "E08");
  await expect(approval).toContainText("No longer holds");

  await viewAs(page, "farah");
  await expect(page.getByText("No timeline to show")).toBeVisible();
  await expect(page.locator("main")).not.toContainText("Aster");
});

test("the workspace opens first, marks claims and links everything to its source", async ({ page }) => {
  await page.goto("/");
  const client = page.getByRole("region", { name: "The client's account" });
  const other = page.getByRole("region", { name: "The other side's account" });
  await expect(client).toContainText("Claim, not proven");
  await expect(other).toContainText("Claim, not proven");
  await other.getByRole("button", { name: "Response v2" }).first().click();
  await expect(page.getByTestId("passage")).toBeVisible();

  const hearing = page.getByRole("region", { name: "Hearing and reminder" });
  await expect(hearing).toContainText("23 Apr 2026, 11:00 IST");
  await expect(hearing).toContainText("Saved in the calendar");
  const tasks = page.getByRole("region", { name: "Tasks" });
  await expect(tasks.getByRole("row", { name: /research note/ })).toContainText("No owner named");
  await expect(tasks.getByRole("row", { name: /research note/ })).toContainText("Open");
  await expect(page.getByRole("region", { name: "What is missing" })).toContainText("Bank statements");
  await expect(page.getByRole("region", { name: "Since your last visit" })).toContainText("No earlier visit");

  // The client sees the filings and their own question, never the team's brief.
  await viewAs(page, "meera");
  await expect(page.getByRole("region", { name: "The petition" })).toBeVisible();
  await expect(page.getByRole("region", { name: "What is missing" })).toContainText("Bank statement entries");
  await expect(page.locator("main")).not.toContainText("Team note");
  await expect(page.locator("main")).not.toContainText("research note");

  await viewAs(page, "farah");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Matter B");
  // "Aster" is in Farah's own message; nothing of that matter's records may be.
  for (const hidden of ["400,000", "Horizon", "Hearing preparation", "bank statement"]) {
    await expect(page.locator("main")).not.toContainText(hidden);
  }
});

test("the workspace says what changed since the last visit", async ({ page, context }) => {
  await page.goto("/");
  await expect(page.getByRole("region", { name: "Since your last visit" })).toContainText("No earlier visit");
  // A later visit, in a new tab: nothing has happened in between.
  const again = await context.newPage();
  await again.goto("/");
  const since = again.getByRole("region", { name: "Since your last visit" });
  await expect(since).toContainText("You last looked when the matter stood at");
  await expect(since).toContainText("Nothing has changed.");
});

test("experiments keep the phases apart and call no overlapping result better", async ({ page }) => {
  await page.goto("/experiments/");
  const common = page.getByRole("region", { name: "Common cases: baseline and proposed system" });
  await expect(common.getByTestId("phase-final")).toContainText("Not run after the freeze");
  await expect(common.getByTestId("phase-post-fix")).toContainText("One trial each");
  const first = common.getByTestId("phase-development");
  await expect(first).toContainText("neither is called better");
  await expect(first).not.toContainText("is above");
  await expect(first.getByRole("img", { name: /against estimated cost/ })).toBeVisible();

  // No chart leaves most of its area empty: some dot lies in the lowest quarter of every scale, and approaches
  // that all reached the same get a sentence and no chart.
  for (const chart of await page.getByRole("img", { name: /against estimated cost/ }).all()) {
    const [lowest, floor, band] = await chart.evaluate((svg) => {
      const lines = [...svg.querySelectorAll("line.stroke-border")].map((l) => Number(l.getAttribute("y1")));
      const ends = [...svg.querySelectorAll("circle, line.stroke-primary")].flatMap((e) =>
        ["cy", "y1", "y2"].map((name) => Number(e.getAttribute(name) ?? 0)),
      );
      return [Math.max(...ends), Math.max(...lines), 48];
    });
    expect(floor - lowest).toBeLessThanOrEqual(band);
  }

  await first.getByText("Case by case, with the raw runs").click();
  const link = first.getByRole("link", { name: "Trial 1" }).first();
  const raw = await page.request.get((await link.getAttribute("href"))!);
  expect(raw.ok()).toBe(true);
  expect(await raw.text()).toContain('"kind"');

  // The raw runs hold matter records: they are not linked for the client, who is not sent their addresses.
  await page.evaluate(() => localStorage.setItem("vaidh.actor", "meera"));
  const asked: string[] = [];
  page.on("request", (request) => asked.push(request.url()));
  await page.reload();
  await expect(common.getByTestId("phase-development")).toBeVisible();
  expect(asked.filter((url) => url.includes("links.json"))).toEqual([]);
  await expect(common.getByTestId("phase-development")).toBeVisible();
  await expect(page.getByRole("link", { name: /^Trial/ })).toHaveCount(0);
});
