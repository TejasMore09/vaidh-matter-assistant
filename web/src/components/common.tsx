import {
  AlertTriangle,
  CheckCircle2,
  CircleDashed,
  CircleDot,
  Info,
  Loader2,
  Unplug,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import type { ReactNode } from "react";
import { ApiError } from "@/lib/data/source";
import { cn } from "@/lib/utils";
import { Button } from "./ui/button";

export type Tone = "ok" | "warn" | "bad" | "info" | "muted";

const TONE: Record<Tone, string> = {
  ok: "text-ok bg-ok-soft",
  warn: "text-warn bg-warn-soft",
  bad: "text-bad bg-bad-soft",
  info: "text-info bg-info-soft",
  muted: "text-muted-foreground bg-muted",
};

const ICON: Record<Tone, LucideIcon> = {
  ok: CheckCircle2,
  warn: AlertTriangle,
  bad: XCircle,
  info: CircleDot,
  muted: CircleDashed,
};

/** A status is always a word with an icon, never colour alone. */
export function Tag({
  tone,
  icon,
  children,
  className,
}: {
  tone: Tone;
  icon?: LucideIcon;
  children: ReactNode;
  className?: string;
}) {
  const Icon = icon ?? ICON[tone];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-sm px-1.5 py-0.5 text-xs font-medium whitespace-nowrap",
        TONE[tone],
        className,
      )}
    >
      <Icon aria-hidden className="size-3.5 shrink-0" />
      {children}
    </span>
  );
}

export function Heading({ children, aside, as: As = "h2" }: { children: ReactNode; aside?: ReactNode; as?: "h2" | "h3" }) {
  return (
    <div className="flex min-h-9 items-center justify-between gap-3 border-b px-4 py-1.5">
      <As className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">{children}</As>
      {aside}
    </div>
  );
}

export function Empty({ title, children, className }: { title: string; children?: ReactNode; className?: string }) {
  return (
    <div className={cn("px-4 py-8 text-center", className)}>
      <p className="font-medium">{title}</p>
      {children && <div className="mx-auto mt-1 max-w-md text-muted-foreground">{children}</div>}
    </div>
  );
}

export function Loading({ what = "Loading" }: { what?: string }) {
  return (
    <p role="status" className="flex items-center gap-2 px-4 py-6 text-muted-foreground">
      <Loader2 aria-hidden className="size-4 animate-spin motion-reduce:animate-none" />
      {what}
    </p>
  );
}

export function Note({ tone, icon, children }: { tone: Tone; icon?: LucideIcon; children: ReactNode }) {
  const Icon = icon ?? (tone === "info" || tone === "muted" ? Info : ICON[tone]);
  return (
    <div className={cn("flex items-start gap-2 rounded-sm px-3 py-2", TONE[tone])}>
      <Icon aria-hidden className="mt-0.5 size-4 shrink-0" />
      <div className="min-w-0">{children}</div>
    </div>
  );
}

export function Problem({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  const status = error instanceof ApiError ? error.status : null;
  const [title, detail] =
    status === 404
      ? ["Not available", "No such record is available to you."]
      : status === 403
        ? ["Not part of this run", "Choose another person or another run."]
        : status === 0
          ? ["Disconnected", "The API cannot be reached. Start it, or switch to the recorded run."]
          : ["Something went wrong", error.message];
  return (
    <div role="alert" className="m-4 flex items-start gap-3 border-l-2 border-bad px-3 py-2">
      {status === 0 ? (
        <Unplug aria-hidden className="mt-0.5 size-4 text-bad" />
      ) : (
        <AlertTriangle aria-hidden className="mt-0.5 size-4 text-bad" />
      )}
      <div>
        <p className="font-medium">{title}</p>
        <p className="text-muted-foreground">{detail}</p>
        {onRetry && (
          <Button variant="outline" size="sm" className="mt-2" onClick={onRetry}>
            Try again
          </Button>
        )}
      </div>
    </div>
  );
}
