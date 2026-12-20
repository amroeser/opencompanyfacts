/** Fair value block at the top of the Analysis tab: chart, price input, margin of safety, reverse DCF. */
import { useQuery } from "@tanstack/react-query";
import { LineChart } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import {
	type DcfParams,
	type DcfResult,
	AnalysisError,
	parsePrices,
	pct,
	qa,
	qfv,
} from "#/lib/analysis-api";
import { Card } from "#/components/ui/card";
import { Input } from "#/components/ui/input";
import { Label } from "#/components/ui/label";
import { Skeleton } from "#/components/ui/skeleton";
import { EmptyState } from "#/components/of/data";
import {
	FairValueChart,
	FairValueTable,
	fmtMetric,
	type LivePoint,
	type RailSpec,
	SafetyGauge,
} from "#/components/of/fair-value-chart";
import { fixed } from "#/lib/format";
import { useT } from "#/lib/i18n";

type Scenario = "bear" | "base" | "bull";
type SearchPatch = Partial<{ tg: number; m: number; s: "bear" | "bull"; p: number }>;

export function FairValueSection({
	companyId,
	search,
	onChange,
	live,
	baseline,
	userParams,
	scenario,
	busy,
}: {
	companyId: string;
	search: { tg?: number; m?: number; wacc?: number; years?: number; p?: number };
	onChange: (patch: SearchPatch & Record<string, unknown>) => void;
	live: DcfResult | null;
	baseline: DcfResult | null;
	userParams: DcfParams;
	scenario: Scenario;
	busy?: boolean;
}) {
	const t = useT();
	// defaults (no overrides) anchor the rails' "default" marks and ranges
	const defaults = useQuery(qa.dcf(companyId, {}));
	const hist = useQuery(
		qfv.history(companyId, { terminal_growth: search.tg, margin_target: search.m, wacc: search.wacc, years: search.years }),
	);
	const [csv, setCsv] = useState("");
	// stored prices (opt-in provider), already converted to the reporting currency by the API; a pasted CSV always wins
	const stored = hist.data?.stored_prices ?? null;
	const storedLatest = stored?.latest?.price != null ? stored.latest : null;
	const prices = useMemo(() => {
		if (csv.trim()) return parsePrices(csv);
		return stored?.points ?? [];
	}, [csv, stored]);
	const feedUsable = !csv.trim() && prices.length > 0;
	// the price compared with the model: the user's price, else the latest stored close (automatically)
	const effectivePrice = search.p ?? (storedLatest?.price != null ? Math.round(storedLatest.price * 100) / 100 : undefined);
	const priceFromStore = search.p == null && effectivePrice != null;
	const [priceDraft, setPriceDraft] = useState(search.p ? String(search.p) : "");
	// the URL's price changed (link, Clear, back button): the field follows it (adjusted during render, no effect)
	const [seenP, setSeenP] = useState(search.p);
	if (seenP !== search.p) {
		setSeenP(search.p);
		setPriceDraft(search.p ? String(search.p) : "");
	}
	// today's date only after hydration: the server and the first client render must not differ by clock
	const [today, setToday] = useState<string | null>(null);
	useEffect(() => setToday(new Date().toISOString().slice(0, 10)), []);
	// a price per share only maps onto the model when it ends in a value per share: without net debt or a share count the
	// API answers 422, so say why here instead of sending a request that must fail
	const model = live ?? baseline;
	const perShare = model == null || model.metric === "per_share";
	const reverse = useQuery(qfv.reverse(companyId, perShare ? effectivePrice : undefined, userParams));

	const d0 = defaults.data;
	const rails: RailSpec[] = useMemo(() => {
		if (!d0) return [];
		const tg0 = Number(d0.inputs.terminal_growth ?? 0.02);
		const m0 = Number(d0.inputs.margin_target ?? 0.1);
		const tg = search.tg ?? tg0;
		const mm = search.m ?? m0;
		return [
			{ key: "tg", label: t("Terminal growth", "Ewiges Wachstum"), value: tg, min: -0.01, max: 0.04, step: 0.001, defaultValue: tg0 },
			{
				key: "m",
				label: t("Target margin", "Zielmarge"),
				value: mm,
				min: Math.max(-0.2, Math.round((m0 - 0.2) * 200) / 200),
				max: Math.min(0.7, Math.round((m0 + 0.2) * 200) / 200),
				step: 0.005,
				defaultValue: m0,
			},
		];
	}, [d0, search.tg, search.m, t]);

	const data = hist.data;
	const metric = data?.metric ?? null;
	const livePoint: LivePoint | null =
		live && baseline && metric && today && live.metric === metric
			? {
					date: today,
					base: pick(live, metric, "base"),
					bear: baseline.scenarios.bear?.[metric] ?? null,
					bull: baseline.scenarios.bull?.[metric] ?? null,
				}
			: null;
	const fairToday = livePoint?.[scenario] ?? livePoint?.base ?? null;

	if (hist.isPending) {
		return <Skeleton className="h-[420px] w-full" role="status" aria-label={t("Loading fair value history", "Verlauf des fairen Werts wird geladen")} />;
	}
	if (hist.isError || !data) {
		const notEnough = hist.error instanceof AnalysisError && hist.error.status === 404;
		return (
			<Card className="p-0">
				<EmptyState
					icon={<LineChart className="size-5" aria-hidden="true" />}
					title={notEnough ? t("No fair value history yet", "Noch kein Verlauf des fairen Werts") : t("The fair value history could not be loaded", "Der Verlauf des fairen Werts konnte nicht geladen werden")}
					body={
						notEnough
							? t("It needs annual figures from at least one report published in its own year. Companies covered only by a single PDF report show today's valuation below.", "Dafür sind Jahreszahlen aus mindestens einem Bericht nötig, der im selben Jahr veröffentlicht wurde. Für Unternehmen mit nur einem PDF-Bericht steht unten die heutige Bewertung.")
							: t("Try again in a moment; the valuation below still works.", "Bitte gleich erneut versuchen; die Bewertung unten funktioniert weiterhin.")
					}
				/>
			</Card>
		);
	}

	if (data.not_applicable) {
		return (
			<Card className="p-0">
				<EmptyState
					icon={<LineChart className="size-5" aria-hidden="true" />}
					title={t("No cash-flow valuation for this company", "Keine Cashflow-Bewertung für dieses Unternehmen")}
					body={data.not_applicable}
				/>
			</Card>
		);
	}

	const plotted = data.points.filter((p) => p.plotted);
	const first = plotted[0];
	const last = plotted[plotted.length - 1];

	return (
		<section aria-labelledby="fv-h" className="space-y-4">
			<div className="flex flex-wrap items-end justify-between gap-4">
				<div className="max-w-[64ch]">
					<h3 id="fv-h" className="text-lg font-semibold">
						{t("Fair value over time", "Fairer Wert im Zeitverlauf")}
					</h3>
					<p className="mt-1 text-sm text-muted-foreground">
						{t(
							"Each point repeats the valuation with only the figures published by that day and that day’s risk-free rate. Drag the two handles beside the chart (on small screens: the sliders below it) to change terminal growth and target margin for every point at once.",
							"Jeder Punkt wiederholt die Bewertung nur mit den bis zu diesem Tag veröffentlichten Zahlen und dem risikofreien Zins dieses Tages. Mit den beiden Reglern neben dem Diagramm (auf kleinen Bildschirmen: den Schiebereglern darunter) ändern sich ewiges Wachstum und Zielmarge für alle Punkte zugleich.",
						)}
					</p>
				</div>
				{/* the scenario has one control, beside the inputs; this only says which one the chart highlights */}
				<p className="text-sm text-muted-foreground">
					{t("Highlighted: ", "Hervorgehoben: ")}
					<span className="font-medium text-foreground">{scenario.charAt(0).toUpperCase() + scenario.slice(1)}</span>
					{t(" case", "-Case")}
				</p>
			</div>

			<figure className="m-0 rounded-lg border bg-card p-3 sm:p-4">
				<FairValueChart
					data={data}
					live={livePoint}
					prices={prices}
					userPrice={effectivePrice}
					scenario={scenario}
					rails={rails}
					onRailCommit={(k, v) => onChange(k === "tg" ? { tg: +v.toFixed(4) } : { m: +v.toFixed(4) })}
					busy={busy || hist.isFetching}
				/>
				{/* same state as the in-chart handles, for small screens and anyone who prefers plain sliders */}
				{rails.length > 0 && (
					<div className="mt-3 grid gap-4 min-[600px]:hidden sm:grid-cols-2">
						{rails.map((r) => (
							<div key={r.key} className="space-y-1">
								<div className="flex justify-between text-sm">
									<Label htmlFor={`fv-${r.key}`}>{r.label}</Label>
									<output htmlFor={`fv-${r.key}`} className="font-mono">
										{pct(r.value, 1)}
									</output>
								</div>
								<input
									id={`fv-${r.key}`}
									type="range"
									min={r.min}
									max={r.max}
									step={r.step}
									value={r.value}
									onChange={(e) => {
										const v = Number(e.target.value);
										onChange(r.key === "tg" ? { tg: v } : { m: v });
									}}
									className="w-full accent-[var(--of-accent)]"
								/>
							</div>
						))}
					</div>
				)}
				<figcaption className="mt-3 text-sm text-muted-foreground">
					{first && last ? (
						t(
							`Base-case fair value ${data.metric === "per_share" ? "per share" : ""} moved from ${fmtMetric(first.base, metric, data.currency)} (FY${first.fiscal_year}) to ${fmtMetric(last.base, metric, data.currency)} (FY${last.fiscal_year}). The band is the bear to bull range; the ring is today’s value with your inputs.`,
							`Der faire Wert${data.metric === "per_share" ? " je Aktie" : ""} im Base-Case veränderte sich von ${fmtMetric(first.base, metric, data.currency)} (FY${first.fiscal_year}) auf ${fmtMetric(last.base, metric, data.currency)} (FY${last.fiscal_year}). Das Band zeigt die Spanne von Bear- bis Bull-Case; der Ring ist der heutige Wert mit Ihren Eingaben.`,
						)
					) : (
						t("Point-in-time fair values.", "Faire Werte zum jeweiligen Stichtag.")
					)}{" "}
					{data.splits.length > 0 &&
						t(
							`Per-share values are adjusted for ${data.splits.map((s) => `a ${s.ratio}-for-1 split between FY${s.between[0]} and FY${s.between[1]}`).join(", ")}.`,
							`Werte je Aktie sind bereinigt um ${data.splits.map((s) => `einen Aktiensplit ${s.ratio}:1 zwischen FY${s.between[0]} und FY${s.between[1]}`).join(", ")}.`,
						)}{" "}
					{t(
						"Equity risk premium and industry beta are today’s values for every point.",
						"Marktrisikoprämie und Branchenbeta sind für jeden Punkt die heutigen Werte.",
					)}
				</figcaption>
				<details className="mt-3">
					<summary className="cursor-pointer text-sm text-link">{t("Show data", "Daten anzeigen")}</summary>
					<div className="mt-3">
						<FairValueTable data={data} />
					</div>
				</details>
			</figure>

			<div className="mt-6 grid items-start gap-4 lg:grid-cols-2 [&>*]:min-w-0">
				<Card className="gap-3 p-5">
					<h4 className="font-semibold">{t("Compare with a price", "Mit einem Kurs vergleichen")}</h4>
					<form
						className="flex flex-wrap items-end gap-2"
						onSubmit={(e) => {
							e.preventDefault();
							const v = Number(priceDraft.replace(",", "."));
							onChange({ p: Number.isFinite(v) && v > 0 ? v : undefined });
						}}
					>
						<div className="space-y-1">
							<Label htmlFor="fv-price">
								{t("Price", "Kurs")} {data.metric === "per_share" ? t("per share", "je Aktie") : ""} ({data.currency ?? t("currency", "Währung")})
							</Label>
							<Input
								id="fv-price"
								name="price"
								autoComplete="off"
								inputMode="decimal"
								value={priceDraft}
								onChange={(e) => setPriceDraft(e.target.value)}
								placeholder={t("e.g. 640…", "z. B. 640…")}
								className="w-40"
								aria-describedby="fv-price-note"
							/>
						</div>
						<button type="submit" className="h-9 rounded-md border px-3 text-sm hover:bg-muted">
							{t("Compare", "Vergleichen")}
						</button>
						{search.p && (
							<button type="button" className="h-9 px-2 text-sm text-link hover:underline" onClick={() => onChange({ p: undefined })}>
								{t("Clear", "Zurücksetzen")}
							</button>
						)}
					</form>
					<p id="fv-price-note" className="text-xs text-muted-foreground" data-testid="fv-price-note">
						{priceFromStore && storedLatest
							? t(`Compared with the latest stored close: ${effectivePrice == null ? "" : fixed(effectivePrice, 2)} ${data.currency ?? ""} on ${storedLatest.date}`, `Verglichen mit dem letzten gespeicherten Schlusskurs: ${effectivePrice == null ? "" : fixed(effectivePrice, 2)} ${data.currency ?? ""} am ${storedLatest.date}`) +
								(storedLatest.converted_from ? t(` (converted from ${storedLatest.converted_from}, ${storedLatest.fx_basis})`, ` (umgerechnet aus ${storedLatest.converted_from}, ${storedLatest.fx_basis})`) : "") +
								t(`. ${storedLatest.attribution ?? "Opt-in price provider"}; not exported. Enter a price to override.`, `. ${storedLatest.attribution ?? "Optionaler Kursanbieter"}; nicht exportiert. Zum Überschreiben einen Kurs eingeben.`)
							: search.p
								? t("Your price. It stays in the link and your browser; nothing is stored.", "Ihr Kurs. Er bleibt im Link und in Ihrem Browser; nichts wird gespeichert.")
								: stored?.latest?.note
									? `${stored.latest.note}`
									: t("No stored price for this company. Enter a price; it stays in the link and your browser.", "Kein gespeicherter Kurs für dieses Unternehmen. Geben Sie einen Kurs ein; er bleibt im Link und in Ihrem Browser.")}
						{feedUsable && t(" The weekly close is plotted as a dotted line; paste a CSV below to compare with your own series.", " Der wöchentliche Schlusskurs ist gepunktet eingezeichnet; zum Vergleich mit einer eigenen Reihe unten eine CSV einfügen.")}
					</p>
					{effectivePrice != null && fairToday != null && metric === "per_share" && (
						<SafetyGauge fair={fairToday} price={effectivePrice} metric={metric} currency={data.currency} />
					)}
					<details>
						<summary className="cursor-pointer text-sm text-link">{t("Paste a price history (date,price)", "Kursverlauf einfügen (Datum,Kurs)")}</summary>
						<Label htmlFor="fv-csv" className="sr-only">
							{t("Price history as CSV", "Kursverlauf als CSV")}
						</Label>
						<textarea
							id="fv-csv"
							name="price_history"
							spellCheck={false}
							value={csv}
							onChange={(e) => setCsv(e.target.value)}
							rows={4}
							placeholder={"2024-12-31,612.30\n2025-06-30,598.10"}
							className="mt-2 w-full rounded-md border border-input bg-background p-2 font-mono text-xs"
						/>
						<p className="text-xs text-muted-foreground" aria-live="polite">
							{csv.trim() && prices.length
								? t(`${prices.length} prices plotted as a dotted line.`, `${prices.length} Kurse gepunktet eingezeichnet.`)
								: t("One date and price per line; ISO dates (YYYY-MM-DD).", "Ein Datum und ein Kurs je Zeile; ISO-Datum (JJJJ-MM-TT).")}
						</p>
					</details>
				</Card>

				<Card className="gap-3 p-5" aria-live="polite">
					<h4 className="font-semibold">{t("What the price implies", "Was der Kurs unterstellt")}</h4>
					{effectivePrice == null ? (
						<p className="text-sm text-muted-foreground">
							{t(
								"Enter a price to see the revenue growth (or target margin) the market would need to believe, with every other input unchanged.",
								"Geben Sie einen Kurs ein, um zu sehen, welches Umsatzwachstum (oder welche Zielmarge) der Markt bei sonst unveränderten Annahmen unterstellt.",
							)}
						</p>
					) : !perShare ? (
						<p className="text-sm text-muted-foreground">
							{model?.metric === "enterprise_value"
								? t("Net debt is unknown for this company, so a share price cannot be translated into an enterprise value. Enter net debt in the assumptions to compare.", "Die Nettoverschuldung dieses Unternehmens ist unbekannt, daher lässt sich ein Aktienkurs nicht in einen Unternehmenswert umrechnen. Für den Vergleich die Nettoverschuldung in den Annahmen eintragen.")
								: t("No share count is reported, so a price per share cannot be compared with the model's equity value.", "Es ist keine Aktienzahl berichtet, daher lässt sich ein Kurs je Aktie nicht mit dem Eigenkapitalwert des Modells vergleichen.")}
						</p>
					) : reverse.isPending ? (
						<Skeleton className="h-16 w-full" />
					) : reverse.isError ? (
						<p className="text-sm text-danger">{reverse.error instanceof AnalysisError ? reverse.error.message : t("The reverse DCF could not be calculated.", "Der Reverse-DCF konnte nicht berechnet werden.")}</p>
					) : reverse.data ? (
						<>
							{reverse.data.implied.growth_start?.status === "solved" && (
								<p className="text-2xl font-semibold tracking-tight">
									{pct(reverse.data.implied.growth_start.value, 1)}
									<span className="ml-2 text-sm font-normal text-muted-foreground">
										{t(`starting revenue growth for ${reverse.data.years} years`, `anfängliches Umsatzwachstum für ${reverse.data.years} Jahre`)}
									</span>
								</p>
							)}
							<p className="text-sm">{reverse.data.explanation}</p>
							<p className="text-xs text-muted-foreground">
								{t(
									`WACC ${pct(reverse.data.wacc)}, terminal growth ${pct(reverse.data.terminal_growth)}. Solved by bisection; out-of-range prices are reported, not forced.`,
									`WACC ${pct(reverse.data.wacc)}, ewiges Wachstum ${pct(reverse.data.terminal_growth)}. Gelöst per Bisektion; Kurse außerhalb des Bereichs werden gemeldet, nicht erzwungen.`,
								)}
							</p>
						</>
					) : null}
				</Card>
			</div>
		</section>
	);
}

function pick(d: DcfResult, metric: "per_share" | "equity_value" | "enterprise_value", _k: "base") {
	return d.base[metric] ?? null;
}
