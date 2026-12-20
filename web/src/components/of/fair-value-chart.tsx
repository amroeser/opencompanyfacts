/**
 * Interactive fair value chart.
 *
 * One series in chart-1 (purple): the point-in-time DCF fair value (base line) with the bear–bull range as a band of the
 * same hue. A user-supplied price is drawn as a neutral, dashed reference line with a direct label, never as a
 * second categorical colour (dataviz rules: single series, text tokens for reference marks).
 * Interaction: crosshair + tooltip (pointer and keyboard), a brush strip for zooming the time axis, and two
 * draggable handles in the right lane that change terminal growth and target margin (role="slider", arrow keys).
 * Hand-built SVG, no chart library.
 */
import { Link } from "@tanstack/react-router";
import { useEffect, useId, useMemo, useRef, useState } from "react";

import type { FairValueHistory, FairValuePoint } from "#/lib/analysis-api";
import { money, pct, perShare } from "#/lib/analysis-api";
import { Button } from "#/components/ui/button";
import { useChartWidth } from "#/lib/use-chart-width";
import { numLocale, type T, useT } from "#/lib/i18n";

type Metric = "per_share" | "equity_value" | "enterprise_value";
export interface LivePoint {
	date: string;
	base: number | null;
	bear: number | null;
	bull: number | null;
}
export interface PricePoint {
	date: string;
	price: number;
}
export interface RailSpec {
	key: "tg" | "m";
	label: string;
	value: number;
	min: number;
	max: number;
	step: number;
	defaultValue: number;
}

const DAY = 86_400_000;
const t = (d: string) => new Date(`${d}T00:00:00Z`).getTime();
// scenario names in the site language (the translator is `tx` here: `t` is the date parser above)
const scen = (tx: T, k: "bear" | "base" | "bull") => (k === "bear" ? tx("bear", "pessimistisch") : k === "bull" ? tx("bull", "optimistisch") : tx("base", "Basis"));

export function fmtMetric(v: number | null | undefined, metric: Metric | null, currency: string | null, short = false) {
	if (v === null || v === undefined || Number.isNaN(v)) return "—";
	if (metric === "per_share") return short ? v.toLocaleString(numLocale(), { maximumFractionDigits: v >= 100 ? 0 : 1 }) : perShare(v, currency);
	return money(v, short ? null : currency);
}

function niceTicks(lo: number, hi: number, n = 5): number[] {
	if (!(hi > lo)) return [lo];
	const raw = (hi - lo) / n;
	const mag = 10 ** Math.floor(Math.log10(raw));
	const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw;
	const out: number[] = [];
	for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(+v.toFixed(10));
	return out;
}

function yearTicks(x0: number, x1: number): number[] {
	const y0 = new Date(x0).getUTCFullYear();
	const y1 = new Date(x1).getUTCFullYear();
	const every = y1 - y0 > 10 ? 2 : 1;
	const out: number[] = [];
	for (let y = y0; y <= y1 + 1; y += every) {
		const ms = Date.UTC(y, 0, 1);
		if (ms >= x0 && ms <= x1) out.push(ms);
	}
	return out;
}


/* ────────────── draggable assumption rail (slider semantics) ────────────── */

