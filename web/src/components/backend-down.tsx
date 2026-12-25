"use client";

import { Check, Copy, Unplug } from "lucide-react";
import { useState } from "react";
import { useApp } from "@/lib/app";
import { Button } from "./ui/button";

export const START_COMMAND = "uv run vaidh api --port 8765";

/** Live mode with nothing to talk to: say so, and give the command that fixes it. */
export function BackendDown({ onRetry }: { onRetry?: () => void }) {
  const app = useApp();
  const [copied, setCopied] = useState<"yes" | "no" | null>(null);

  async function copy() {
    try {
      await navigator.clipboard.writeText(START_COMMAND);
      setCopied("yes");
    } catch {
      setCopied("no");
    }
  }

  return (
    <div role="alert" data-testid="backend-down" className="mx-auto max-w-xl space-y-3 px-4 py-8">
      <h2 className="flex items-center gap-2 text-base font-semibold">
        <Unplug aria-hidden className="size-4 text-bad" />
        The backend is not running
      </h2>
      <p>Live mode needs it. Run this in the project folder, then open http://127.0.0.1:8765 and try again.</p>
      <div className="flex items-center gap-2 border bg-surface px-3 py-2">
        <code className="min-w-0 flex-1 font-mono break-all select-all">{START_COMMAND}</code>
        <Button variant="outline" size="sm" onClick={copy}>
          {copied === "yes" ? <Check /> : <Copy />} {copied === "yes" ? "Copied" : "Copy"}
        </Button>
      </div>
      {copied === "no" && <p className="text-warn">Copying is blocked here. Select the command and copy it.</p>}
      <div className="flex gap-2">
        {onRetry && (
          <Button size="sm" onClick={onRetry}>
            Try again
          </Button>
        )}
        <Button size="sm" variant="outline" onClick={() => app.setMode("recorded")}>
          Use the recorded run
        </Button>
      </div>
    </div>
  );
}
