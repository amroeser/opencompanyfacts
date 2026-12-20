import { useQuery } from "@tanstack/react-query";
import { createFileRoute, Link } from "@tanstack/react-router";
import { Calculator, RotateCcw, TriangleAlert } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import {
	BridgeChart,
	CashQualityCharts,
	FcffChart,
	FootballField,
	KpiTile,
	SensitivityHeatmap,
} from "#/components/of/analysis-charts";
import { useCompany } from "#/components/of/company-sections";
import { FairValueSection } from "#/components/of/fair-value-section";
import { MultiplesHistory } from "#/components/of/multiples-history";
import { OutlookSection } from "#/components/of/outlook-section";
import { EmptyState } from "#/components/of/data";
import { DataPendingNotice } from "#/components/of/data-pending";
import { prefetchCompanyTab } from "#/lib/api";
import { fixed } from "#/lib/format";
import { numLocale, type T, tr, useT } from "#/lib/i18n";
import { Button } from "#/components/ui/button";
import { Card } from "#/components/ui/card";
import { Input } from "#/components/ui/input";
import { Label } from "#/components/ui/label";
import { Skeleton } from "#/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "#/components/ui/toggle-group";
import {
	AnalysisError,
	type DcfParams,
	type DcfResult,
	money,
	pct,
	perShare,
	qa,
	times,
} from "#/lib/analysis-api";

type Scenario = "bear" | "base" | "bull";
type Search = {
	g?: number;
	m?: number;
	tg?: number;
	wacc?: number;
	years?: number;
	nd?: number;
	s?: Exclude<Scenario, "base">;
	/** user-supplied price per share (no market data feed; stays in the URL only) */
	p?: number;
};

const num = (v: unknown, lo: number, hi: number) =>
	typeof v === "number" && Number.isFinite(v) && v >= lo && v <= hi
		? v
		: typeof v === "string" &&
				v !== "" &&
				Number.isFinite(Number(v)) &&
				Number(v) >= lo &&
				Number(v) <= hi
			? Number(v)
			: undefined;

export const Route = createFileRoute("/companies/$slug/analysis")({
	// every assumption lives in the URL, so a student can share or cite an exact valuation
	validateSearch: (s: Record<string, unknown>): Search => {
		const out: Search = {};
		const g = num(s.g, -0.5, 1),
			m = num(s.m, -1, 1),
			tg = num(s.tg, -0.02, 0.06),
			w = num(s.wacc, 0.01, 0.3),
			y = num(s.years, 3, 10),
			nd = num(s.nd, -1e15, 1e15),
			price = num(s.p, 1e-6, 1e9);
		if (g !== undefined) out.g = g;
		if (m !== undefined) out.m = m;
		if (tg !== undefined) out.tg = tg;
		if (w !== undefined) out.wacc = w;
		if (y !== undefined) out.years = Math.round(y);
		if (nd !== undefined) out.nd = nd;
		if (price !== undefined) out.p = price;
		if (s.s === "bear" || s.s === "bull") out.s = s.s;
		return out;
	},
	head: () => ({ meta: [{ title: tr("Analysis · Open Company Facts", "Analyse · Open Company Facts") }] }),
	// start the DCF with the URL's assumptions and the cash-flow analysis at hover / navigation, in parallel
	loaderDeps: ({ search }) => paramsOf(search),
	loader: ({ context, params, deps }) =>
		prefetchCompanyTab(context.queryClient, params.slug, (id) => [
			qa.dcf(id, deps),
			qa.cashflow(id),
		]),
	component: AnalysisTab,
});

/** the DCF parameters the URL sets (same object for the loader and the page, so both hit one cache entry) */
function paramsOf(search: Search): DcfParams {
	return {
		growth_start: search.g,
		margin_target: search.m,
		terminal_growth: search.tg,
		wacc: search.wacc,
		years: search.years,
		net_debt: search.nd,
		price: search.p,
	};
}