function Rail({
	spec,
	x,
	top,
	height,
	onLocal,
	onCommit,
}: {
	spec: RailSpec;
	x: number;
	top: number;
	height: number;
	onLocal: (v: number) => void;
	onCommit: (v: number) => void;
}) {
	const tx = useT();
	const [v, setV] = useState(spec.value);
	const dragging = useRef(false);
	useEffect(() => {
		if (!dragging.current) setV(spec.value);
	}, [spec.value]);
	const clamp = (n: number) => Math.min(spec.max, Math.max(spec.min, Math.round(n / spec.step) * spec.step));
	const yOf = (n: number) => top + height - ((n - spec.min) / (spec.max - spec.min)) * height;
	const vOf = (py: number) => clamp(spec.min + ((top + height - py) / height) * (spec.max - spec.min));
	const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
	const set = (n: number, commitNow = false) => {
		setV(n);
		onLocal(n);
		clearTimeout(timer.current);
		timer.current = setTimeout(() => onCommit(n), commitNow ? 0 : 350); // debounced recompute
	};
	const svgY = (e: React.PointerEvent<SVGElement>) => {
		const svg = (e.currentTarget as SVGElement).ownerSVGElement;
		const r = svg?.getBoundingClientRect();
		return r ? ((e.clientY - r.top) / r.height) * (svg?.viewBox.baseVal.height || r.height) : 0;
	};
	const y = yOf(v);
	const changed = Math.abs(v - spec.defaultValue) > spec.step / 2;
	return (
		<g className="fv-rail">
			<text x={x} y={top - 30} textAnchor="middle" className="fill-muted-foreground text-[11px]">
				{spec.label.split(" ").map((w, i) => (
					<tspan key={w} x={x} dy={i ? 12 : 0}>
						{w}
					</tspan>
				))}
			</text>
			<line x1={x} x2={x} y1={top} y2={top + height} className="stroke-border-strong" strokeWidth={2} strokeLinecap="round" />
			{/* default marker */}
			<line x1={x - 6} x2={x + 6} y1={yOf(spec.defaultValue)} y2={yOf(spec.defaultValue)} className="stroke-subtle" strokeWidth={1.5} />
			<text x={x + 10} y={top + 4} className="fill-subtle text-[10px]">
				{pct(spec.max, 1)}
			</text>
			<text x={x + 10} y={top + height + 4} className="fill-subtle text-[10px]">
				{pct(spec.min, 1)}
			</text>
			{/* wide invisible hit area for dragging anywhere on the rail */}
			<rect
				x={x - 14}
				y={top - 8}
				width={28}
				height={height + 16}
				fill="transparent"
				className="cursor-ns-resize"
				onPointerDown={(e) => {
					(e.currentTarget as Element).setPointerCapture(e.pointerId);
					dragging.current = true;
					set(vOf(svgY(e)));
				}}
				onPointerMove={(e) => dragging.current && set(vOf(svgY(e)))}
				onPointerUp={(e) => {
					dragging.current = false;
					(e.currentTarget as Element).releasePointerCapture(e.pointerId);
					set(v, true);
				}}
			/>
			<g
				role="slider"
				tabIndex={0}
				aria-label={spec.label}
				aria-valuemin={spec.min * 100}
				aria-valuemax={spec.max * 100}
				aria-valuenow={+(v * 100).toFixed(2)}
				aria-valuetext={`${pct(v, 1)}${changed ? `, ${tx("default", "Standard")} ${pct(spec.defaultValue, 1)}` : ""}`}
				className="cursor-grab outline-none focus-visible:[&>circle:first-child]:stroke-ring"
				onKeyDown={(e) => {
					const big = spec.step * 5;
					const map: Record<string, number> = {
						ArrowUp: v + spec.step,
						ArrowRight: v + spec.step,
						ArrowDown: v - spec.step,
						ArrowLeft: v - spec.step,
						PageUp: v + big,
						PageDown: v - big,
						Home: spec.min,
						End: spec.max,
					};
					if (e.key in map) {
						e.preventDefault();
						set(clamp(map[e.key]));
					}
				}}
				onPointerDown={(e) => {
					(e.currentTarget as Element).setPointerCapture(e.pointerId);
					dragging.current = true;
				}}
				onPointerMove={(e) => dragging.current && set(vOf(svgY(e)))}
				onPointerUp={(e) => {
					dragging.current = false;
					(e.currentTarget as Element).releasePointerCapture(e.pointerId);
					set(v, true);
				}}
			>
				<circle cx={x} cy={y} r={14} fill="transparent" stroke="transparent" strokeWidth={3} />
				<circle cx={x} cy={y} r={8} className="fill-background stroke-chart-1" strokeWidth={2.5} />
				<text x={x - 12} y={y + 4} textAnchor="end" className="fill-foreground font-mono text-[11px] font-medium">
					{pct(v, 1)}
				</text>
			</g>
		</g>
	);
}

/* ────────────── main chart ────────────── */

