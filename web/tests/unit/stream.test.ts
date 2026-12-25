import { describe, expect, it } from "vitest";
import { createSseParser, followStream, type ServerEvent } from "@/lib/sse";

const block = (n: number) => `id: ${n}\nevent: trace\ndata: {"n":${n}}\n\n`;

describe("server-sent events", () => {
  it("reads events split anywhere, with any line ending, and ignores comments", () => {
    const seen: ServerEvent[] = [];
    const parse = createSseParser((e) => seen.push(e));
    const wire = `: still here\r\n\r\nid: 1\r\nevent: trace\r\ndata: {"a":\r\ndata: 1}\r\n\r\n`;
    for (const character of wire) parse(character);
    expect(seen).toEqual([{ event: "trace", data: '{"a":\n1}', id: "1" }]);
  });

  it("reconnects from the last row seen and drops repeats", async () => {
    const stop = new AbortController();
    const asked: string[] = [];
    const rows: number[] = [];
    const statuses: string[] = [];
    // The first connection ends after two rows; the second repeats one of them.
    const replies = [block(1) + block(2), block(2) + block(3)];
    await followStream<{ n: number }>({
      url: (after) => `/stream?after=${after}`,
      headers: { "X-Actor-Id": "nisha" },
      signal: stop.signal,
      onRow: (row) => rows.push(row.n),
      onRun: () => {},
      onStatus: (status) => statuses.push(status),
      wait: async () => {
        if (!replies.length) stop.abort();
      },
      fetcher: async (url, init) => {
        asked.push(String(url));
        expect((init?.headers as Record<string, string>)["X-Actor-Id"]).toBe("nisha");
        return new Response(replies.shift() ?? "");
      },
    });
    expect(rows).toEqual([1, 2, 3]);
    expect(asked).toEqual(["/stream?after=0", "/stream?after=2"]);
    expect(statuses).toContain("disconnected");
    expect(statuses.at(-1)).toBe("ended");
  });

  it("stops when the server refuses the person", async () => {
    const statuses: string[] = [];
    await followStream<{ n: number }>({
      url: () => "/stream",
      headers: {},
      signal: new AbortController().signal,
      onRow: () => {},
      onRun: () => {},
      onStatus: (status) => statuses.push(status),
      fetcher: async () => new Response("", { status: 403 }),
    });
    expect(statuses).toEqual(["connecting", "refused"]);
  });
});