/** S03f (new): cash-flow quality and a DCF valuation students can steer; every number shows where it came from. */
function AnalysisTab() {
	const t = useT();
	const { company: c } = useCompany();
	const search = Route.useSearch();
	const navigate = Route.useNavigate();
	const scenario: Scenario = search.s ?? "base";

	// biome-ignore lint/correctness/useExhaustiveDependencies: the seven fields are exactly what paramsOf reads
	const userParams: DcfParams = useMemo(
		() => paramsOf(search),
		[search.g, search.m, search.tg, search.wacc, search.years, search.nd, search.p],
	);

	const baseline = useQuery(qa.dcf(c?.id ?? "", userParams));
	const scenarioParams: DcfParams | null = useMemo(() => {
		const d = baseline.data;
		if (!d || scenario === "base") return null;
		const delta = d.scenario_deltas[scenario] ?? {};
		const inp = d.inputs as Record<string, number>;
		return {
			...userParams,
			growth_start: inp.growth_start + (delta.growth_start ?? 0),
			margin_target: inp.margin_target + (delta.margin_target ?? 0),
			terminal_growth: inp.terminal_growth + (delta.terminal_growth ?? 0),
			wacc: d.wacc + (delta.wacc ?? 0),
		};
	}, [baseline.data, scenario, userParams]);
	const scen = useQuery({
		...qa.dcf(c?.id ?? "", scenarioParams ?? {}),
		enabled: !!c && !!scenarioParams,
	});
	const dcf: DcfResult | undefined =
		scenario === "base" ? baseline.data : (scen.data ?? baseline.data);
	const cash = useQuery(qa.cashflow(c?.id ?? ""));

	const setSearch = (patch: Partial<Search>) =>
		navigate({
			search: (prev: Search) =>
				Object.fromEntries(
					Object.entries({ ...prev, ...patch }).filter(
						([, v]) => v !== undefined,
					),
				) as Search,
			replace: true,
			resetScroll: false,
		});

	if (!c || (baseline.isPending && cash.isPending)) {
		return (
			<div className="space-y-4" role="status" aria-label={t("Loading analysis", "Analyse wird geladen")}>
				<Skeleton className="h-40 w-full" />
				<Skeleton className="h-72 w-full" />
			</div>
		);
	}
	const noData =
		baseline.error instanceof AnalysisError &&
		baseline.error.status === 404 &&
		cash.error instanceof AnalysisError;
	if (noData) {
		return (
			<div className="space-y-6">
			<DataPendingNotice companyId={c.id} what={t("the figures for this analysis", "die Kennzahlen für diese Analyse")} />
			<Card className="p-0">
				<EmptyState
					icon={<Calculator className="size-5" aria-hidden="true" />}
					title={t("Not enough figures for an analysis yet", "Noch nicht genug Zahlen für eine Analyse")}
					body={t("A cash-flow analysis and DCF need standardised annual figures (revenue, operating profit, cash flows). They appear here once a report with financial data has been processed.", "Eine Cashflow-Analyse und ein DCF brauchen standardisierte Jahreszahlen (Umsatzerlöse, operatives Ergebnis, Cashflows). Sie erscheinen hier, sobald ein Bericht mit Finanzdaten verarbeitet ist.")}
					action={
						<Link
							to="/companies/$slug/financials"
							params={{ slug: c.slug }}
							className="text-link hover:underline"
						>
							{t("See what figures exist", "Vorhandene Zahlen ansehen")}
						</Link>
					}
				/>
			</Card>
			</div>
		);
	}

	return (
		<div className="space-y-10">
			<header className="max-w-[72ch]">
				<h2 className="text-xl font-semibold tracking-tight">
					{t("Valuation and cash-flow quality", "Bewertung und Cashflow-Qualität")}
				</h2>
				<p className="mt-2 text-muted-foreground">
					{t(
						"A teaching model built only on reported figures and public reference rates. Change the assumptions on the left; every result, chart and step below recalculates, and the URL keeps your inputs.",
						"Ein Lehrmodell allein auf Basis berichteter Zahlen und öffentlicher Referenzzinsen. Die Annahmen links ändern; jedes Ergebnis, jedes Diagramm und jeder Schritt unten wird neu berechnet, und die URL hält Ihre Eingaben fest.",
					)}
				</p>
			</header>

			<FairValueSection
				companyId={c.id}
				search={search}
				onChange={setSearch}
				live={dcf ?? null}
				baseline={baseline.data ?? null}
				userParams={userParams}
				scenario={scenario}
				busy={baseline.isFetching || scen.isFetching}
			/>

			{baseline.isError && !noData && (
				<p
					role="alert"
					className="rounded-md border-l-[3px] border-danger bg-danger-soft p-3 text-sm text-danger"
				>
					{baseline.error instanceof AnalysisError &&
					baseline.error.status === 422
						? baseline.error.message
						: t("The valuation could not be calculated right now.", "Die Bewertung kann gerade nicht berechnet werden.")}
				</p>
			)}

			{dcf && (
				<section
					aria-labelledby="dcf-h"
					className="grid gap-8 lg:grid-cols-[18rem_minmax(0,1fr)] [&>*]:min-w-0"
				>
					<h2 id="dcf-h" className="sr-only">
						{t("Discounted cash flow valuation", "Bewertung nach dem Discounted-Cashflow-Verfahren")}
					</h2>
					<Assumptions
						className="order-2 lg:order-1"
						key={JSON.stringify(userParams)}
						dcf={baseline.data ?? dcf}
						search={search}
						onChange={setSearch}
						scenario={scenario}
						onScenario={(s) => setSearch({ s: s === "base" ? undefined : s })}
						busy={baseline.isFetching || scen.isFetching}
					/>
					<div
						className="order-1 space-y-10 lg:order-2"
						aria-busy={baseline.isFetching || scen.isFetching}
					>
						<ResultHero dcf={dcf} scenario={scenario} />
						<MarketComparison dcf={dcf} />
						<BridgeChart
							steps={dcf.bridge}
							fmt={(v) => money(v, dcf.currency)}
							axisFmt={(v) => money(v, null, 1, 0)}
							caption={bridgeCaption(dcf, t)}
						/>
						<FcffChart
							history={dcf.history_fcff.map((h) => ({
								year: h.year,
								fcff: h.fcff,
							}))}
							forecast={dcf.base.rows.map((r) => ({
								year: r.year,
								fcff: r.fcff,
							}))}
							bear={baseline.data?.scenarios.bear.fcff}
							bull={baseline.data?.scenarios.bull.fcff}
							fmt={(v) => money(v, null)}
							scenarioLabel={scenario}
						/>
						<div className="space-y-10">
							<SensitivityHeatmap
								wacc={dcf.sensitivity.wacc}
								growth={dcf.sensitivity.terminal_growth}
								values={dcf.sensitivity.values}
								base={dcf.sensitivity.base}
								baseValue={metricValue(dcf)}
								fmt={metricFmt(dcf, true)}
								metricLabel={metricLabel(dcf, t)}
							/>
							{dcf.football_field.length > 0 && (
								<FootballField
									rows={dcf.football_field}
									current={metricValue(dcf)}
									fmt={metricFmt(dcf, true)}
									metricLabel={metricLabel(dcf, t)}
								/>
							)}
						</div>
						{dcf.notes.length > 0 && (
							<ul
								className="space-y-1.5 text-sm"
								aria-label={t("Notes on this valuation", "Hinweise zu dieser Bewertung")}
							>
								{dcf.notes.map((n) => (
									<li key={n} className="flex gap-2 text-muted-foreground">
										<TriangleAlert
											className="mt-0.5 size-4 shrink-0 text-warning"
											aria-hidden="true"
										/>
										{n}
									</li>
								))}
							</ul>
						)}
						<Trace dcf={dcf} />
					</div>
				</section>
			)}

			<CashSection
				cash={cash.data}
				loading={cash.isPending}
				failed={cash.isError}
			/>
			{c && (
				<div className="border-t pt-10">
					<OutlookSection companyId={c.id} />
				</div>
			)}
			{c && (
				<div className="border-t pt-10">
					<MultiplesHistory companyId={c.id} />
				</div>
			)}
		</div>
	);
}