export function FairValueChart({
	data,
	live,
	prices,
	userPrice,
	scenario,
	rails,
	onRailLocal,
	onRailCommit,
	busy,
}: {
	data: FairValueHistory;
	live: LivePoint | null;
	prices: PricePoint[];
	userPrice?: number;
	scenario: "bear" | "base" | "bull";
	rails: RailSpec[];
	onRailLocal?: (key: RailSpec["key"], v: number) => void;
	onRailCommit: (key: RailSpec["key"], v: number) => void;
	busy?: boolean;
}) {
	const tx = useT();
	const [wrapRef, width] = useChartWidth<HTMLDivElement>(720, 280);
	const uid = useId().replace(/:/g, "");
	const metric = data.metric as Metric | null;
	const cur = data.currency;
	const pts = useMemo(() => data.points.filter((p) => p.plotted && p.base != null), [data.points]);
	const today = new Date().toISOString().slice(0, 10);
	const allX = useMemo(() => {
		const xs = [...pts.map((p) => t(p.date)), ...(live ? [t(live.date)] : []), ...prices.map((p) => t(p.date))];
		return xs.length ? [Math.min(...xs), Math.max(...xs)] : [Date.now() - 365 * DAY, Date.now()];
	}, [pts, live, prices]);
	const [range, setRange] = useState<[number, number] | null>(null);
	const [x0, x1] = range ?? [allX[0] - 60 * DAY, allX[1] + 60 * DAY];

	const narrow = width < 560;
	const laneW = rails.length ? (narrow ? 0 : 150) : 0;
	const H = 340;
	const m = { top: 48, right: 16 + laneW, bottom: 30, left: metric === "per_share" ? 52 : 70 };
	const iw = Math.max(80, width - m.left - m.right);
	const ih = H - m.top - m.bottom;

	const inView = <T extends { date: string }>(arr: T[]) => arr.filter((p) => t(p.date) >= x0 && t(p.date) <= x1);
	const vpts = inView(pts);
	const vprices = inView(prices);
	const yVals = [
		...vpts.flatMap((p) => [p.bear, p.base, p.bull]),
		...(live ? [live.bear, live.base, live.bull] : []),
		...vprices.map((p) => p.price),
		...(userPrice ? [userPrice] : []),
	].filter((v): v is number => v != null && Number.isFinite(v));
	const yLo0 = yVals.length ? Math.min(...yVals) : 0;
	const yHi0 = yVals.length ? Math.max(...yVals) : 1;
	const pad = (yHi0 - yLo0 || Math.abs(yHi0) || 1) * 0.12;
	const yLo = yLo0 >= 0 && yLo0 - pad < 0 ? 0 : yLo0 - pad;
	const yHi = yHi0 + pad;
	const X = (ms: number) => m.left + ((ms - x0) / (x1 - x0)) * iw;
	const Y = (v: number) => m.top + ih - ((v - yLo) / (yHi - yLo)) * ih;
	const ticks = niceTicks(yLo, yHi, 5);
	// Geometry animates only when the frame is unchanged (same width, zoom and y-domain), i.e. when a scenario or rail
	// input moves the data. On resize, first measure, zoom or a rescaled axis everything jumps together, so lines,
	// markers and labels never drift apart.
	const frame = `${width}|${x0}|${x1}|${yLo}|${yHi}`;
	const prevFrame = useRef(frame);
	const anim = prevFrame.current === frame ? "fv-anim" : "";
	useEffect(() => {
		prevFrame.current = frame;
	});

	const linePath = (arr: { x: number; y: number }[]) => arr.map((p, i) => `${i ? "L" : "M"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join("");
	const series = (k: "base" | "bear" | "bull") => vpts.filter((p) => p[k] != null).map((p) => ({ x: X(t(p.date)), y: Y(p[k] as number) }));
	const band =
		vpts.length > 0
			? `${linePath(vpts.map((p) => ({ x: X(t(p.date)), y: Y((p.bull ?? p.base) as number) })))}${vpts
					.slice()
					.reverse()
					.map((p) => `L${X(t(p.date)).toFixed(1)},${Y((p.bear ?? p.base) as number).toFixed(1)}`)
					.join("")}Z`
			: "";

	// crosshair: nearest point among history + live
	type Hover = { kind: "history"; p: FairValuePoint } | { kind: "live"; p: LivePoint };
	const targets: Hover[] = [...vpts.map((p) => ({ kind: "history" as const, p })), ...(live && t(live.date) >= x0 && t(live.date) <= x1 ? [{ kind: "live" as const, p: live }] : [])];
	const [active, setActive] = useState<number | null>(null);
	const [pinned, setPinned] = useState(false);
	// the live readout speaks only for keyboard moves and pins; pointer moves would announce every mouse twitch
	const [viaKey, setViaKey] = useState(false);
	const hov = active != null ? targets[Math.min(active, targets.length - 1)] : null;
	const nearest = (px: number) => {
		let best = 0;
		let d = Infinity;
		targets.forEach((h, i) => {
			const dx = Math.abs(X(t(h.p.date)) - px);
			if (dx < d) {
				d = dx;
				best = i;
			}
		});
		return best;
	};
	const svgPoint = (e: React.PointerEvent<SVGElement>) => {
		const svg = e.currentTarget.ownerSVGElement ?? (e.currentTarget as unknown as SVGSVGElement);
		const r = svg.getBoundingClientRect();
		return ((e.clientX - r.left) / r.width) * width;
	};

	const emph = scenario;
	const dir = (k: "base" | "bear" | "bull") => (k === emph ? 2.5 : k === "base" ? 2 : 1);
	const latest = vpts[vpts.length - 1];

	return (
		<div ref={wrapRef} className="relative">
			<svg
				viewBox={`0 0 ${width} ${H}`}
				width="100%"
				height={H}
				role="group"
				aria-labelledby={`${uid}-t`}
				aria-describedby={`${uid}-d`}
				className="block select-none overflow-visible"
			>
				<title id={`${uid}-t`}>{metric === "per_share" ? tx("Fair value per share over time", "Fairer Wert je Aktie im Zeitverlauf") : tx("Fair value over time", "Fairer Wert im Zeitverlauf")}</title>
				<desc id={`${uid}-d`}>
					{tx(
						`${pts.length} point-in-time valuations from ${pts[0]?.fiscal_year} to ${latest?.fiscal_year}; base line with bear to bull range`,
						`${pts.length} zeitpunktgenaue Bewertungen von ${pts[0]?.fiscal_year} bis ${latest?.fiscal_year}; Basislinie mit Spanne von pessimistisch bis optimistisch`,
					)}
					{userPrice ? tx(`; compared price ${fmtMetric(userPrice, metric, cur)}`, `; Vergleichskurs ${fmtMetric(userPrice, metric, cur)}`) : ""}
					{tx(". A data table follows the chart.", ". Eine Datentabelle folgt dem Diagramm.")}
				</desc>
				{/* grid + y axis (recessive) */}
				{ticks.map((v) => (
					<g key={v}>
						<line x1={m.left} x2={m.left + iw} y1={Y(v)} y2={Y(v)} className="stroke-border" strokeWidth={1} />
						<text x={m.left - 8} y={Y(v) + 4} textAnchor="end" className="fill-muted-foreground font-mono text-[11px]">
							{fmtMetric(v, metric, null, true)}
						</text>
					</g>
				))}
				{yearTicks(x0, x1).map((ms) => (
					<text key={ms} x={X(ms)} y={m.top + ih + 20} textAnchor="middle" className="fill-muted-foreground font-mono text-[11px]">
						{new Date(ms).getUTCFullYear()}
					</text>
				))}
				<clipPath id={`${uid}-clip`}>
					<rect x={m.left} y={m.top - 4} width={iw} height={ih + 8} />
				</clipPath>
				<g clipPath={`url(#${uid}-clip)`} className={busy ? "opacity-60 transition-opacity" : "transition-opacity"}>
					{/* bear–bull band */}
					<path d={band} className={`fill-chart-1 ${anim}`} fillOpacity={0.14} />
					{(["bear", "bull"] as const).map((k) => (
						<path key={k} d={linePath(series(k))} fill="none" className={`stroke-chart-1 ${anim}`} strokeWidth={dir(k)} strokeOpacity={k === emph ? 1 : 0.45} />
					))}
					<path d={linePath(series("base"))} fill="none" className={`stroke-chart-1 ${anim}`} strokeWidth={dir("base")} strokeDasharray={emph !== "base" ? "5 4" : undefined} />
					{/* user prices: neutral dashed reference line */}
					{vprices.length > 1 && (
						<path d={linePath(vprices.map((p) => ({ x: X(t(p.date)), y: Y(p.price) })))} fill="none" className="stroke-foreground" strokeWidth={1.5} strokeDasharray="2 3" />
					)}
					{userPrice != null && (
						<line x1={m.left} x2={m.left + iw} y1={Y(userPrice)} y2={Y(userPrice)} className="stroke-foreground" strokeWidth={1.25} strokeDasharray="6 4" />
					)}
					{/* markers (>= 8px, surface ring) */}
					{vpts.map((p) => (
						<circle key={p.fiscal_year} cx={X(t(p.date))} cy={Y(p[emph] ?? (p.base as number))} r={4.5} className={`fill-chart-1 stroke-background ${anim}`} strokeWidth={2} />
					))}
					{live?.base != null && (
						<g>
							{live.bear != null && live.bull != null && (
								<path d={`M${X(t(live.date)).toFixed(1)},${Y(live.bear).toFixed(1)}V${Y(live.bull).toFixed(1)}`} className={`stroke-chart-1 ${anim}`} strokeWidth={6} strokeOpacity={0.22} strokeLinecap="round" />
							)}
							<circle cx={X(t(live.date))} cy={Y(live[emph] ?? live.base)} r={6.5} className={`fill-background stroke-chart-1 ${anim}`} strokeWidth={2.5} />
						</g>
					)}
				</g>
				{/* direct labels */}
				{latest && (
					<g className={anim} style={{ transform: `translate(${X(t(latest.date)) - 8}px, ${Y(latest.base as number) - 12}px)` }}>
						<text textAnchor="end" className="fill-foreground text-[11px] font-medium">
							{tx("Fair value", "Fairer Wert")} ({scen(tx, scenario)})
						</text>
					</g>
				)}
				{live?.base != null && t(live.date) <= x1 && (
					<text
						x={Math.min(X(t(live.date)), m.left + iw) - 10}
						y={Math.min(m.top + ih - 4, Y(Math.min(live.bear ?? live.base, live[emph] ?? live.base)) + 18)}
						textAnchor="end"
						className="fill-muted-foreground text-[11px]"
					>
						{tx("Today, your inputs", "Heute, Ihre Annahmen")}: {fmtMetric(live[emph] ?? live.base, metric, cur, true)}
					</text>
				)}
				{userPrice != null && (
					<text x={m.left + 6} y={Y(userPrice) - 6} className="fill-foreground text-[11px]">
						{tx("Price", "Kurs")} {fmtMetric(userPrice, metric, cur, true)}
					</text>
				)}
				{/* crosshair */}
				{hov && (
					<line x1={X(t(hov.p.date))} x2={X(t(hov.p.date))} y1={m.top} y2={m.top + ih} className="stroke-muted-foreground" strokeWidth={1} strokeDasharray="3 3" />
				)}
				{/* hit layer: bigger than the marks */}
				<rect
					x={m.left}
					y={m.top}
					width={iw}
					height={ih}
					fill="transparent"
					tabIndex={0}
					role="button"
					aria-label={tx("Chart points: use left and right arrow keys to read each valuation, Enter to pin the details", "Diagrammpunkte: mit den Pfeiltasten links und rechts jede Bewertung ablesen, mit Enter die Details anheften")}
					className="outline-none focus-visible:stroke-ring focus-visible:[stroke-width:2]"
					onPointerMove={(e) => {
						if (pinned) return;
						setViaKey(false);
						setActive(nearest(svgPoint(e)));
					}}
					onPointerLeave={(e) => e.pointerType === "mouse" && !pinned && setActive(null)}
					onClick={(e) => {
						setViaKey(false);
						setActive(nearest(svgPoint(e as unknown as React.PointerEvent<SVGElement>)));
						setPinned((v) => !v);
					}}
					onKeyDown={(e) => {
						if (!targets.length) return;
						setViaKey(true);
						if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
							e.preventDefault();
							setActive((a) => Math.max(0, Math.min(targets.length - 1, (a ?? (e.key === "ArrowRight" ? -1 : targets.length)) + (e.key === "ArrowRight" ? 1 : -1))));
						} else if (e.key === "Enter" || e.key === " ") {
							e.preventDefault();
							setPinned((v) => !v);
						} else if (e.key === "Escape") {
							setActive(null);
							setPinned(false);
						}
					}}
				/>
				{/* assumption rails (desktop); keyboard sliders, mobile uses the sliders below */}
				{!narrow &&
					rails.map((r, i) => (
						<Rail
							key={r.key}
							spec={r}
							x={m.left + iw + 48 + i * 70}
							top={m.top + 6}
							height={ih - 12}
							onLocal={(v) => onRailLocal?.(r.key, v)}
							onCommit={(v) => onRailCommit(r.key, v)}
						/>
					))}
			</svg>
			{hov && <Tooltip h={hov} metric={metric} cur={cur} x={X(t(hov.p.date))} width={width} pinned={pinned} onClose={() => { setPinned(false); setActive(null); }} />}
			<p className="sr-only" aria-live="polite" aria-atomic="true">
				{hov && (viaKey || pinned) ? describe(tx, hov, metric, cur) : ""}
			</p>
			<Brush
				domain={[allX[0] - 60 * DAY, allX[1] + 60 * DAY]}
				range={[x0, x1]}
				points={pts.map((p) => ({ x: t(p.date), y: p.base as number }))}
				width={width}
				left={m.left}
				right={m.right}
				onChange={setRange}
			/>
			<div className="mt-2 flex flex-wrap items-center gap-2 text-sm" role="group" aria-label={tx("Zoom the time axis", "Zeitachse zoomen")}>
				<span className="text-muted-foreground">{tx("Show", "Zeitraum")}</span>
				{[
					[tx("All", "Alle"), null],
					[tx("Last 5 years", "Letzte 5 Jahre"), 5],
					[tx("Last 3 years", "Letzte 3 Jahre"), 3],
				].map(([label, yrs]) => (
					<Button
						key={String(label)}
						variant="ghost"
						size="sm"
						aria-pressed={yrs === null ? range === null : range !== null && Math.round((range[1] - range[0]) / (365 * DAY)) === (yrs as number) + 0}
						onClick={() =>
							setRange(yrs === null ? null : [Math.max(allX[0] - 60 * DAY, allX[1] + 60 * DAY - (yrs as number) * 365 * DAY), allX[1] + 60 * DAY])
						}
					>
						{label}
					</Button>
				))}
				<span className="ml-auto text-xs text-subtle">{tx("Drag the strip to zoom; double-click it to reset.", "Zum Zoomen den Streifen ziehen; Doppelklick setzt zurück.")}</span>
			</div>
			<style>{`@media (prefers-reduced-motion: no-preference){.fv-anim{transition:d 320ms cubic-bezier(.2,.8,.2,1),cx 320ms cubic-bezier(.2,.8,.2,1),cy 320ms cubic-bezier(.2,.8,.2,1),transform 320ms cubic-bezier(.2,.8,.2,1)}}`}</style>
			<span className="sr-only">{tx(`Today is ${today}.`, `Heute ist der ${today}.`)}</span>
		</div>
	);
}

