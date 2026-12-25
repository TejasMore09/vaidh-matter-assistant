import type { Source } from "@/lib/citations";
import { cn } from "@/lib/utils";

/** A numbered citation. */
export function Cite({ source, open, onOpen }: { source: Source; open: boolean; onOpen: (n: number) => void }) {
  return (
    <button
      type="button"
      onClick={() => onOpen(source.n)}
      aria-label={`Source ${source.n}: ${source.title}`}
      aria-pressed={open}
      className={cn(
        "mx-0.5 inline-flex h-5 min-w-5 items-center justify-center rounded-sm border px-1 align-text-top text-[11px] font-semibold",
        open ? "border-primary bg-primary text-primary-foreground" : "text-primary hover:bg-info-soft",
      )}
    >
      {source.n}
    </button>
  );
}