const metricLabel = (d: DcfResult, t: T) =>
	d.metric === "per_share"
		? t("Value per share", "Wert je Aktie")
		: d.metric === "equity_value"
			? t("Equity value", "Eigenkapitalwert")
			: t("Enterprise value", "Unternehmenswert");
const metricValue = (d: DcfResult) =>
	d.metric === "per_share"
		? d.base.per_share
		: d.metric === "equity_value"
			? d.base.equity_value
			: d.base.enterprise_value;
const metricFmt =
	(d: DcfResult, short = false) =>
	(v: number) =>
		d.metric === "per_share"
			? short
				? fixed(v, 0)
				: perShare(v, d.currency)
			: money(v, short ? null : d.currency);
const bridgeCaption = (d: DcfResult, t: T) =>
	t(
		`Present value of the ${d.base.rows.length}-year forecast plus the terminal value gives the enterprise value; ${d.base.net_debt === null ? "net debt is unknown, so the bridge stops there" : "subtracting net debt, minorities and pensions gives the equity value"}. Terminal value is ${pct(d.base.implied.terminal_value_share_of_ev, 0)} of enterprise value.`,
		`Barwert der ${d.base.rows.length}-jährigen Prognose plus Endwert ergibt den Unternehmenswert; ${d.base.net_debt === null ? "die Nettoverschuldung ist unbekannt, daher endet die Überleitung dort" : "abzüglich Nettoverschuldung, Minderheiten und Pensionen ergibt sich der Eigenkapitalwert"}. Der Endwert macht ${pct(d.base.implied.terminal_value_share_of_ev, 0)} des Unternehmenswerts aus.`,
	);