function describe(tx: T, h: { kind: "history"; p: FairValuePoint } | { kind: "live"; p: LivePoint }, metric: Metric | null, cur: string | null) {
	const vals = `${scen(tx, "base")} ${fmtMetric(h.p.base, metric, cur)}, ${scen(tx, "bear")} ${fmtMetric(h.p.bear, metric, cur)}, ${scen(tx, "bull")} ${fmtMetric(h.p.bull, metric, cur)}`;
	if (h.kind === "live") return tx(`Today with your inputs: ${vals}.`, `Heute mit Ihren Annahmen: ${vals}.`);
	const p = h.p;
	return tx(
		`Fiscal year ${p.fiscal_year}, valued on ${p.date}: ${vals}; WACC ${pct(p.inputs?.wacc)}, risk-free ${pct(p.risk_free.value, 2)}.`,
		`Geschäftsjahr ${p.fiscal_year}, bewertet am ${p.date}: ${vals}; WACC ${pct(p.inputs?.wacc)}, risikoloser Zins ${pct(p.risk_free.value, 2)}.`,
	);
}

function Tooltip({
	h,
	metric,
	cur,
	x,
	width,
	pinned,
	onClose,
}: {
	h: { kind: "history"; p: FairValuePoint } | { kind: "live"; p: LivePoint };
	metric: Metric | null;
	cur: string | null;
	x: number;
	width: number;
	pinned: boolean;
	onClose: () => void;
}) {
	const tx = useT();
	const left = Math.min(Math.max(8, x + 14), width - 268);
	const flip = x > width - 290;
	const p = h.p;
	return (
		<div
			className="pointer-events-auto absolute top-10 z-10 w-64 rounded-md border bg-popover p-3 text-sm shadow-pop"
			style={{ left: flip ? Math.max(8, x - 278) : left }}
			{...(pinned ? { role: "dialog", "aria-label": tx("Valuation details", "Bewertungsdetails") } : {})}
		>
			<div className="flex items-baseline justify-between gap-2">
				<p className="font-medium">{h.kind === "live" ? tx("Today, your inputs", "Heute, Ihre Annahmen") : tx(`FY${(p as FairValuePoint).fiscal_year} as of ${p.date}`, `FY${(p as FairValuePoint).fiscal_year}, Stand ${p.date}`)}</p>
				{pinned && (
					<button type="button" onClick={onClose} className="text-xs text-link underline-offset-2 hover:underline">
						{tx("Close", "Schließen")}
					</button>
				)}
			</div>
			<dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
				{(["bull", "base", "bear"] as const).map((k) => (
					<div key={k} className="contents">
						<dt className="text-muted-foreground capitalize">{scen(tx, k)}</dt>
						<dd className="text-right font-mono tabular-nums">{fmtMetric(p[k] ?? null, metric, cur)}</dd>
					</div>
				))}
			</dl>
			{h.kind === "history" && (
				<>
					{h.p.inputs && (
						<p className="mt-2 text-xs text-muted-foreground">
							{tx("Growth", "Wachstum")} {pct(h.p.inputs.growth_start)} → {pct(h.p.inputs.terminal_growth)}, {tx("margin", "Marge")} {pct(h.p.inputs.margin_start)} → {pct(h.p.inputs.margin_target)}, WACC{" "}
							{pct(h.p.inputs.wacc)}, {tx("risk-free", "risikoloser Zins")} {pct(h.p.risk_free.value, 2)} ({h.p.risk_free.as_of})
						</p>
					)}
					{(h.p.split_factor ?? 1) !== 1 && <p className="mt-1 text-xs text-muted-foreground">{tx(`Adjusted for later share splits (÷${h.p.split_factor}).`, `Um spätere Aktiensplits bereinigt (÷${h.p.split_factor}).`)}</p>}
					{h.p.filing.id && (
						<p className="mt-2 text-xs">
							{tx("Source:", "Quelle:")}{" "}
							<Link to="/filings/$id" params={{ id: h.p.filing.id }} className="text-link underline underline-offset-2">
								{h.p.filing.title ?? tx("annual report", "Geschäftsbericht")}
							</Link>
						</p>
					)}
					{!pinned && <p className="mt-1 text-[11px] text-subtle">{tx("Click or press Enter to pin.", "Klicken oder Enter drücken zum Anheften.")}</p>}
				</>
			)}
		</div>
	);
}

