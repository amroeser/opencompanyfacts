/* Valuation football field. One series (chart-1 ranges with a mid tick), the chosen value range as a neutral
   band and the share price as a dashed neutral reference line with a direct label. Values in tooltips (hover and
   keyboard focus) and in a "Show data" table. Colours: validated chart tokens only (dataviz skill). */
import { useRef, useState } from "react";

import { ChartFigure } from "#/components/of/analysis-charts";
import type { FFRange } from "#/lib/valuation-api";
import { useT } from "#/lib/i18n";

function ticks(lo: number, hi: number, n = 5): number[] {
	const span = hi - lo || Math.abs(hi) || 1;
	const s0 = span / n;
	const mag = 10 ** Math.floor(Math.log10(s0));
	const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= s0) ?? s0;
	const out: number[] = [];
	for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(Math.abs(v) < step * 1e-9 ? 0 : v);
	return out;
}

export function ValuationFootball({
	ranges,
	chosen,
	price,
	fmt,
	tickFmt,
	unitLabel,
}: {
	ranges: FFRange[];
	chosen: { low: number; high: number } | null;
	price: number | null;
	fmt: (v: number) => string;
	tickFmt?: (v: number) => string;
	unitLabel: string;
}) {
	const tx = useT();
	const box = useRef<HTMLDivElement>(null);
	const [tip, setTip] = useState<{ x: number; y: number; lines: string[] } | null>(null);
	if (ranges.length === 0) return <p className="text-sm text-muted-foreground">{tx("No method produced a value yet.", "Noch keine Methode hat einen Wert ergeben.")}</p>;
	const vals = ranges.flatMap((r) => [r.low, r.high]).concat(chosen ? [chosen.low, chosen.high] : []).concat(price !== null ? [price] : []);
	const lo = Math.min(...vals);
	const hi = Math.max(...vals);
	const pad = (hi - lo) * 0.06 || Math.abs(hi) * 0.1 || 1;
	const tk = ticks(lo - pad, hi + pad);
	const d0 = Math.min(lo - pad, tk[0]);
	const d1 = Math.max(hi + pad, tk.at(-1) ?? hi);
	const pos = (v: number) => `${((v - d0) / (d1 - d0)) * 100}%`;
	const show = (e: React.SyntheticEvent<HTMLElement>, lines: string[]) => {
		const b = box.current?.getBoundingClientRect();
		const r = e.currentTarget.getBoundingClientRect();
		if (b) setTip({ x: r.left + r.width / 2 - b.left, y: r.top - b.top, lines });
	};
	const legend = [
		{ label: tx("Value range", "Wertspanne"), swatch: "var(--of-chart-1)" },
		...(chosen ? [{ label: tx("Chosen range", "Gewählte Spanne"), swatch: "var(--muted-foreground)", kind: "band" as const }] : []),
		...(price !== null ? [{ label: tx("Share price", "Aktienkurs"), swatch: "var(--foreground)", kind: "tick" as const }] : []),
	];
	return (
		<ChartFigure
			title={tx("Football field", "Football-Field")}
			caption={`${tx(`${unitLabel} by method. Bars show each method's range, the dark tick its base value.`, `${unitLabel} nach Methode. Die Balken zeigen die Spanne jeder Methode, der dunkle Strich ihren Basiswert.`)} ${chosen ? tx("The grey band is the chosen value range. ", "Das graue Band ist die gewählte Wertspanne. ") : ""}${price !== null ? tx("The dashed line is the latest share price.", "Die gestrichelte Linie ist der letzte Aktienkurs.") : ""}`}
			legend={legend}
			table={{ head: [tx("Method", "Methode"), tx("Low", "Niedrig"), tx("Base", "Basis"), tx("High", "Hoch"), tx("Basis", "Grundlage")], rows: ranges.map((r) => [r.method, fmt(r.low), fmt(r.mid), fmt(r.high), r.basis]) }}
		>
			{/* method labels in a fixed left column, right-aligned on their bar row; reference marks live only in the plot column */}
			<div ref={box} className="relative overflow-x-clip pt-6 [--lab:6.5rem] sm:[--lab:12rem]">
				<div aria-hidden="true" className="pointer-events-none absolute top-6 right-2 bottom-0 left-[calc(var(--lab)+0.75rem)]">
					{tk.map((t) => (
						<div key={`t${t}`} className="absolute top-0 bottom-6 w-px bg-border" style={{ left: pos(t) }}>
							<span className="absolute top-full mt-1 -translate-x-1/2 whitespace-nowrap font-mono text-[11px] text-muted-foreground">{(tickFmt ?? fmt)(t)}</span>
						</div>
					))}
					{chosen && (
						<div
							className="absolute top-0 bottom-6 bg-muted-foreground/15"
							style={{ left: pos(Math.min(chosen.low, chosen.high)), width: `max(2px, calc(${pos(Math.max(chosen.low, chosen.high))} - ${pos(Math.min(chosen.low, chosen.high))}))` }}
						/>
					)}
					{price !== null && (
						<div className="absolute -top-1 bottom-6 z-[1] border-l-2 border-dashed border-foreground" style={{ left: pos(price) }}>
							{/* in the right half the label flips to the left of the line so it never runs past the card */}
							<span className={`absolute -top-5 whitespace-nowrap text-xs text-foreground ${(price - d0) / (d1 - d0) > 0.5 ? "right-1" : "left-1"}`}>{tx("Price", "Kurs")} {fmt(price)}</span>
						</div>
					)}
				</div>
				<ul className="relative space-y-1 pb-8" aria-label={tx(`${unitLabel} ranges by method`, `${unitLabel}: Spannen nach Methode`)}>
					{ranges.map((r) => (
						<li key={r.method} className="grid min-h-7 grid-cols-[var(--lab)_1fr] items-center gap-x-3 pr-2">
							<div className="text-right text-sm leading-tight text-muted-foreground">{r.method}</div>
							<div className="relative h-3.5">
								<div
									tabIndex={0}
									role="img"
									aria-label={tx(`${r.method}: ${fmt(r.low)} to ${fmt(r.high)}, base ${fmt(r.mid)}`, `${r.method}: ${fmt(r.low)} bis ${fmt(r.high)}, Basis ${fmt(r.mid)}`)}
									onMouseEnter={(e) => show(e, [r.method, `${fmt(r.low)} – ${fmt(r.high)}`, tx(`base ${fmt(r.mid)}`, `Basis ${fmt(r.mid)}`)])}
									onFocus={(e) => show(e, [r.method, `${fmt(r.low)} – ${fmt(r.high)}`, tx(`base ${fmt(r.mid)}`, `Basis ${fmt(r.mid)}`)])}
									onPointerDown={(e) => show(e, [r.method, `${fmt(r.low)} – ${fmt(r.high)}`, tx(`base ${fmt(r.mid)}`, `Basis ${fmt(r.mid)}`)])}
									onMouseLeave={() => setTip(null)}
									onBlur={() => setTip(null)}
									className="absolute inset-y-0 rounded-[4px] outline-none focus-visible:ring-2 focus-visible:ring-ring"
									style={{ left: pos(r.low), width: `max(4px, calc(${pos(r.high)} - ${pos(r.low)}))`, background: "var(--of-chart-1)" }}
								/>
								{/* base value: a 2px ink tick, 4px taller than the bar */}
								<div aria-hidden="true" className="pointer-events-none absolute -inset-y-0.5 w-0.5 -translate-x-1/2 rounded-full bg-foreground" style={{ left: pos(r.mid) }} />
							</div>
						</li>
					))}
				</ul>
				{tip && (
					<div
						role="tooltip"
						className="pointer-events-none absolute z-10 max-w-64 -translate-x-1/2 -translate-y-[calc(100%+8px)] rounded-md border bg-popover px-2.5 py-1.5 text-xs shadow-pop"
						style={{ left: tip.x, top: tip.y }}
					>
						{tip.lines.map((l, i) => (
							<div key={l} className={i === 0 ? "font-medium" : "font-mono text-muted-foreground"}>
								{l}
							</div>
						))}
					</div>
				)}
			</div>
		</ChartFigure>
	);
}
