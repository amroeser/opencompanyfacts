/* Analysis charts: hand-built SVG on our chart tokens (chart-1 = emphasis, chart-2 = context, chart-neg = negative).
   Rules (dataviz skill): one y-axis per chart, thin marks, legend for >= 2 series, values in tooltips + an accessible data
   table under every chart. Marks do not tween: these are figures read against an axis, and a glide that moves the bars
   but not their labels, connectors and ticks says nothing true in between. One tab stop per chart; the arrow keys read
   the marks. */

import type * as React from "react";
import { useId, useRef, useState } from "react";

import { fixed } from "#/lib/format";
import { useT } from "#/lib/i18n";
import { cn } from "#/lib/utils";
import { useChartWidth } from "#/lib/use-chart-width";
import { PaletteStyle } from "./multi-line-chart";

// ───────────────────────── shared ─────────────────────────

type Tip = { x: number; y: number; lines: string[] } | null;

function useTip() {
	const ref = useRef<HTMLDivElement>(null);
	const [tip, setTip] = useState<Tip>(null);
	const at = (target: Element, lines: string[]) => {
		const box = ref.current?.getBoundingClientRect();
		const r = target.getBoundingClientRect();
		if (!box) return;
		setTip({ x: r.left + r.width / 2 - box.left, y: r.top - box.top, lines });
	};
	// one tab stop per chart: the chart itself takes focus and the arrow keys move between its marks (roving reading);
	// marks only carry their text, and answer the mouse and a tap
	const [said, setSaid] = useState("");
	const active = useRef(-1);
	const bind = (lines: string[]) => ({
		"data-tip": lines.join("\n"),
		onMouseEnter: (e: React.MouseEvent) => at(e.currentTarget, lines),
		onPointerDown: (e: React.PointerEvent) => at(e.currentTarget, lines),
		onMouseLeave: () => setTip(null),
	});
	const keys = {
		tabIndex: 0,
		onKeyDown: (e: React.KeyboardEvent<Element>) => {
			// marks in reading order: left to right, then top to bottom
			const list = [...e.currentTarget.querySelectorAll<HTMLElement | SVGElement>("[data-tip]")]
				.map((el) => ({ el, r: el.getBoundingClientRect() }))
				.sort((a, b) => a.r.left + a.r.width / 2 - (b.r.left + b.r.width / 2) || a.r.top - b.r.top)
				.map((x) => x.el);
			if (!list.length) return;
			const last = list.length - 1;
			const cur = active.current;
			let i: number;
			if (e.key === "ArrowRight" || e.key === "ArrowDown") i = cur < 0 ? 0 : Math.min(last, cur + 1);
			else if (e.key === "ArrowLeft" || e.key === "ArrowUp") i = cur < 0 ? last : Math.max(0, cur - 1);
			else if (e.key === "Home") i = 0;
			else if (e.key === "End") i = last;
			else if (e.key === "Escape") {
				active.current = -1;
				setTip(null);
				setSaid("");
				return;
			} else return;
			e.preventDefault();
			active.current = i;
			const lines = (list[i].dataset.tip ?? "").split("\n");
			at(list[i], lines);
			setSaid(lines.join(": "));
		},
		onBlur: () => {
			active.current = -1;
			setTip(null);
		},
		"aria-keyshortcuts": "ArrowLeft ArrowRight Home End",
	};
	const node = (
		<>
		<p className="sr-only" aria-live="polite" aria-atomic="true">{said}</p>
		{tip && (
		<div
			role="tooltip"
			className="pointer-events-none absolute z-10 max-w-64 -translate-x-1/2 -translate-y-[calc(100%+8px)] rounded-md border bg-popover px-2.5 py-1.5 text-xs shadow-pop"
			style={{ left: tip.x, top: tip.y }}
		>
			{tip.lines.map((l, i) => (
				<div
					key={l}
					className={
						i === 0 ? "font-medium" : "font-mono text-muted-foreground"
					}
				>
					{l}
				</div>
			))}
		</div>
		)}
		</>
	);
	return { ref, bind, keys, node };
}