/* ────────────── brush strip ────────────── */

function Brush({
	domain,
	range,
	points,
	width,
	left,
	right,
	onChange,
}: {
	domain: [number, number];
	range: [number, number];
	points: { x: number; y: number }[];
	width: number;
	left: number;
	right: number;
	onChange: (r: [number, number] | null) => void;
}) {
	const H = 44;
	const iw = Math.max(80, width - left - right);
	const X = (ms: number) => left + ((ms - domain[0]) / (domain[1] - domain[0])) * iw;
	const ms = (px: number) => domain[0] + ((px - left) / iw) * (domain[1] - domain[0]);
	const ys = points.map((p) => p.y);
	const lo = Math.min(...ys, 0);
	const hi = Math.max(...ys, 1);
	const Y = (v: number) => 6 + (H - 12) - ((v - lo) / (hi - lo || 1)) * (H - 12);
	const drag = useRef<{ mode: "new" | "move"; start: number; r0: [number, number] } | null>(null);
	const px = (e: React.PointerEvent<SVGElement>) => {
		const svg = e.currentTarget.ownerSVGElement ?? (e.currentTarget as unknown as SVGSVGElement);
		const r = svg.getBoundingClientRect();
		return ((e.clientX - r.left) / r.width) * width;
	};
	const a = X(range[0]);
	const b = X(range[1]);
	const clampR = (r: [number, number]): [number, number] => {
		const span = r[1] - r[0];
		let [s, e] = r;
		if (s < domain[0]) [s, e] = [domain[0], domain[0] + span];
		if (e > domain[1]) [s, e] = [domain[1] - span, domain[1]];
		return [s, e];
	};
	return (
		<svg viewBox={`0 0 ${width} ${H}`} width="100%" height={H} className="mt-1 block select-none" aria-hidden="true">
			<rect x={left} y={0} width={iw} height={H} rx={4} className="fill-muted" />
			{points.length > 1 && (
				<path d={points.map((p, i) => `${i ? "L" : "M"}${X(p.x)},${Y(p.y)}`).join("")} fill="none" className="stroke-chart-1" strokeWidth={1.5} />
			)}
			<rect x={Math.min(a, b)} y={1} width={Math.max(2, Math.abs(b - a))} height={H - 2} rx={3} className="fill-chart-1 stroke-chart-1" fillOpacity={0.12} strokeWidth={1.5} />
			<rect
				x={left}
				y={0}
				width={iw}
				height={H}
				fill="transparent"
				className="cursor-crosshair"
				onDoubleClick={() => onChange(null)}
				onPointerDown={(e) => {
					(e.currentTarget as Element).setPointerCapture(e.pointerId);
					const p = px(e);
					drag.current = p > Math.min(a, b) && p < Math.max(a, b) ? { mode: "move", start: p, r0: range } : { mode: "new", start: p, r0: range };
				}}
				onPointerMove={(e) => {
					const d = drag.current;
					if (!d) return;
					const p = px(e);
					if (d.mode === "move") {
						const dt = ms(p) - ms(d.start);
						onChange(clampR([d.r0[0] + dt, d.r0[1] + dt]));
					} else if (Math.abs(p - d.start) > 6) {
						const [s, e2] = [ms(Math.min(p, d.start)), ms(Math.max(p, d.start))];
						onChange([Math.max(domain[0], s), Math.min(domain[1], e2)]);
					}
				}}
				onPointerUp={(e) => {
					drag.current = null;
					(e.currentTarget as Element).releasePointerCapture(e.pointerId);
				}}
			/>
		</svg>
	);
}

