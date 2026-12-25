import type { Page } from "@playwright/test";

/** Each finished screen in a state worth looking at, in recorded mode. */
export const SCREENS: { name: string; open: (page: Page) => Promise<void> }[] = [
  {
    name: "00-workspace",
    async open(page) {
      await page.goto("/");
      await page.getByRole("region", { name: "Since your last visit" }).waitFor();
    },
  },
  {
    name: "00b-workspace-source",
    async open(page) {
      await page.goto("/");
      await page.getByRole("region", { name: "The other side's account" }).getByRole("button").first().click();
      await page.getByTestId("passage").waitFor();
    },
  },
  {
    name: "00c-workspace-client",
    async open(page) {
      await page.goto("/");
      await page.getByLabel("Viewing as").selectOption("meera");
      await page.getByRole("region", { name: "The petition" }).waitFor();
    },
  },
  {
    name: "01-ask",
    async open(page) {
      await page.goto("/ask/?request=S01&source=1");
      await page.getByTestId("passage").waitFor();
    },
  },
  {
    name: "01b-ask-refusal",
    async open(page) {
      await page.goto("/ask/");
      await page.getByLabel("Viewing as").selectOption("meera");
      await page.getByRole("button", { name: /What bank material/ }).click();
      await page.getByRole("heading", { name: "Sources" }).waitFor();
    },
  },
  {
    name: "02-live-run",
    async open(page) {
      await page.goto("/run/?request=S04");
      await page.getByRole("button", { name: "Skip to end" }).click();
      await page.getByTestId("task-t2").click();
    },
  },
  {
    name: "02b-live-run-mid",
    async open(page) {
      await page.goto("/run/?request=S04");
      await page.getByLabel("Speed").selectOption("4");
      await page.locator('[data-testid="task-t1"][data-status="running"]').waitFor();
      await page.getByRole("button", { name: "Pause" }).click();
    },
  },
  {
    name: "03-approvals-stale",
    async open(page) {
      await page.goto("/approvals/?item=AP-A-01");
      await page.getByText("This approval no longer holds").waitFor();
      await page.getByRole("figure").waitFor();
    },
  },
  {
    name: "03b-approvals-waiting",
    async open(page) {
      await page.goto("/approvals/?event=E08");
      await page.getByRole("button", { name: "Approve", exact: true }).waitFor();
    },
  },
  {
    name: "03c-approvals-receipt",
    async open(page) {
      await page.goto("/approvals/?item=AP-A-02");
      await page.getByTestId("receipt").waitFor();
    },
  },
  {
    name: "04-break",
    async open(page) {
      await page.goto("/break/");
      await page.getByRole("button", { name: "Skip to end" }).click();
      await page.getByTestId("effects").waitFor();
    },
  },
  {
    name: "04b-break-lost-reply",
    async open(page) {
      await page.goto("/break/?example=lost-reply&as=nisha");
      await page.getByRole("button", { name: "Skip to end" }).click();
      await page.getByTestId("effects").waitFor();
    },
  },
  {
    name: "05-investigation",
    async open(page) {
      await page.goto("/investigation/?view=I2&as=nisha");
      await page.getByTestId("conclusion-K2").waitFor();
    },
  },
  {
    name: "05b-investigation-quote",
    async open(page) {
      await page.goto("/investigation/?view=I1&as=nisha");
      await page.getByTestId("evidence-for").getByRole("button").first().click();
      await page.getByRole("region", { name: "Source", exact: true }).waitFor();
    },
  },
  {
    name: "05c-investigation-missing",
    async open(page) {
      await page.goto("/investigation/?view=missing&as=nisha");
      await page.getByRole("heading", { name: "What would change the conclusions" }).waitFor();
    },
  },
  {
    name: "06-time-travel",
    async open(page) {
      await page.goto("/time/?at=E08&as=nisha");
      await page.getByTestId("impact-matter-a-court-notice").getByText("Left alone").waitFor();
      await page.getByTestId("window").waitFor();
    },
  },
  {
    name: "06b-time-travel-earlier",
    async open(page) {
      await page.goto("/time/?at=E02&as=nisha");
      await page.getByTestId("impact-matter-a-response").getByText("Left alone").waitFor();
    },
  },
  {
    name: "07-experiments",
    async open(page) {
      await page.goto("/experiments/");
      await page.getByRole("img", { name: /against estimated cost/ }).first().waitFor();
    },
  },
  {
    name: "07b-experiments-compared",
    async open(page) {
      await page.goto("/experiments/");
      await page.getByRole("img", { name: /^Recall against/ }).first().scrollIntoViewIfNeeded();
    },
  },
  {
    name: "07c-experiments-memory",
    async open(page) {
      await page.goto("/experiments/");
      await page.getByRole("region", { name: "Task 2: memory" }).getByRole("img").first().scrollIntoViewIfNeeded();
    },
  },
];