export function ChartFigure({
	title,
	caption,
	legend,
	table,
	children,
	className,
}: {
	title: string;
	caption: string;
	legend?: {
		label: string;
		swatch: string;
		kind?: "bar" | "line" | "band" | "tick";
	}[];
	table: { head: string[]; rows: (string | number)[][] };
	children: React.ReactNode;
	className?: string;
}) {
	const t = useT();
	const id = useId();
	return (
		<figure className={cn("min-w-0", className)} aria-labelledby={`${id}-t`}>
			<div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
				<h3 id={`${id}-t`} className="text-base font-semibold tracking-tight">
					{title}
				</h3>
				{legend && legend.length > 0 && (
					<ul
						className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground"
						aria-label={t("Legend", "Legende")}
					>
						{legend.map((l) => (
							<li key={l.label} className="inline-flex items-center gap-1.5">
								<span
									aria-hidden="true"
									className={cn(
										"inline-block",
										l.kind === "line"
											? "h-0.5 w-4"
											: l.kind === "tick"
												? "h-3 w-0.5"
												: "size-2.5 rounded-[3px]",
									)}
									style={{
										background: l.swatch,
										opacity: l.kind === "band" ? 0.35 : 1,
									}}
								/>
								{l.label}
							</li>
						))}
					</ul>
				)}
			</div>
			<div className="mt-3">{children}</div>
			<figcaption className="mt-2 text-sm text-muted-foreground">
				{caption}
			</figcaption>
			<details className="mt-2 text-sm">
				<summary className="inline-flex min-h-6 cursor-pointer items-center text-link hover:underline">
					{t("Show data", "Daten anzeigen")}
				</summary>
				<div className="mt-2 overflow-x-auto">
					<table className="w-full text-sm">
						<caption className="sr-only">{title}: {t("data", "Daten")}</caption>
						<thead>
							<tr>
								{table.head.map((h) => (
									<th
										key={h}
										scope="col"
										className="border-b px-2 py-1.5 text-left font-medium text-muted-foreground"
									>
										{h}
									</th>
								))}
							</tr>
						</thead>
						<tbody>
							{table.rows.map((r) => (
								<tr key={String(r[0])} className="border-b last:border-0">
									{r.map((c, i) =>
										i === 0 ? (
											<th
												key={`${r[0]}-h`}
												scope="row"
												className="px-2 py-1.5 text-left font-normal"
											>
												{c}
											</th>
										) : (
											// biome-ignore lint/suspicious/noArrayIndexKey: fixed column order
											<td key={i} className="px-2 py-1.5 text-right font-mono">
												{c}
											</td>
										),
									)}
								</tr>
							))}
						</tbody>
					</table>
				</div>
			</details>
		</figure>
	);
}

const lin = (d0: number, d1: number, r0: number, r1: number) => (v: number) =>
	d1 === d0 ? (r0 + r1) / 2 : r0 + ((v - d0) / (d1 - d0)) * (r1 - r0);

function niceTicks(lo: number, hi: number, n = 4): number[] {
	const span = hi - lo || Math.abs(hi) || 1;
	const step0 = span / n;
	const mag = 10 ** Math.floor(Math.log10(step0));
	const step =
		[1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0) ?? step0;
	const out: number[] = [];
	for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step)
		out.push(Math.abs(v) < step * 1e-9 ? 0 : v);
	return out;
}

const C = {
	emph: "var(--of-chart-1)",
	ctx: "var(--of-chart-2)",
	neg: "var(--of-chart-neg)",
	ink: "var(--foreground)",
	grid: "var(--border)",
	muted: "var(--muted-foreground)",
};

function YAxis({
	ticks,
	y,
	x0,
	x1,
	fmt,
}: {
	ticks: number[];
	y: (v: number) => number;
	x0: number;
	x1: number;
	fmt: (v: number) => string;
}) {
	return (
		<g aria-hidden="true">
			{ticks.map((t) => (
				<g key={t}>
					<line
						x1={x0}
						x2={x1}
						y1={y(t)}
						y2={y(t)}
						stroke={C.grid}
						strokeWidth={t === 0 ? 1.25 : 1}
					/>
					<text
						x={x0 - 6}
						y={y(t)}
						dy="0.32em"
						textAnchor="end"
						className="fill-muted-foreground font-mono text-[11px]"
					>
						{fmt(t)}
					</text>
				</g>
			))}
		</g>
	);
}

// ───────────────────────── 1. DCF bridge (waterfall) ─────────────────────────