/* ────────────── margin of safety gauge ────────────── */

export function SafetyGauge({ fair, price, metric, currency }: { fair: number; price: number; metric: Metric | null; currency: string | null }) {
	const tx = useT();
	const mos = (fair - price) / fair; // > 0: price below fair value
	const clamped = Math.max(-0.6, Math.min(0.6, mos));
	const posPct = ((clamped + 0.6) / 1.2) * 100;
	const words =
		mos >= 0
			? tx(`${pct(mos, 0)} below the fair value: a margin of safety of ${pct(mos, 0)}`, `${pct(mos, 0)} unter dem fairen Wert: eine Sicherheitsmarge von ${pct(mos, 0)}`)
			: tx(`${pct(-mos, 0)} above the fair value: no margin of safety`, `${pct(-mos, 0)} über dem fairen Wert: keine Sicherheitsmarge`);
	return (
		<div>
			<p className="text-sm">
				{tx("The price", "Der Kurs")} {fmtMetric(price, metric, currency)} {tx("is", "liegt")} <strong className="font-semibold">{words}</strong> ({tx("fair value", "fairer Wert")} {fmtMetric(fair, metric, currency)}).
			</p>
			<div className="relative mt-3 h-2.5 rounded-full bg-muted" aria-hidden="true">
				<div className="absolute top-0 left-1/2 h-full w-px bg-border-strong" />
				<div
					className="absolute top-1/2 size-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-background bg-chart-1 transition-[left] duration-300 motion-reduce:transition-none"
					style={{ left: `${posPct}%` }}
				/>
			</div>
			<div className="mt-1 flex justify-between text-[11px] text-subtle" aria-hidden="true">
				<span>{tx("60% above", "60 % darüber")}</span>
				<span>{tx("at fair value", "beim fairen Wert")}</span>
				<span>{tx("60% below", "60 % darunter")}</span>
			</div>
		</div>
	);
}

