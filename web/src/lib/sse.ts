// The API's event stream, read with fetch: the browser's EventSource cannot send the actor header.

export interface ServerEvent {
  event: string;
  data: string;
  id: string | null;
}

/** Turns text chunks, split anywhere, into server-sent events. */
export function createSseParser(emit: (event: ServerEvent) => void) {
  let buffer = "";
  let event = "";
  let data: string[] = [];
  let id: string | null = null;

  const line = (text: string) => {
    if (text === "") {
      if (data.length) emit({ event: event || "message", data: data.join("\n"), id });
      event = "";
      data = [];
      id = null;
      return;
    }
    if (text.startsWith(":")) return;
    const colon = text.indexOf(":");
    const field = colon < 0 ? text : text.slice(0, colon);
    let value = colon < 0 ? "" : text.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") event = value;
    else if (field === "data") data.push(value);
    else if (field === "id") id = value;
  };

  return (chunk: string) => {
    buffer += chunk;
    for (;;) {
      const end = buffer.search(/\r\n|\r|\n/);
      if (end < 0) return;
      // A lone carriage return at the end may be the first half of "\r\n".
      if (buffer[end] === "\r" && end === buffer.length - 1) return;
      const width = buffer.startsWith("\r\n", end) ? 2 : 1;
      line(buffer.slice(0, end));
      buffer = buffer.slice(end + width);
    }
  };
}

export type StreamStatus = "connecting" | "live" | "disconnected" | "ended" | "refused";

export interface FollowOptions<Row extends { n: number }> {
  url: (after: number) => string;
  headers: Record<string, string>;
  signal: AbortSignal;
  after?: number;
  onRow: (row: Row) => void;
  onRun: (run: { busy: boolean; last: number }) => void;
  onStatus: (status: StreamStatus) => void;
  fetcher?: typeof fetch;
  wait?: (ms: number, signal: AbortSignal) => Promise<void>;
}

const pause = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => {
      clearTimeout(timer);
      resolve();
    });
  });

/** Follows the stream until aborted: reconnects from the last row seen and drops repeats. */
export async function followStream<Row extends { n: number }>(options: FollowOptions<Row>): Promise<void> {
  const { signal, onRow, onRun, onStatus } = options;
  const get = options.fetcher ?? fetch;
  const wait = options.wait ?? pause;
  let last = options.after ?? 0;
  let delay = 500;
  while (!signal.aborted) {
    onStatus("connecting");
    try {
      const response = await get(options.url(last), {
        headers: { ...options.headers, Accept: "text/event-stream" },
        signal,
        cache: "no-store",
      });
      if (response.status >= 400 && response.status < 500) {
        onStatus("refused");
        return;
      }
      if (!response.ok || !response.body) throw new Error(`stream failed: ${response.status}`);
      onStatus("live");
      const parse = createSseParser((message) => {
        if (signal.aborted) return;
        if (message.event === "trace") {
          const row = JSON.parse(message.data) as Row;
          if (row.n <= last) return;
          last = row.n;
          delay = 500;
          onRow(row);
        } else if (message.event === "run") {
          onRun(JSON.parse(message.data) as { busy: boolean; last: number });
        }
      });
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        parse(decoder.decode(value, { stream: true }));
      }
    } catch {
      // Reported below; the loop tries again.
    }
    if (signal.aborted) break;
    onStatus("disconnected");
    await wait(delay, signal);
    delay = Math.min(delay * 2, 10_000);
  }
  onStatus("ended");
}