export function BridgeChart({
	steps,
	fmt,
	axisFmt,
	caption,
}: {
	steps: { label: string; value: number; kind: "add" | "subtract" | "total" }[];
	fmt: (v: number) => string;
	axisFmt?: (v: number) => string;
	caption: string;
}) {
	const t = useT();
	const { ref, bind, keys, node } = useTip();
	const [wref, W] = useChartWidth(640, 280);
	const H = 300,
		L = 72,
		R = 12,
		T = 28,
		B = 48;
	let run = 0;
	const bars = steps.map((s) => {
		let y0: number, y1: number;
		if (s.kind === "total") {
			y0 = 0;
			y1 = s.value;
			run = s.value;
		} else {
			y0 = run;
			y1 = run + s.value;
			run = y1;
		}
		return { ...s, y0, y1 };
	});
	const lo = Math.min(0, ...bars.flatMap((b) => [b.y0, b.y1])),
		hi = Math.max(0, ...bars.flatMap((b) => [b.y0, b.y1]));
	const ticks = niceTicks(lo, hi);
	const y = lin(
		Math.min(lo, ticks[0] ?? lo),
		Math.max(hi, ticks.at(-1) ?? hi),
		H - B,
		T,
	);
	const band = (W - L - R) / bars.length;
	const bw = Math.min(64, band * 0.62);
	const fill = (k: string, v: number) =>
		k === "total" ? C.ctx : v < 0 ? C.neg : C.emph;
	// narrow bands (phones): value labels only on the subtotals and the largest step, so neighbours never run together
	const largest = bars.reduce(
		(b, x, i) => (x.kind !== "total" && (b < 0 || Math.abs(x.value) > Math.abs(bars[b].value)) ? i : b),
		-1,
	);
	const labelled = (i: number) => band >= 72 || bars[i].kind === "total" || i === largest;
	const minus = (s: string) => s.replace(/^-/, "\u2212");
	return (
		<ChartFigure
			title={t("From cash flows to equity value", "Vom Cashflow zum Eigenkapitalwert")}
			caption={caption}
			legend={[
				{ label: t("Adds value", "Erhöht den Wert"), swatch: C.emph },
				{ label: t("Reduces value", "Mindert den Wert"), swatch: C.neg },
				{ label: t("Subtotal", "Zwischensumme"), swatch: C.ctx },
			]}
			table={{
				head: [t("Step", "Schritt"), t("Amount", "Betrag")],
				rows: bars.map((b) => [b.label, fmt(b.value)]),
			}}
		>
			<div ref={wref}>
				<div ref={ref} className="relative">
					<svg
						width={W}
						height={H}
						viewBox={`0 0 ${W} ${H}`}
						className="block rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
						{...keys}
						role="img"
						aria-label={`${t("Waterfall", "Wasserfall")}: ${bars.map((b) => `${b.label} ${fmt(b.value)}`).join(", ")}`}
					>
						<YAxis ticks={ticks} y={y} x0={L} x1={W - R} fmt={axisFmt ?? fmt} />
						{bars.map((b, i) => {
							const cx = L + band * i + band / 2;
							const top = y(Math.max(b.y0, b.y1)),
								h = Math.max(2, Math.abs(y(b.y0) - y(b.y1)));
							const next = bars[i + 1];
							return (
								<g key={b.label}>
									{next && next.kind !== "total" && (
										<line
											x1={cx + bw / 2}
											x2={L + band * (i + 1) + band / 2 - bw / 2}
											y1={y(b.y1)}
											y2={y(b.y1)}
											stroke={C.muted}
											strokeWidth={1}
											aria-hidden="true"
										/>
									)}
									<rect
										{...bind([b.label, fmt(b.value)])}
										role="graphics-symbol"
										aria-label={`${b.label}: ${fmt(b.value)}`}
										x={cx - bw / 2}
										y={top}
										width={bw}
										height={h}
										rx={3}
										fill={fill(b.kind, b.value)}
										
									/>
									{labelled(i) && (
									<text
										x={cx}
										y={top - 6}
										textAnchor="middle"
										className={cn(
											"fill-foreground font-mono",
											"text-[11px]",
										)}
										aria-hidden="true"
									>
										{minus(band < 110 ? (axisFmt ?? fmt)(b.value) : fmt(b.value))}
									</text>
									)}
									<foreignObject
										x={cx - band / 2}
										y={H - B + 6}
										width={band}
										height={B - 6}
										aria-hidden="true"
									>
										<div className="text-center text-[11px] leading-tight text-muted-foreground">
											{b.label}
										</div>
									</foreignObject>
								</g>
							);
						})}
					</svg>
					{node}
				</div>
			</div>
		</ChartFigure>
	);
}

// ───────────────────────── 2. FCFF history + forecast with scenario band ─────────────────────────

