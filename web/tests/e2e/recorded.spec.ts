import { expect, test, type Page } from "@playwright/test";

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
  await page.goto("/");
  await expect(page.getByText("Recorded run", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Prepare this matter for review/ }).click();
  await expect(page.getByTestId("answer")).toContainText("working brief has been prepared");
}

test("ask a question and open a citation", async ({ page }) => {
  await page.goto("/");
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
  await expect(page.getByRole("region", { name: "Selected task" })).toContainText("search_library");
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
  await expect(page.getByTestId("answer")).toHaveCount(0);
  await expect(page.getByTestId("passage")).toHaveCount(0);
  expect(await page.evaluate(() => (window as unknown as { leaks: string[] }).leaks)).toEqual([]);

  // A link carrying the other person's selection is ignored.
  await page.goto("/?request=S01&source=1&as=nisha");
  await expect(page.getByRole("button", { name: /Malabar workspace/ })).toBeVisible();
  await expect(page.getByTestId("answer")).toHaveCount(0);
});

test("plays the recorded examples of breaking a run", async ({ page }) => {
  await page.goto("/break/");
  await expect(page.getByRole("heading", { name: "Worker killed after the commit" })).toBeVisible();
  await page.getByRole("button", { name: "Skip to end" }).click();
  await expect(page.getByTestId("effects")).toContainText("Duplicate effects0");
  await expect(page.getByText("The recording holds no before-and-after comparison.")).toBeVisible();

  await page.getByRole("button", { name: /Reply lost after a write/ }).click();
  await page.getByRole("button", { name: "Skip to end" }).click();
  await expect(page.getByRole("list", { name: "Recovery, step by step" })).toContainText("check_action");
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

  await page.getByRole("button", { name: /^I2 / }).click();
  await expect(page.getByTestId("conclusion-K2")).toContainText("Reconsidered at turn 2: substance changed");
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
  await expect(page.getByTestId("moment")).toContainText("E08");
  const impact = page.getByTestId("impact-matter-a-court-notice");
  await expect(impact).toContainText("Became stale (1)");
  await expect(impact).toContainText("AP-A-01");
  await expect(impact).toContainText("Left alone");
  await expect(page.getByTestId("window")).toContainText("Reviewed at once");

  // Before the amendment the approval still held.
  await page.getByRole("button", { name: "Previous event" }).click();
  await expect(page.getByTestId("moment")).toContainText("E07");
  const stood = page.getByRole("region", { name: "The matter as it stood" });
  await expect(stood.locator("li", { hasText: "AP-A-01 for" })).toContainText("Holds");

  await page.getByRole("slider", { name: "Event" }).press("ArrowRight");
  await expect(page.getByTestId("moment")).toContainText("E08");
  await expect(stood.locator("li", { hasText: "AP-A-01 for" })).toContainText("No longer holds");

  await viewAs(page, "farah");
  await expect(page.getByText("No timeline to show")).toBeVisible();
  await expect(page.locator("main")).not.toContainText("Aster");
});

test("pages that are not built say so", async ({ page }) => {
  await page.goto("/workspace/");
  await expect(page.getByText("Workspace: not built yet")).toBeVisible();
  await page.getByRole("link", { name: "Experiments" }).click();
  await expect(page.getByText("Experiments: not built yet")).toBeVisible();
});