function ResultHero({ dcf, scenario }: { dcf: DcfResult; scenario: Scenario }) {
	const t = useT();
	const v = metricValue(dcf);
	const big =
		dcf.metric === "per_share"
			? perShare(v, dcf.currency)
			: money(v, dcf.currency);
	const imp = dcf.base.implied;
	return (
		<div className="grid gap-6 border-b pb-8 md:grid-cols-[minmax(0,1fr)_auto] md:items-end">
			<div>
				<p className="text-sm text-muted-foreground">
					{t(
						`${metricLabel(dcf, t)}, ${scenario} case, fiscal year ${dcf.base_year} base`,
						`${metricLabel(dcf, t)}, Szenario ${scenario === "base" ? "Basis" : scenario === "bear" ? "Bear" : "Bull"}, Basis Geschäftsjahr ${dcf.base_year}`,
					)}
				</p>
				<p
					// as large as the page title, not larger: the hierarchy starts at the h1
					className="mt-1 font-mono text-headline leading-none font-medium tracking-tight tabular-nums"
					aria-live="polite"
				>
					{big}
				</p>
				<p className="mt-3 text-sm text-muted-foreground">
					{t("Enterprise value", "Unternehmenswert")} {money(dcf.base.enterprise_value, dcf.currency)} ·
					WACC {pct(dcf.wacc)} · {t("terminal growth", "Wachstum im Endwert")}{" "}
					{pct((dcf.inputs as Record<string, number>).terminal_growth)}
				</p>
			</div>
			<dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4 md:grid-cols-2">
				{[
					["EV / EBITDA", times(imp.ev_to_ebitda, 1)],
					[t("EV / revenue", "EV / Umsatz"), times(imp.ev_to_revenue, 1)],
					[t("P / E", "KGV"), times(imp.price_to_earnings, 1)],
					[t("P / book", "KBV"), times(imp.price_to_book, 1)],
				].map(([k, val]) => (
					<div key={k}>
						<dt className="text-muted-foreground">{k}</dt>
						<dd className="font-mono tabular-nums">{val}</dd>
					</div>
				))}
			</dl>
		</div>
	);
}

/** Model vs market: shown when the API compared the valuation with a price (user price or latest stored close). */
function MarketComparison({ dcf }: { dcf: DcfResult }) {
	const t = useT();
	const m = dcf.market;
	if (!m) return null;
	if (m.price == null) {
		return m.note ? (
			<p className="flex gap-2 text-sm text-muted-foreground" data-testid="market-note">
				<TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden="true" />
				{m.note}
			</p>
		) : null;
	}
	const up = m.upside;
	const de = dcf.assumptions.debt_to_equity as { kind?: string } | null;
	return (
		<section aria-labelledby="mkt-h" className="space-y-3 rounded-lg border p-4" data-testid="market-comparison">
			<div className="flex flex-wrap items-baseline justify-between gap-2">
				<h3 id="mkt-h" className="font-semibold">{t("Model vs market", "Modell und Markt")}</h3>
				<p className="text-xs text-muted-foreground">
					{m.source === "user"
						? t("Price entered by you (not stored).", "Von Ihnen eingegebener Kurs (nicht gespeichert).")
						: t(
								`Latest stored close ${m.date}${m.converted_from ? `, converted from ${m.converted_from} (${m.fx_basis})` : ""}. ${m.attribution ?? "Opt-in price provider"}; not exported.`,
								`Letzter gespeicherter Schlusskurs ${m.date}${m.converted_from ? `, umgerechnet aus ${m.converted_from} (${m.fx_basis})` : ""}. ${m.attribution ?? "Optionaler Kursanbieter"}; wird nicht exportiert.`,
							)}
				</p>
			</div>
			<dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-4">
				{[
					[t("Price", "Kurs"), perShare(m.price, dcf.currency)],
					[t("Model value per share", "Modellwert je Aktie"), m.value_per_share != null ? perShare(m.value_per_share, dcf.currency) : "—"],
					[t("Upside / downside", "Kurspotenzial"), up != null ? `${up >= 0 ? "+" : ""}${pct(up, 1)}` : "—"],
					[t("Market cap", "Marktkapitalisierung"), money(m.market_cap ?? null, dcf.currency)],
					[t("Market P / E", "KGV (Markt)"), times(m.pe ?? null, 1)],
					[t("Market EV / EBITDA", "EV / EBITDA (Markt)"), times(m.ev_ebitda ?? null, 1)],
					[t("Market P / book", "KBV (Markt)"), times(m.pb ?? null, 1)],
					[t("FCF yield", "FCF-Rendite"), m.fcf_yield != null ? pct(m.fcf_yield, 1) : "—"],
				].map(([k, val]) => (
					<div key={k}>
						<dt className="text-muted-foreground">{k}</dt>
						<dd className="font-mono tabular-nums">{val}</dd>
					</div>
				))}
			</dl>
			{de?.kind === "market" && (
				<p className="text-xs text-muted-foreground">{t("WACC weights use the market value of equity (market cap) instead of book equity.", "Die WACC-Gewichte verwenden den Marktwert des Eigenkapitals (Marktkapitalisierung) statt des Buchwerts.")}</p>
			)}
		</section>
	);
}