export function FcffChart({
	history,
	forecast,
	bear,
	bull,
	fmt,
	scenarioLabel,
}: {
	history: { year: number; fcff: number }[];
	forecast: { year: number; fcff: number }[];
	bear?: number[];
	bull?: number[];
	fmt: (v: number) => string;
	scenarioLabel: string;
}) {
	const t = useT();
	const { ref, bind, keys, node } = useTip();
	const [wref, W] = useChartWidth(640, 280);
	const H = 280,
		L = 64,
		R = 16,
		T = 18,
		B = 28;
	const years = [...history.map((h) => h.year), ...forecast.map((f) => f.year)];
	const hasBand =
		!!bear &&
		!!bull &&
		bear.length === forecast.length &&
		bull.length === forecast.length;
	const vals = [
		...history.map((h) => h.fcff),
		...forecast.map((f) => f.fcff),
		...(hasBand ? [...(bear ?? []), ...(bull ?? [])] : []),
	];
	const lo0 = Math.min(0, ...vals),
		hi0 = Math.max(0, ...vals);
	const ticks = niceTicks(lo0, hi0);
	const y = lin(
		Math.min(lo0, ticks[0] ?? lo0),
		Math.max(hi0, ticks.at(-1) ?? hi0),
		H - B,
		T,
	);
	const x = lin(years[0] ?? 0, years.at(-1) ?? 1, L + 8, W - R - 8);
	const path = (pts: [number, number][]) =>
		pts
			.map(
				([a, b], i) => `${i ? "L" : "M"}${x(a).toFixed(1)},${y(b).toFixed(1)}`,
			)
			.join(" ");
	const lastH = history.at(-1);
	const fPts: [number, number][] = [
		...(lastH ? [[lastH.year, lastH.fcff] as [number, number]] : []),
		...forecast.map((f) => [f.year, f.fcff] as [number, number]),
	];
	let bandD = "";
	if (hasBand && bear && bull) {
		const upper = forecast.map(
			(f, i) => [f.year, Math.max(bear[i], bull[i])] as [number, number],
		);
		const lower = forecast
			.map((f, i) => [f.year, Math.min(bear[i], bull[i])] as [number, number])
			.reverse();
		const start = lastH ? [[lastH.year, lastH.fcff] as [number, number]] : [];
		bandD = `${path([...start, ...upper])} ${lower.map(([a, b]) => `L${x(a).toFixed(1)},${y(b).toFixed(1)}`).join(" ")} Z`;
	}
	const divX = lastH
		? x(lastH.year) +
			(forecast[0] ? (x(forecast[0].year) - x(lastH.year)) / 2 : 0)
		: null;
	const colW = years.length > 1 ? x(years[1]) - x(years[0]) : 40;
	const rows = years.map((yr) => {
		const h = history.find((p) => p.year === yr),
			fi = forecast.findIndex((p) => p.year === yr);
		return {
			yr,
			h: h?.fcff,
			f: fi >= 0 ? forecast[fi].fcff : undefined,
			bear: fi >= 0 ? bear?.[fi] : undefined,
			bull: fi >= 0 ? bull?.[fi] : undefined,
		};
	});
	return (
		<ChartFigure
			title={t("Free cash flow to the firm", "Free Cashflow des Unternehmens (FCFF)")}
			caption={t(`Reported history and the ${scenarioLabel} forecast. The shaded band spans the bear and bull scenarios; values in full currency units.`, `Berichtete Historie und Prognose (${scenarioLabel}). Das schattierte Band reicht vom Bear- bis zum Bull-Szenario; Werte in vollen Währungseinheiten.`)}
			legend={[
				{ label: t("History", "Historie"), swatch: C.ctx, kind: "line" },
				{ label: t(`Forecast (${scenarioLabel})`, `Prognose (${scenarioLabel})`), swatch: C.emph, kind: "line" },
				...(hasBand
					? [
							{
								label: t("Bear to bull range", "Spanne Bear bis Bull"),
								swatch: C.emph,
								kind: "band" as const,
							},
						]
					: []),
			]}
			table={{
				head: [t("Year", "Jahr"), t("History", "Historie"), t("Forecast", "Prognose"), "Bear", "Bull"],
				rows: rows.map((r) => [
					r.yr,
					r.h !== undefined ? fmt(r.h) : "",
					r.f !== undefined ? fmt(r.f) : "",
					r.bear !== undefined ? fmt(r.bear) : "",
					r.bull !== undefined ? fmt(r.bull) : "",
				]),
			}}
		>
			<div ref={wref}>
				<div ref={ref} className="relative">
					<svg
						width={W}
						height={H}
						viewBox={`0 0 ${W} ${H}`}
						className="block rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
						{...keys}
						role="img"
						aria-label={t(`FCFF from ${years[0]} to ${years.at(-1)}`, `FCFF von ${years[0]} bis ${years.at(-1)}`)}
					>
						<YAxis ticks={ticks} y={y} x0={L} x1={W - R} fmt={fmt} />
						{bandD && (
							<path
								d={bandD}
								fill={C.emph}
								opacity={0.16}
								aria-hidden="true"
							/>
						)}
						{divX !== null && (
							<g aria-hidden="true">
								<line
									x1={divX}
									x2={divX}
									y1={T - 6}
									y2={H - B}
									stroke={C.muted}
									strokeWidth={1}
								/>
								<text
									x={divX + 6}
									y={T}
									className="fill-muted-foreground text-[11px]"
								>
									{t("Forecast", "Prognose")}
								</text>
								<text
									x={divX - 6}
									y={T}
									textAnchor="end"
									className="fill-muted-foreground text-[11px]"
								>
									{t("Reported", "Berichtet")}
								</text>
							</g>
						)}
						{history.length > 1 && (
							<path
								d={path(history.map((h) => [h.year, h.fcff]))}
								fill="none"
								stroke={C.ctx}
								strokeWidth={2}
								aria-hidden="true"
							/>
						)}
						{fPts.length > 1 && (
							<path
								d={path(fPts)}
								fill="none"
								stroke={C.emph}
								strokeWidth={2}
								aria-hidden="true"
							/>
						)}
						{history.map((h) => (
							<circle
								key={`h${h.year}`}
								cx={x(h.year)}
								cy={y(h.fcff)}
								r={4}
								fill={C.ctx}
								stroke="var(--card)"
								strokeWidth={2}
								aria-hidden="true"
							/>
						))}
						{forecast.map((f) => (
							<circle
								key={`f${f.year}`}
								cx={x(f.year)}
								cy={y(f.fcff)}
								r={4}
								fill={C.emph}
								stroke="var(--card)"
								strokeWidth={2}
								aria-hidden="true"
							/>
						))}
						{/* a year label needs ~34px: thinned, counted from the last reported year so it stays labelled beside the divider */}
						{years.filter((_yr, i) => {
							const k = Math.max(1, Math.ceil(34 / colW));
							const anchor = lastH ? years.indexOf(lastH.year) : years.length - 1;
							return Math.abs(i - anchor) % k === 0;
						}).map((yr) => (
							<text
								key={`x${yr}`}
								x={x(yr)}
								y={H - 8}
								textAnchor="middle"
								className="fill-muted-foreground font-mono text-[11px]"
								aria-hidden="true"
							>
								{yr}
							</text>
						))}
						{rows.map((r) => {
							const lines = [
								String(r.yr),
								...(r.h !== undefined ? [t(`reported ${fmt(r.h)}`, `berichtet ${fmt(r.h)}`)] : []),
								...(r.f !== undefined ? [t(`forecast ${fmt(r.f)}`, `Prognose ${fmt(r.f)}`)] : []),
								...(r.bear !== undefined && r.bull !== undefined
									? [
											t(`range ${fmt(Math.min(r.bear, r.bull))} to ${fmt(Math.max(r.bear, r.bull))}`, `Spanne ${fmt(Math.min(r.bear, r.bull))} bis ${fmt(Math.max(r.bear, r.bull))}`),
										]
									: []),
							];
							return (
								<rect
									key={`hit${r.yr}`}
									{...bind(lines)}
									role="graphics-symbol"
									aria-label={lines.join(", ")}
									x={x(r.yr) - colW / 2}
									y={T}
									width={colW}
									height={H - B - T}
									fill="transparent"
									className="outline-none focus-visible:fill-[color-mix(in_oklab,var(--ring)_12%,transparent)]"
								/>
							);
						})}
					</svg>
					{node}
				</div>
			</div>
		</ChartFigure>
	);
}

