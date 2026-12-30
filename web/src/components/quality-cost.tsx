"use client";

import { axisFloor, dollars, percent, show, type Line } from "@/lib/experiments";

const WIDTH = 720;
const BAND = 48; // height of a quarter of the scale
const PAD = { left: 44, right: 16, top: 12, bottom: 36 };
const LINE = 14; // height of a label
const CHAR = 6.2; // width of a character at 11px, near enough to keep labels apart

/** Quality against estimated cost, one dot for each approach, its trials' range as a bar. */
export function QualityCost({ lines, metric }: { lines: Line[]; metric: string }) {
  const points = lines.filter((l) => l.share && l.quality && l.usd);
  if (points.length < 2) return null;
  const all = points.flatMap((p) => [p.quality!.low, p.quality!.high]);
  const same = all[0] ?? 0;
  if (all.every((share) => share === same)) {
    // Dots on one line above an empty scale would say no more than this sentence.
    const cost = points.map((p) => `${p.approach} ${dollars(p.usd!.mean)}`).join(", ");
    return (
      <p className="max-w-4xl px-4 py-2" data-testid="same-quality">
        Every approach reached {percent(same)}. Estimated cost per trial at the paid list price: {cost}.
      </p>
    );
  }
  const floor = axisFloor(all);
  const bands = Math.round((1 - floor) * 4);
  const HEIGHT = PAD.top + PAD.bottom + BAND * bands;
  // A round step, with room to the right of the dearest approach.
  const top = Math.max(...points.map((p) => p.usd!.mean)) * 1.1 || 1;
  const size = 10 ** Math.floor(Math.log10(top / 4));
  const step = size * [1, 2, 2.5, 5, 10].find((s) => s * size >= top / 4)!;
  const most = step * Math.ceil(top / step);
  const costs = Array.from({ length: Math.round(most / step) + 1 }, (_, i) => i * step);
  const x = (usd: number) => PAD.left + (usd / most) * (WIDTH - PAD.left - PAD.right);
  const y = (share: number) => PAD.top + (1 - share) * 4 * BAND;

  // Each label takes the nearest free place beside its dot: right or left, then a line lower or higher.
  // Dots and the labels placed before it are in the way.
  const placed: { from: number; to: number; y: number }[] = points.map((p) => ({
    from: x(p.usd!.mean) - 7,
    to: x(p.usd!.mean) + 7,
    y: y(p.quality!.mean),
  }));
  const marks = points
    .toSorted((a, b) => b.quality!.mean - a.quality!.mean || a.usd!.mean - b.usd!.mean)
    .map((p) => {
      const cx = x(p.usd!.mean);
      const cy = y(p.quality!.mean);
      const text = `${p.approach} · ${percent(p.quality!.mean)} · ${dollars(p.usd!.mean)}`;
      const width = text.length * CHAR;
      const at = (dy: number, left: boolean) => ({ from: left ? cx - 9 - width : cx + 9, y: cy + dy, left });
      const free = ({ from, y: ly }: { from: number; y: number }) =>
        from >= PAD.left &&
        from + width <= WIDTH &&
        ly >= LINE / 2 &&
        !placed.some((o) => from < o.to && from + width > o.from && Math.abs(o.y - ly) < LINE);
      const near = Array.from({ length: 12 }, (_, i) => (i % 2 ? 1 : -1) * Math.ceil(i / 2) * LINE);
      const spot = near.flatMap((dy) => [at(dy, false), at(dy, true)]).find(free) ?? at(6 * LINE, false);
      placed.push({ from: spot.from, to: spot.from + width, y: spot.y });
      return { p, cx, cy, text, left: spot.left, ly: spot.y };
    });
  const tall = Math.max(HEIGHT, ...marks.map((m) => m.ly + LINE));
  const ticks = Array.from({ length: bands + 1 }, (_, i) => floor + i / 4);

  return (
    <figure className="max-w-3xl px-4 py-2">
      <svg
        viewBox={`0 0 ${WIDTH} ${tall}`}
        className="w-full text-[11px]"
        role="img"
        aria-label={`${metric} against estimated cost: ${marks.map((m) => m.text).join("; ")}`}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={WIDTH - PAD.right} y1={y(t)} y2={y(t)} className="stroke-border" />
            <text x={PAD.left - 6} y={y(t) + 4} textAnchor="end" className="fill-muted-foreground">
              {percent(t)}
            </text>
          </g>
        ))}
        {costs.map((cost, i) => (
          <text
            key={cost}
            x={x(cost)}
            y={HEIGHT - 20}
            textAnchor={i === costs.length - 1 ? "end" : "middle"}
            className="fill-muted-foreground"
          >
            {dollars(cost)}
          </text>
        ))}
        <text x={(PAD.left + WIDTH - PAD.right) / 2} y={HEIGHT - 4} textAnchor="middle" className="fill-muted-foreground">
          Estimated cost per trial at the paid list price
        </text>
        {marks.map(({ p, cx, cy, text, left, ly }) => (
          <g key={p.approach}>
            <title>{`${p.approach}: ${show(p.quality, percent)} ${metric}, ${show(p.usd, dollars)}, ${p.trials} trial(s)`}</title>
            {p.quality!.high > p.quality!.low && (
              <line x1={cx} x2={cx} y1={y(p.quality!.high)} y2={y(p.quality!.low)} strokeWidth={2} className="stroke-primary" />
            )}
            {ly !== cy && <line x1={cx} x2={left ? cx - 9 : cx + 9} y1={cy} y2={ly} className="stroke-input" />}
            <circle cx={cx} cy={cy} r={5} strokeWidth={2} className="fill-primary stroke-surface" />
            <text x={left ? cx - 9 : cx + 9} y={ly + 4} textAnchor={left ? "end" : "start"} className="fill-foreground">
              {text}
            </text>
          </g>
        ))}
      </svg>
      <figcaption className="text-xs text-muted-foreground">
        Higher is better; further left costs less. A vertical bar is the range over trials.
        {floor > 0 && ` The scale starts at ${percent(floor)}.`}
      </figcaption>
    </figure>
  );
}