// ───────────────────────── assumptions panel ─────────────────────────

function Slider({
	id,
	label,
	value,
	min,
	max,
	step,
	onCommit,
	basis,
	format,
}: {
	id: string;
	label: string;
	value: number;
	min: number;
	max: number;
	step: number;
	onCommit: (v: number) => void;
	basis?: string;
	format: (v: number) => string;
}) {
	// the thumb position while the user moves it; null = show the value the server computed with
	const [local, setLocal] = useState<number | null>(null);
	// a new server value (result, scenario switch, reset) replaces the local one (adjusted during render, no effect)
	const [seen, setSeen] = useState(value);
	if (seen !== value) {
		setSeen(value);
		setLocal(null);
	}
	// commit from the event, debounced with a timer ref (as fair-value-chart does): it always commits the value
	// the user moved to, compared with the latest server value, never a stale start value from a remount
	const latest = useRef(value);
	latest.current = value;
	const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
	useEffect(() => () => clearTimeout(timer.current), []);
	const move = (n: number) => {
		setLocal(n);
		clearTimeout(timer.current);
		timer.current = setTimeout(() => {
			if (Math.abs(n - latest.current) > step / 2) onCommit(n);
			else setLocal(null);
		}, 350);
	};
	const shown = local ?? value;
	return (
		<div className="space-y-1.5">
			<div className="flex items-baseline justify-between gap-3">
				<Label htmlFor={id}>{label}</Label>
				<output htmlFor={id} className="font-mono text-sm tabular-nums">
					{format(shown)}
				</output>
			</div>
			<input
				id={id}
				type="range"
				min={min}
				max={max}
				step={step}
				name={id}
				value={shown}
				onChange={(e) => move(Number(e.target.value))}
				className="w-full accent-[var(--of-accent)]"
				aria-describedby={basis ? `${id}-b` : undefined}
			/>
			{basis && (
				<p id={`${id}-b`} className="text-xs text-muted-foreground">
					{basis}
				</p>
			)}
		</div>
	);
}