/* Diverging pair for the heat map: a cool pole (categorical blue, --mc-0) above the base, a warm pole (chart-neg red)
   below it, the card surface as the neutral midpoint. Validated with the dataviz validator in light and dark. */
const HEAT_HI = "var(--mc-0)";
const HEAT_LO = "var(--of-chart-neg)";

// ───────────────────────── 3. Sensitivity heat map (diverging, centred on base) ─────────────────────────

export function SensitivityHeatmap({
	wacc,
	growth,
	values,
	base,
	baseValue,
	fmt,
	metricLabel,
}: {
	wacc: number[];
	growth: number[];
	values: (number | null)[][];
	base: { wacc: number; terminal_growth: number };
	baseValue: number | null;
	fmt: (v: number) => string;
	metricLabel: string;
}) {
	const t = useT();
	const flat = values.flat().filter((v): v is number => v !== null);
	const dev = Math.max(
		1e-9,
		...flat.map((v) => Math.abs(v - (baseValue ?? 0))),
	);
	const bg = (v: number | null) => {
		if (v === null || baseValue === null) return undefined;
		const z = (v - baseValue) / dev;
		const p = Math.round(Math.min(1, Math.abs(z)) * 42);
		return `color-mix(in oklab, ${z >= 0 ? HEAT_HI : HEAT_LO} ${p}%, var(--card))`;
	};
	const isBase = (w: number, g: number) =>
		Math.abs(w - base.wacc) < 1e-6 && Math.abs(g - base.terminal_growth) < 1e-6;
	const pctS = (v: number) => `${fixed(v * 100, 1)}%`;
	return (
		<figure className="mc-pal min-w-0">
			<PaletteStyle />
			<div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
				<h3 className="text-base font-semibold tracking-tight">
					{t("Sensitivity:", "Sensitivität:")} {metricLabel}
				</h3>
				<div
					className="flex items-center gap-2 text-xs text-muted-foreground"
					aria-hidden="true"
				>
					<span>{t("lower", "niedriger")}</span>
					<span
						className="h-2.5 w-24 rounded-sm"
						style={{
							background:
								`linear-gradient(90deg, color-mix(in oklab, ${HEAT_LO} 42%, var(--card)), var(--card), color-mix(in oklab, ${HEAT_HI} 42%, var(--card)))`,
						}}
					/>
					<span>{t("higher than base", "höher als Basis")}</span>
				</div>
			</div>
			<div className="mt-3 overflow-x-auto">
				<table className="w-full border-separate border-spacing-0.5 text-sm">
					<caption className="sr-only">
						{t(`${metricLabel} for each combination of WACC (rows) and terminal growth (columns); the base case is marked.`, `${metricLabel} für jede Kombination aus WACC (Zeilen) und ewigem Wachstum (Spalten); der Basisfall ist markiert.`)}
					</caption>
					<thead>
						<tr>
							<th
								scope="col"
								className="px-2 py-1.5 text-left text-xs font-medium text-muted-foreground"
							>
								WACC \ g
							</th>
							{growth.map((g) => (
								<th
									key={g}
									scope="col"
									className="px-2 py-1.5 text-right font-mono text-xs font-medium text-muted-foreground"
								>
									{pctS(g)}
								</th>
							))}
						</tr>
					</thead>
					<tbody>
						{wacc.map((w, i) => (
							<tr key={w}>
								<th
									scope="row"
									className="px-2 py-1.5 text-left font-mono text-xs font-medium text-muted-foreground"
								>
									{pctS(w)}
								</th>
								{growth.map((g, j) => {
									const v = values[i]?.[j] ?? null;
									const b = isBase(w, g);
									return (
										<td
											key={g}
											className={cn(
												"rounded-sm px-2 py-1.5 text-right font-mono tabular-nums",
												b &&
													"outline-2 -outline-offset-2 outline-foreground font-semibold",
											)}
											style={{
												background: bg(v),
												transition: "background-color 300ms var(--ease-brand)",
											}}
											aria-label={
												b
													? `${v === null ? t("not defined", "nicht definiert") : fmt(v)} (${t("base case", "Basisfall")})`
													: undefined
											}
										>
											{v === null ? "—" : fmt(v)}
										</td>
									);
								})}
							</tr>
						))}
					</tbody>
				</table>
			</div>
			<figcaption className="mt-2 text-sm text-muted-foreground">
				{t("Each cell repeats the valuation with one WACC (row) and one terminal growth rate (column). The outlined cell is the base case; colour shows the distance from it. “—” means WACC is too close to growth.", "Jede Zelle wiederholt die Bewertung mit einem WACC (Zeile) und einer ewigen Wachstumsrate (Spalte). Die umrandete Zelle ist der Basisfall; die Farbe zeigt den Abstand dazu. „—“ bedeutet: WACC liegt zu nah an der Wachstumsrate.")}
			</figcaption>
		</figure>
	);
}