/* ────────────── data table ────────────── */

export function FairValueTable({ data }: { data: FairValueHistory }) {
	const tx = useT();
	const metric = data.metric as Metric | null;
	const cur = data.currency;
	return (
		<div className="overflow-x-auto rounded-md border" role="region" aria-label={tx("Fair value history data, scrolls sideways", "Verlauf des fairen Werts als Daten, seitlich scrollbar")} tabIndex={0}>
			<table className="w-full min-w-[720px] text-sm">
				<caption className="sr-only">{tx("Point-in-time fair values per fiscal year, oldest first", "Zeitpunktgenaue faire Werte je Geschäftsjahr, älteste zuerst")}</caption>
				<thead className="bg-muted text-left text-xs text-muted-foreground">
					<tr>
						{[tx("Fiscal year", "Geschäftsjahr"), tx("Valued on", "Bewertet am"), tx("Bear", "Pessimistisch"), tx("Base", "Basis"), tx("Bull", "Optimistisch"), tx("Risk-free", "Risikoloser Zins"), "WACC", tx("Growth → terminal", "Wachstum → langfristig"), tx("Margin → target", "Marge → Ziel"), tx("Source", "Quelle"), tx("Note", "Hinweis")].map((h) => (
							<th key={h} scope="col" className="px-3 py-2 font-medium whitespace-nowrap">
								{h}
							</th>
						))}
					</tr>
				</thead>
				<tbody className="divide-y">
					{data.points.map((p) => (
						<tr key={p.fiscal_year} className={p.plotted ? "" : "text-muted-foreground"}>
							<th scope="row" className="px-3 py-2 text-left font-mono font-normal">
								FY{p.fiscal_year}
							</th>
							<td className="px-3 py-2 font-mono whitespace-nowrap">
								{p.date}
								{p.date_estimated ? tx(" (est.)", " (geschätzt)") : ""}
							</td>
							{(["bear", "base", "bull"] as const).map((k) => (
								<td key={k} className="px-3 py-2 text-right font-mono tabular-nums whitespace-nowrap">
									{fmtMetric(p[k], metric, cur, true)}
								</td>
							))}
							<td className="px-3 py-2 text-right font-mono">
								{pct(p.risk_free.value, 2)} <span className="text-subtle">({p.risk_free.as_of ?? "—"})</span>
							</td>
							<td className="px-3 py-2 text-right font-mono">{pct(p.inputs?.wacc)}</td>
							<td className="px-3 py-2 font-mono whitespace-nowrap">{p.inputs ? `${pct(p.inputs.growth_start)} → ${pct(p.inputs.terminal_growth)}` : "—"}</td>
							<td className="px-3 py-2 font-mono whitespace-nowrap">{p.inputs ? `${pct(p.inputs.margin_start)} → ${pct(p.inputs.margin_target)}` : "—"}</td>
							<td className="px-3 py-2">
								{p.filing.id ? (
									<Link to="/filings/$id" params={{ id: p.filing.id }} className="text-link underline underline-offset-2">
										{tx("report", "Bericht")}
									</Link>
								) : (
									"—"
								)}
							</td>
							<td className="max-w-[28ch] px-3 py-2 text-xs">{p.error ?? (p.notes ?? []).join(" ")}</td>
						</tr>
					))}
				</tbody>
			</table>
		</div>
	);
}