function Assumptions({
	dcf,
	search,
	onChange,
	scenario,
	onScenario,
	busy,
	className,
}: {
	dcf: DcfResult;
	search: Search;
	onChange: (p: Partial<Search>) => void;
	scenario: Scenario;
	onScenario: (s: Scenario) => void;
	busy: boolean;
	className?: string;
}) {
	const t = useT();
	const inp = dcf.inputs as Record<string, number>;
	const A = dcf.assumptions as Record<
		string,
		{ basis?: string; as_of?: string } | null
	>;
	const basis = (k: string) =>
		[A[k]?.basis, A[k]?.as_of ? t(`as of ${A[k]?.as_of}`, `Stand ${A[k]?.as_of}`) : null]
			.filter(Boolean)
			.join(", ");
	const [nd, setNd] = useState(
		search.nd !== undefined ? String(search.nd / 1e9) : "",
	);
	const edited = Object.keys(search).some((k) => k !== "s");
	return (
		<aside
			aria-label={t("Assumptions", "Annahmen")}
			className={`space-y-6 lg:sticky lg:top-[var(--of-sticky-top,calc(var(--of-layout-header)+3.75rem))] lg:self-start ${className ?? ""}`}
		>
			<fieldset className="space-y-2">
				<legend className="text-sm font-medium">{t("Scenario", "Szenario")}</legend>
				<ToggleGroup
					type="single"
					variant="outline"
					value={scenario}
					onValueChange={(v) => v && onScenario(v as Scenario)}
					aria-label={t("Scenario", "Szenario")}
				>
					<ToggleGroupItem value="bear">Bear</ToggleGroupItem>
					<ToggleGroupItem value="base">{t("Base", "Basis")}</ToggleGroupItem>
					<ToggleGroupItem value="bull">Bull</ToggleGroupItem>
				</ToggleGroup>
				<p className="text-xs text-muted-foreground">
					{t(
						"Bear and bull shift growth by ±3 pp, the target margin by ±2 pp, WACC by ∓1 pp and terminal growth by ±0.5 pp.",
						"Bear und Bull verschieben das Wachstum um ±3 Pp., die Zielmarge um ±2 Pp., die WACC um ∓1 Pp. und das Wachstum im Endwert um ±0,5 Pp.",
					)}
				</p>
			</fieldset>
			<div className="space-y-5">
				<Slider
					id="a-g"
					label={t("Revenue growth, first year", "Umsatzwachstum im ersten Jahr")}
					value={inp.growth_start}
					min={-0.2}
					max={0.4}
					step={0.0025}
					format={(v) => pct(v)}
					onCommit={(v) => onChange({ g: Number(v.toFixed(4)) })}
					basis={basis("growth_start")}
				/>
				<Slider
					id="a-m"
					label={t("EBIT margin, final year", "EBIT-Marge im letzten Jahr")}
					value={inp.margin_target}
					min={-0.1}
					max={0.6}
					step={0.0025}
					format={(v) => pct(v)}
					onCommit={(v) => onChange({ m: Number(v.toFixed(4)) })}
					basis={basis("margin_start")}
				/>
				<Slider
					id="a-tg"
					label={t("Terminal growth", "Wachstum im Endwert")}
					value={inp.terminal_growth}
					min={-0.01}
					max={0.04}
					step={0.0025}
					format={(v) => pct(v)}
					onCommit={(v) => onChange({ tg: Number(v.toFixed(4)) })}
					basis={basis("terminal_growth")}
				/>
				<Slider
					id="a-w"
					label="WACC"
					value={search.wacc ?? dcf.wacc}
					min={0.04}
					max={0.16}
					step={0.0025}
					format={(v) => pct(v)}
					onCommit={(v) => onChange({ wacc: Number(v.toFixed(4)) })}
					basis={
						search.wacc !== undefined
							? t("Your input (overrides the CAPM build-up)", "Ihre Eingabe (ersetzt die CAPM-Herleitung)")
							: `CAPM: ${t("risk-free", "risikofrei")} ${pct((A.risk_free as { value?: number } | null)?.value ?? null)}, ERP ${pct((A.erp as { value?: number } | null)?.value ?? null)}, β ${fixed(dcf.wacc_detail?.levered_beta ?? 0, 2)}`
					}
				/>
				<Slider
					id="a-y"
					label={t("Forecast years", "Prognosejahre")}
					value={inp.years}
					min={3}
					max={10}
					step={1}
					format={(v) => String(v)}
					onCommit={(v) => onChange({ years: v })}
				/>
				<div className="space-y-1.5">
					<Label htmlFor="a-nd">
						{t("Net debt override", "Nettoverschuldung vorgeben")} ({t("bn", "Mrd.")} {dcf.currency ?? ""})
					</Label>
					<div className="flex gap-2">
						<Input
							id="a-nd"
							name="net_debt"
							autoComplete="off"
							inputMode="decimal"
							value={nd}
							placeholder={
								dcf.base.net_debt === null
									? t("Unknown, e.g. 12.5…", "Unbekannt, z. B. 12.5 …")
									: (dcf.base.net_debt / 1e9).toFixed(1)
							}
							onChange={(e) => setNd(e.target.value)}
							aria-describedby="a-nd-b"
						/>
						<Button
							variant="outline"
							onClick={() =>
								onChange({
									nd:
										nd.trim() === "" || Number.isNaN(Number(nd))
											? undefined
											: Number(nd) * 1e9,
								})
							}
						>
							{t("Apply", "Anwenden")}
						</Button>
					</div>
					<p id="a-nd-b" className="text-xs text-muted-foreground">
						{t(
							"Negative = net cash. Default: total debt − cash from the latest balance sheet.",
							"Negativ = Nettoliquidität. Standard: Finanzverbindlichkeiten − liquide Mittel aus der letzten Bilanz.",
						)}
					</p>
				</div>
			</div>
			<div className="flex items-center gap-3">
				<Button
					variant="outline"
					disabled={!edited}
					onClick={() =>
						onChange({
							g: undefined,
							m: undefined,
							tg: undefined,
							wacc: undefined,
							years: undefined,
							nd: undefined,
						})
					}
				>
					<RotateCcw aria-hidden="true" />
					{t("Reset to defaults", "Auf Standardwerte zurücksetzen")}
				</Button>
				{busy && (
					<span className="text-xs text-muted-foreground" role="status">
						{t("Recalculating…", "Wird neu berechnet …")}
					</span>
				)}
			</div>
		</aside>
	);
}