// ───────────────────────── 4. Cash-flow quality: NI vs OCF bars + conversion line ─────────────────────────

export function CashQualityCharts({
	rows,
	fmt,
	threshold,
}: {
	rows: {
		year: number;
		ni: number | null;
		ocf: number | null;
		conv: number | null;
	}[];
	fmt: (v: number) => string;
	threshold: number;
}) {
	const t = useT();
	const { ref, bind, keys, node } = useTip();
	const [wref, W] = useChartWidth(640, 280);
	const H = 240,
		L = 64,
		R = 12,
		T = 12,
		B = 26;
	const vals = rows.flatMap((r) => [r.ni ?? 0, r.ocf ?? 0]);
	const lo0 = Math.min(0, ...vals),
		hi0 = Math.max(0, ...vals);
	const ticks = niceTicks(lo0, hi0);
	const y = lin(
		Math.min(lo0, ticks[0] ?? lo0),
		Math.max(hi0, ticks.at(-1) ?? hi0),
		H - B,
		T,
	);
	const band = (W - L - R) / Math.max(1, rows.length);
	const bw = Math.min(28, (band - 12) / 2);
	// conversion chart (own axis, same x positions)
	const H2 = 174,
		T2 = 26, // room above the plot for the 1.0× note
		B2 = 22;
	const convs = rows.map((r) => r.conv).filter((v): v is number => v !== null);
	const cHi = Math.max(1.6, ...convs, threshold) * 1.05,
		cLo = Math.min(0, ...convs);
	const y2 = lin(cLo, cHi, H2 - B2, T2);
	const cx = (i: number) => L + band * i + band / 2;
	const convPath = rows
		.map((r, i) =>
			r.conv === null ? null : `${cx(i).toFixed(1)},${y2(r.conv).toFixed(1)}`,
		)
		.filter(Boolean);
	return (
		<ChartFigure
			title={t("Profit and operating cash flow", "Ergebnis und operativer Cashflow")}
			caption={t(`Net income against operating cash flow per fiscal year. Below: cash conversion = operating cash flow / net income; the shaded zone marks conversion under ${fixed(threshold * 100, 0)}%.`, `Jahresüberschuss gegenüber operativem Cashflow je Geschäftsjahr. Darunter: Cash-Conversion = operativer Cashflow / Jahresüberschuss; die schattierte Zone markiert eine Conversion unter ${fixed(threshold * 100, 0)} %.`)}
			legend={[
				{ label: t("Net income", "Jahresüberschuss"), swatch: C.ctx },
				{ label: t("Operating cash flow", "Operativer Cashflow"), swatch: C.emph },
				{ label: t("Cash conversion", "Cash-Conversion"), swatch: C.ink, kind: "line" },
			]}
			table={{
				head: [t("Year", "Jahr"), t("Net income", "Jahresüberschuss"), t("Operating cash flow", "Operativer Cashflow"), t("Cash conversion", "Cash-Conversion")],
				rows: rows.map((r) => [
					r.year,
					r.ni === null ? "—" : fmt(r.ni),
					r.ocf === null ? "—" : fmt(r.ocf),
					r.conv === null ? "—" : `${fixed(r.conv, 2)}×`,
				]),
			}}
		>
			<div ref={wref}>
				<div ref={ref} className="relative space-y-1">
					<svg
						width={W}
						height={H}
						viewBox={`0 0 ${W} ${H}`}
						className="block rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
						{...keys}
						role="img"
						aria-label={t("Net income and operating cash flow by year", "Jahresüberschuss und operativer Cashflow nach Jahr")}
					>
						<YAxis ticks={ticks} y={y} x0={L} x1={W - R} fmt={fmt} />
						{rows.map((r, i) => (
							<g key={r.year}>
								{r.ni !== null && (
									<rect
										{...bind([`${r.year} ${t("net income", "Jahresüberschuss")}`, fmt(r.ni)])}
										role="graphics-symbol"
										aria-label={`${r.year} ${t("net income", "Jahresüberschuss")} ${fmt(r.ni)}`}
										x={cx(i) - bw - 1}
										y={y(Math.max(0, r.ni))}
										width={bw}
										height={Math.max(1, Math.abs(y(r.ni) - y(0)))}
										rx={3}
										fill={C.ctx}
										
									/>
								)}
								{r.ocf !== null && (
									<rect
										{...bind([`${r.year} ${t("operating cash flow", "operativer Cashflow")}`, fmt(r.ocf)])}
										role="graphics-symbol"
										aria-label={`${r.year} ${t("operating cash flow", "operativer Cashflow")} ${fmt(r.ocf)}`}
										x={cx(i) + 1}
										y={y(Math.max(0, r.ocf))}
										width={bw}
										height={Math.max(1, Math.abs(y(r.ocf) - y(0)))}
										rx={3}
										fill={C.emph}
										
									/>
								)}
								<text
									x={cx(i)}
									y={H - 8}
									textAnchor="middle"
									className="fill-muted-foreground font-mono text-[11px]"
									aria-hidden="true"
								>
									{r.year}
								</text>
							</g>
						))}
					</svg>
					<svg
						width={W}
						height={H2}
						viewBox={`0 0 ${W} ${H2}`}
						className="block rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
						{...keys}
						role="img"
						aria-label={t("Cash conversion by year", "Cash-Conversion nach Jahr")}
					>
						<rect
							x={L}
							y={y2(threshold)}
							width={W - L - R}
							height={Math.max(0, y2(cLo) - y2(threshold))}
							fill="var(--of-warning-soft)"
							aria-hidden="true"
						/>
						<YAxis
							ticks={[0, 0.5, 1, 1.5].filter((tk) => tk <= cHi && tk >= cLo)}
							y={y2}
							x0={L}
							x1={W - R}
							fmt={(v) => `${fixed(v, 1)}×`}
						/>
						<line
							x1={L}
							x2={W - R}
							y1={y2(1)}
							y2={y2(1)}
							stroke={C.ink}
							strokeOpacity={0.5}
							strokeWidth={1}
							aria-hidden="true"
						/>
						{/* above the plot, never across the line or its points */}
						<text
							x={L}
							y={T2 - 12}
							textAnchor="start"
							className="fill-muted-foreground text-[11px]"
							aria-hidden="true"
						>
							{t("Line at 1.0× = profit fully backed by cash", "Linie bei 1,0× = Ergebnis voll durch Cash gedeckt")}
						</text>
						{convPath.length > 1 && (
							<path
								d={`M${convPath.join(" L")}`}
								fill="none"
								stroke={C.ink}
								strokeWidth={2}
								aria-hidden="true"
							/>
						)}
						{rows.map(
							(r, i) =>
								r.conv !== null && (
									<circle
										key={r.year}
										{...bind([
											`${r.year} ${t("cash conversion", "Cash-Conversion")}`,
											`${fixed(r.conv, 2)}×`,
										])}
										role="graphics-symbol"
										aria-label={t(`${r.year} cash conversion ${fixed(r.conv, 2)} times`, `${r.year} Cash-Conversion ${fixed(r.conv, 2)}-fach`)}
										cx={cx(i)}
										cy={y2(r.conv)}
										r={4.5}
										fill={r.conv < threshold ? C.neg : C.ink}
										stroke="var(--card)"
										strokeWidth={2}
										
									/>
								),
						)}
						{rows.map((r, i) => (
							<text
								key={`y${r.year}`}
								x={cx(i)}
								y={H2 - 6}
								textAnchor="middle"
								className="fill-muted-foreground font-mono text-[11px]"
								aria-hidden="true"
							>
								{r.year}
							</text>
						))}
					</svg>
					{node}
				</div>
			</div>
		</ChartFigure>
	);
}

