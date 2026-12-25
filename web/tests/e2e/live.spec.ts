// Live mode against a stand-in for the API, answering from the recorded run.
import { expect, test, type Page, type Route } from "@playwright/test";
import { readFileSync } from "node:fs";

const story = JSON.parse(readFileSync(new URL("../../../docs/fixtures/story_run.json", import.meta.url), "utf-8"));
const nisha = story.people.nisha;

interface Seen {
  path: string;
  method: string;
  actor: string | undefined;
  body: unknown;
}

async function fakeApi(page: Page, streams: string[]) {
  const seen: Seen[] = [];
  let copied = false;
  const report = {
    run: "live-story-2-sandbox-abc",
    copy_of: "live-story-2",
    change: { kill_worker_at: "after_commit", model: "stand_in" },
    status: "finished",
    result: {
      requests: [{ request_id: "S05", kind: "approval", turn: 5, status: "finished", outcome: "success" }],
      worker_killed: true,
      workers_used: 2,
      tool_calls_refused: null,
      new_effects: { tasks: 0, calendar: 1, outbox: 0, ledger: 1 },
      duplicate_effects: 0,
      audit_chain_intact: true,
    },
  };
  const state = Object.assign({}, ...Object.values(nisha.states));
  await page.route("**/api/**", async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace("/api/runs/live-story-2", "");
    seen.push({
      path: path + url.search,
      method: request.method(),
      actor: request.headers()["x-actor-id"],
      body: request.postDataJSON(),
    });
    const json = (body: unknown, status = 200) => route.fulfill({ status, json: body });
    if (url.pathname === "/api/health") return json({ status: "ok" });
    if (url.pathname === "/api/runs") return json([story.run]);
    if (url.pathname === `/api/runs/${report.run}/break`) return json(report);
    if (url.pathname === `/api/runs/${report.run}/trace`) return json(copied ? nisha.trace : []);
    if (path === "/break" && request.method() === "POST") {
      copied = true;
      return json({ run: report.run }, 202);
    }
    if (path === "/trace") return json(nisha.trace.slice(0, 40));
    if (path === "") return json(story.run);
    if (path === "/actors") return json(story.actors);
    if (path === "/requests") return json(nisha.requests);
    if (path === "/events") return json(nisha.events);
    if (path === "/documents") return json(nisha.documents);
    if (path === "/state") return json(state);
    if (path === "/stream") {
      // Each reply ends, which the app treats as a dropped connection.
      return route.fulfill({ contentType: "text/event-stream", body: streams.shift() ?? "" });
    }
    if (path === "/approvals" && request.method() === "POST") {
      return json({ detail: "run live-story-2 is being worked on" }, 409);
    }
    if (path === "/approvals") {
      const waiting = { ...state.proposals.find((p: { uid: string }) => p.uid === "hearing-reminder-02") };
      Object.assign(waiting, { uid: "hearing-reminder-03", status: "proposed" });
      return json({ proposals: [waiting], approvals: nisha.approvals.approvals, may_approve: true });
    }
    return json({ detail: "no such record" }, 404);
  });
  return seen;
}

const wire = (rows: { n: number }[]) =>
  rows.map((row) => `id: ${row.n}\nevent: trace\ndata: ${JSON.stringify(row)}\n\n`).join("") +
  `event: run\ndata: {"busy": false, "last": ${rows.at(-1)!.n}}\n\n`;

test("follows the stream with the person's header, resumes and drops repeats", async ({ page }) => {
  const rows = nisha.trace.filter((r: { turn: number; n: number }) => r.n <= 31);
  const seen = await fakeApi(page, [wire(rows.slice(0, 15)), wire(rows.slice(10))]);
  await page.goto("/run/?mode=live&request=S01");
  await expect(page.getByTestId("task-t2")).toHaveAttribute("data-status", "done", { timeout: 15_000 });
  await expect(page.getByText("Disconnected, reconnecting")).toBeVisible();
  const streams = seen.filter((s) => s.path.startsWith("/stream"));
  expect(streams.slice(0, 2).map((s) => s.path)).toEqual(["/stream?after=0", `/stream?after=${rows[14].n}`]);
  expect(streams[0]!.actor).toBe("nisha");
  const reads = rows.filter((r: { kind: string; name: string }) => r.kind === "tool" && r.name === "read_document");
  await expect(page.getByRole("region", { name: "Timeline" }).getByText("read_document", { exact: true })).toHaveCount(
    reads.length,
  );
});

test("sends the exact hash when approving and shows the server's refusal", async ({ page }) => {
  const seen = await fakeApi(page, []);
  await page.goto("/approvals/?mode=live");
  await page.getByTestId("proposal-hearing-reminder-03").click();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await page.getByRole("button", { name: "Confirm approval" }).click();
  await expect(page.getByText("run live-story-2 is being worked on")).toBeVisible();
  const sent = seen.find((s) => s.method === "POST")!;
  expect(sent.actor).toBe("nisha");
  expect(sent.body).toEqual({
    action_id: "hearing-reminder-03",
    payload_hash: nisha.approvals.approvals[1].payload_hash,
    carry_out: false,
  });
});

test("says when the API cannot be reached", async ({ page }) => {
  await page.route("**/api/**", (route) => route.abort());
  await page.goto("/?mode=live");
  await expect(page.getByText("Disconnected: The API cannot be reached.")).toBeVisible();
});

test("breaks a copy and checks the original is unchanged", async ({ page }) => {
  const seen = await fakeApi(page, []);
  await page.goto("/break/?mode=live");
  const start = page.getByRole("button", { name: "Break a copy" });
  await expect(start).toBeDisabled();
  await page.getByLabel("Kill the worker").selectOption("after_commit");
  await start.click();
  await expect(page.getByTestId("effects")).toContainText("Effects committed1", { timeout: 15_000 });
  await expect(page.getByText("Unchanged", { exact: true })).toBeVisible();
  const sent = seen.find((s) => s.method === "POST")!;
  expect(sent.actor).toBe("nisha");
  expect(sent.body).toEqual({ kill_worker_at: "after_commit" });
  // Only the copy was written to.
  expect(seen.filter((s) => s.method === "POST")).toHaveLength(1);
});

test("says there is no run yet, on every screen", async ({ page }) => {
  const asked: string[] = [];
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    asked.push(path);
    await route.fulfill({ json: path === "/api/runs" ? [] : { status: "ok" } });
  });
  for (const path of ["/", "/run/", "/approvals/", "/break/", "/investigation/", "/time/"]) {
    await page.goto(`${path}?mode=live`);
    await expect(page.getByText("No run yet")).toBeVisible();
  }
  expect(asked.filter((p) => p !== "/api/runs" && p !== "/api/health")).toEqual([]);
});