// ───────────────────────── calculation trace ─────────────────────────

function Trace({ dcf }: { dcf: DcfResult }) {
	const t = useT();
	const fmtIn = (k: string, v: number | null) => {
		if (v === null || v === undefined) return "—";
		if (
			/^(rf|ERP|tax|g|WACC|growth|margin|E\/\(D\+E\)|D\/\(D\+E\)|kd|D\/E)$/.test(
				k,
			)
		)
			return k === "D/E" ? fixed(v, 2) : pct(v, 2);
		if (/β/.test(k)) return fixed(v, 2);
		if (k === "shares")
			return v.toLocaleString(numLocale(), { maximumFractionDigits: 0 });
		return money(v, null);
	};
	const fmtVal = (step: string, v: number | null) =>
		v === null
			? "—"
			: /beta|Cost|WACC/i.test(step) && Math.abs(v) < 5
				? step === "Levered beta"
					? fixed(v, 2)
					: pct(v, 2)
				: step === "Value per share"
					? perShare(v, dcf.currency)
					: money(v, dcf.currency);
	return (
		<details className="rounded-lg border bg-card">
			<summary className="cursor-pointer px-4 py-3 font-semibold">
				{t(`Show the full calculation (${dcf.trace.length} steps)`, `Vollständige Berechnung anzeigen (${dcf.trace.length} Schritte)`)}
			</summary>
			<div className="overflow-x-auto border-t">
				<table className="w-full text-sm">
					<caption className="sr-only">
						{t("Calculation trace with formulas, inputs and sources", "Rechenweg mit Formeln, Eingaben und Quellen")}
					</caption>
					<thead className="bg-muted">
						<tr>
							{[t("Step", "Schritt"), t("Formula", "Formel"), t("Inputs", "Eingaben"), t("Result", "Ergebnis"), t("Source", "Quelle")].map((h) => (
								<th
									key={h}
									scope="col"
									className="px-3 py-2 text-left font-medium text-muted-foreground"
								>
									{h}
								</th>
							))}
						</tr>
					</thead>
					<tbody className="divide-y">
						{dcf.trace.map((st) => (
							<tr key={st.step} className="align-top">
								<th
									scope="row"
									className="px-3 py-2 text-left font-medium whitespace-nowrap"
								>
									{st.label ?? st.step}
								</th>
								<td className="px-3 py-2 font-mono text-xs">{st.formula}</td>
								<td className="px-3 py-2 font-mono text-xs">
									{Object.entries(st.inputs).map(([k, v]) => (
										<div key={k}>
											{k} = {fmtIn(k, v)}
										</div>
									))}
								</td>
								<td className="px-3 py-2 text-right font-mono whitespace-nowrap">
									{fmtVal(st.step, st.value)}
								</td>
								<td className="px-3 py-2 text-xs">
									{st.sources.map((s, i) => (
										// biome-ignore lint/suspicious/noArrayIndexKey: sources have no stable id
										<div key={i} className="mb-1">
											{s.source_filing_id ? (
												<Link
													to="/filings/$id"
													params={{ id: s.source_filing_id }}
													className="text-link hover:underline"
												>
													{s.filing_title ?? t("Filing", "Veröffentlichung")}
													{s.page ? t(`, p. ${s.page}`, `, S. ${s.page}`) : ""}
												</Link>
											) : s.url ? (
												<a
													href={s.url}
													target="_blank"
													rel="noopener noreferrer"
													className="text-link hover:underline"
												>
													{s.basis ?? t("Reference", "Referenz")}
													{s.as_of ? ` (${s.as_of})` : ""}
												</a>
											) : (
												<span className="text-muted-foreground">
													{s.basis ??
														(s.kind === "user"
															? t("Your input", "Ihre Eingabe")
															: (s.line_item ?? ""))}
												</span>
											)}
											{s.concept && (
												<span className="ml-1 font-mono text-subtle">
													{s.concept}
												</span>
											)}
										</div>
									))}
								</td>
							</tr>
						))}
					</tbody>
				</table>
			</div>
		</details>
	);
}

// ───────────────────────── cash-flow section ─────────────────────────