// ───────────────────────── 5. Football field ─────────────────────────

export function FootballField({
	rows,
	current,
	fmt,
	metricLabel,
}: {
	rows: { method: string; low: number; high: number; base: number | null }[];
	current: number | null;
	fmt: (v: number) => string;
	metricLabel: string;
}) {
	const t = useT();
	const { ref, bind, keys, node } = useTip();
	const lo = Math.min(...rows.map((r) => r.low), current ?? Infinity),
		hi = Math.max(...rows.map((r) => r.high), current ?? -Infinity);
	const pad = (hi - lo) * 0.08 || Math.abs(hi) * 0.1 || 1;
	const ticks = niceTicks(lo - pad, hi + pad, 5);
	const d0 = Math.min(lo - pad, ticks[0]),
		d1 = Math.max(hi + pad, ticks.at(-1) ?? hi);
	const pos = (v: number) => `${((v - d0) / (d1 - d0)) * 100}%`;
	return (
		<ChartFigure
			title={t("Valuation ranges", "Bewertungsspannen")}
			caption={t(`Range of ${metricLabel.toLowerCase()} per approach. The vertical line marks the current DCF result. The EV/EBITDA row applies an illustrative 8–14× band to the latest EBITDA, because no peer prices are available here.`, `Spanne für ${metricLabel} je Ansatz. Die senkrechte Linie markiert das aktuelle DCF-Ergebnis. Die Zeile EV/EBITDA wendet eine illustrative Spanne von 8–14× auf das letzte EBITDA an, da hier keine Kurse von Vergleichsunternehmen vorliegen.`)}
			legend={[
				{ label: t("Range", "Spanne"), swatch: C.emph },
				{ label: t("Current DCF", "Aktueller DCF"), swatch: C.ink, kind: "tick" },
			]}
			table={{
				head: [t("Approach", "Ansatz"), t("Low", "Untergrenze"), t("High", "Obergrenze")],
				rows: rows.map((r) => [r.method, fmt(r.low), fmt(r.high)]),
			}}
		>
			{/* method labels sit in a left gutter; ticks and the DCF line live only in the plot column, so they never
			    cross a label */}
			<div
				ref={ref}
				className="relative [--lab:6.5rem] sm:[--lab:11rem]"
			>
				<div
					aria-hidden="true"
					className="pointer-events-none absolute inset-y-0 right-2 left-[calc(var(--lab)+0.75rem)]"
				>
					{ticks.map((tk) => (
						<div
							key={`g${tk}`}
							className="absolute top-0 bottom-6 w-px bg-border"
							style={{ left: pos(tk) }}
						>
							<span className="absolute top-full mt-1 -translate-x-1/2 font-mono text-[11px] whitespace-nowrap text-muted-foreground">
								{fmt(tk)}
							</span>
						</div>
					))}
					{current !== null && (
						<div
							className="absolute top-0 bottom-6 z-[1] w-0.5 -translate-x-1/2 bg-foreground"
							style={{
								left: pos(current),
								transition: "left 300ms var(--ease-brand)",
							}}
						/>
					)}
				</div>
				<ul className="relative space-y-1 pb-8 rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring" aria-label={t(`${metricLabel} ranges`, `Spannen: ${metricLabel}`)} {...keys}>
					{rows.map((r) => (
						<li
							key={r.method}
							className="grid min-h-7 grid-cols-[var(--lab)_1fr] items-center gap-x-3 pr-2"
						>
							<div className="text-right text-sm leading-tight text-muted-foreground">
								{r.method}
							</div>
							<div className="relative h-3.5">
								<div
									{...bind([r.method, t(`${fmt(r.low)} to ${fmt(r.high)}`, `${fmt(r.low)} bis ${fmt(r.high)}`)])}
									role="img"
									aria-label={t(`${r.method}: ${fmt(r.low)} to ${fmt(r.high)}`, `${r.method}: ${fmt(r.low)} bis ${fmt(r.high)}`)}
									className="absolute inset-y-0 rounded-[4px] outline-none focus-visible:ring-2 focus-visible:ring-ring"
									style={{
										left: pos(r.low),
										width: `max(3px, calc(${pos(r.high)} - ${pos(r.low)}))`,
										background: C.emph,
										transition:
											"left 300ms var(--ease-brand), width 300ms var(--ease-brand)",
									}}
								/>
							</div>
						</li>
					))}
				</ul>
				{node}
			</div>
		</ChartFigure>
	);
}

// ───────────────────────── 6. KPI tile with sparkline ─────────────────────────

export function KpiTile({
	label,
	value,
	series,
	fmt,
	band,
	hint,
}: {
	label: string;
	value: string;
	series: { year: number; v: number | null }[];
	fmt: (v: number) => string;
	band?: { from: number; to: number; label: string };
	hint?: string;
}) {
	const t = useT();
	const pts = series.filter(
		(s): s is { year: number; v: number } => s.v !== null,
	);
	const W = 132,
		H = 40;
	const vs = pts.map((p) => p.v).concat(band ? [band.from, band.to] : []);
	const lo = Math.min(...vs),
		hi = Math.max(...vs);
	const x = lin(pts[0]?.year ?? 0, pts.at(-1)?.year ?? 1, 3, W - 5);
	const y = lin(lo, hi, H - 4, 4);
	const d = pts
		.map(
			(p, i) => `${i ? "L" : "M"}${x(p.year).toFixed(1)},${y(p.v).toFixed(1)}`,
		)
		.join(" ");
	const last = pts.at(-1);
	return (
		<div className="min-w-0 rounded-lg border bg-card p-4">
			<div className="text-sm text-muted-foreground">{label}</div>
			<div className="mt-1 flex items-end justify-between gap-3">
				<div className="font-mono text-xl tabular-nums">{value}</div>
				{pts.length > 1 && (
					<svg
						viewBox={`0 0 ${W} ${H}`}
						width={W}
						height={H}
						role="img"
						aria-label={`${label} ${t("trend", "Verlauf")}: ${pts.map((p) => `${p.year} ${fmt(p.v)}`).join(", ")}`}
					>
						{band && (
							<rect
								x={0}
								y={Math.min(y(band.from), y(band.to))}
								width={W}
								height={Math.abs(y(band.from) - y(band.to))}
								fill="var(--of-warning-soft)"
							>
								<title>{band.label}</title>
							</rect>
						)}
						<path
							d={d}
							fill="none"
							stroke={C.emph}
							strokeWidth={2}
						/>
						{last && (
							<circle cx={x(last.year)} cy={y(last.v)} r={3.5} fill={C.emph} />
						)}
					</svg>
				)}
			</div>
			{hint && <div className="mt-1 text-xs text-muted-foreground">{hint}</div>}
		</div>
	);
}