function CashSection({
	cash,
	loading,
	failed,
}: {
	cash?: import("#/lib/analysis-api").CashAnalysis;
	loading: boolean;
	failed: boolean;
}) {
	const t = useT();
	if (loading) return <Skeleton className="h-64 w-full" />;
	if (failed || !cash) return null;
	const rows = cash.rows;
	const last = rows.at(-1);
	const ser = (k: keyof import("#/lib/analysis-api").CashRow) =>
		rows.map((r) => ({ year: r.fiscal_year, v: r[k] as number | null }));
	return (
		<section aria-labelledby="cf-h" className="space-y-8 border-t pt-10">
			<div className="max-w-[72ch]">
				<h2 id="cf-h" className="text-xl font-semibold tracking-tight">
					{t("Cash-flow quality", "Cashflow-Qualität")}
				</h2>
				<p className="mt-2 text-muted-foreground">
					{t(
						`Does reported profit turn into cash? Fiscal years ${cash.years[0]}–${cash.years.at(-1)}, oldest on the left.`,
						`Wird der ausgewiesene Gewinn zu Cash? Geschäftsjahre ${cash.years[0]}–${cash.years.at(-1)}, das älteste links.`,
					)}
				</p>
			</div>
			{cash.is_financial && (
				<p className="text-sm text-warning">
					{t(
						"Banks and insurers report cash flows differently; read these ratios with care.",
						"Banken und Versicherer weisen Cashflows anders aus; diese Kennzahlen mit Vorsicht lesen.",
					)}
				</p>
			)}
			<div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
				<KpiTile
					label={t("Free cash flow margin", "Free-Cashflow-Marge")}
					value={pct(last?.fcf_margin)}
					series={ser("fcf_margin")}
					fmt={(v) => pct(v)}
					hint={t("FCF / revenue", "FCF / Umsatz")}
				/>
				<KpiTile
					label={t("Capex / depreciation", "Investitionen / Abschreibungen")}
					value={times(last?.capex_to_da)}
					series={ser("capex_to_da")}
					fmt={(v) => times(v)}
					hint={t("Above 1× = growing asset base", "Über 1× = wachsendes Anlagevermögen")}
				/>
				<KpiTile
					label={t("Return on invested capital", "Rendite auf das investierte Kapital")}
					value={pct(last?.roic)}
					series={ser("roic")}
					fmt={(v) => pct(v)}
					hint={t("EBIT after tax / (equity + debt − cash)", "EBIT nach Steuern / (Eigenkapital + Finanzschulden − liquide Mittel)")}
				/>
				<KpiTile
					label={t("Accruals ratio", "Accruals-Quote")}
					value={pct(last?.accruals_ratio)}
					series={ser("accruals_ratio")}
					fmt={(v) => pct(v)}
					band={{
						from: cash.thresholds.accruals_high,
						to: 0.4,
						label: t(`Above ${pct(cash.thresholds.accruals_high, 0)}: earnings rely on non-cash items`, `Über ${pct(cash.thresholds.accruals_high, 0)}: das Ergebnis beruht auf nicht zahlungswirksamen Posten`),
					}}
					hint={t(`(net income − OCF) / avg. assets; shaded above ${pct(cash.thresholds.accruals_high, 0)}`, `(Jahresüberschuss − OCF) / durchschn. Bilanzsumme; schattiert über ${pct(cash.thresholds.accruals_high, 0)}`)}
				/>
			</div>
			<CashQualityCharts
				rows={rows.map((r) => ({
					year: r.fiscal_year,
					ni: r.net_income,
					ocf: r.operating_cash_flow,
					conv: r.cash_conversion,
				}))}
				fmt={(v) => money(v, null)}
				threshold={cash.thresholds.cash_conversion_low}
			/>
			{cash.flags.length > 0 ? (
				<ul className="space-y-2" aria-label={t("Findings", "Befunde")}>
					{cash.flags.map((f) => (
						<li key={f.code} className="flex gap-2 text-sm">
							<TriangleAlert
								className={
									f.severity === "warning"
										? "mt-0.5 size-4 shrink-0 text-warning"
										: "mt-0.5 size-4 shrink-0 text-info"
								}
								aria-hidden="true"
							/>
							<span>
								<span className="font-medium">
									{f.severity === "warning" ? t("Warning", "Warnung") : t("Note", "Hinweis")}:
								</span>{" "}
								{f.message}{" "}
								<span className="font-mono text-muted-foreground">
									({f.years.join(", ")})
								</span>
							</span>
						</li>
					))}
				</ul>
			) : (
				<p className="text-sm text-muted-foreground">
					{t("No warning signs on these checks.", "Keine Warnsignale bei diesen Prüfungen.")}
				</p>
			)}
		</section>
	);
}
