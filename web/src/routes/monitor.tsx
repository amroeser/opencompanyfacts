import { useQuery } from "@tanstack/react-query";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { Gauge } from "lucide-react";

import { EmptyState } from "#/components/of/data";
import { ScrollRegion } from "#/components/of/financial-table";
import { LineChart } from "#/components/of/line-chart";
import { Page } from "#/components/of/shell";
import { Button } from "#/components/ui/button";
import { Card } from "#/components/ui/card";
import { Label } from "#/components/ui/label";
import { Skeleton } from "#/components/ui/skeleton";
import { cn } from "#/lib/utils";
import { fmtMoney, fmtPct, fmtX, type Monitor, type MonitorRow, qv, type VError } from "#/lib/valuation-api";
import { numLocale, scale as scaleWord, tr, useT } from "#/lib/i18n";

type Search = { u?: string; cols?: "all" };

export const Route = createFileRoute("/monitor")({
	validateSearch: (s: Record<string, unknown>): Search => ({
		...(typeof s.u === "string" && /^(index|oics):[A-Z0-9.]{1,20}$/.test(s.u) ? { u: s.u } : {}),
		...(s.cols === "all" ? { cols: "all" as const } : {}),
	}),
	head: () => ({ meta: [{ title: tr("Valuation monitor · Open Company Facts", "Bewertungsmonitor · Open Company Facts") }] }),
	component: MonitorPage,
});

const COL: Record<string, { label: { en: string; de: string }; fmt: (v: number | null, cur: string | null) => string }> = {
	market_cap: { label: { en: "Market cap", de: "Marktkap." }, fmt: (v, c) => fmtMoney(v, c, 1) },
	enterprise_value: { label: { en: "EV", de: "EV" }, fmt: (v, c) => fmtMoney(v, c, 1) },
	sales_cagr_3y: { label: { en: "Sales CAGR 3y", de: "Umsatz-CAGR 3 J." }, fmt: (v) => fmtPct(v) },
	ebitda_cagr_3y: { label: { en: "EBITDA CAGR 3y", de: "EBITDA-CAGR 3 J." }, fmt: (v) => fmtPct(v) },
	ebitda_margin: { label: { en: "EBITDA margin", de: "EBITDA-Marge" }, fmt: (v) => fmtPct(v) },
	dividend_yield: { label: { en: "Div. yield", de: "Div.-Rendite" }, fmt: (v) => fmtPct(v) },
	leverage: { label: { en: "Net debt / EBITDA", de: "Nettoverschuldung / EBITDA" }, fmt: (v) => fmtX(v) },
	interest_cover: { label: { en: "Interest cover", de: "Zinsdeckung" }, fmt: (v) => fmtX(v) },
	p_ocf: { label: { en: "P / OCF", de: "Kurs / OCF" }, fmt: (v) => fmtX(v) },
	roe: { label: { en: "RoE", de: "EK-Rendite" }, fmt: (v) => fmtPct(v) },
	ev_sales: { label: { en: "EV / Sales", de: "EV / Umsatz" }, fmt: (v) => fmtX(v) },
	ev_ebitda: { label: { en: "EV / EBITDA", de: "EV / EBITDA" }, fmt: (v) => fmtX(v) },
	ev_ebit: { label: { en: "EV / EBIT", de: "EV / EBIT" }, fmt: (v) => fmtX(v) },
	pe: { label: { en: "P / E", de: "KGV" }, fmt: (v) => fmtX(v) },
};

/** Columns with money amounts: shown on one scale per column, the scale and the usual currency in the header. */
const MONEY = new Set(["market_cap", "enterprise_value"]);
/** A column more empty than this for the chosen universe is hidden until "Show all columns". */
const MAX_EMPTY = 0.8;

const SCALES: [number, "tn" | "bn" | "m" | ""][] = [
	[1e12, "tn"],
	[1e9, "bn"],
	[1e6, "m"],
	[1, ""],
];
/** Scale for a column from the median size of its values, so most cells read as e.g. "224.5" under "bn EUR". */
function scaleFor(vals: number[]): [number, "tn" | "bn" | "m" | ""] {
	const a = vals.map(Math.abs).sort((x, y) => x - y);
	const med = a[Math.floor(a.length / 2)] ?? 0;
	return SCALES.find(([d]) => med >= d) ?? [1, ""];
}
/** The currency most members report in. */
function mainCurrency(rows: MonitorRow[]): string | null {
	const n = new Map<string, number>();
	for (const r of rows) if (r.currency) n.set(r.currency, (n.get(r.currency) ?? 0) + 1);
	return [...n].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;
}

function MonitorPage() {
	const t = useT();
	const { u = "index:DAX", cols } = Route.useSearch();
	const navigate = useNavigate({ from: "/monitor" });
	const [kind, code] = u.split(":") as ["index" | "oics", string];
	const uni = useQuery(qv.universes());
	const m = useQuery(qv.monitor(kind, code));

	return (
		<Page>
			<header className="flex flex-wrap items-end justify-between gap-4">
				<div>
					<h1 className="font-display text-headline font-semibold">{t("Valuation monitor", "Bewertungsmonitor")}</h1>
					<p className="mt-2 max-w-[65ch] text-muted-foreground">
						{t(
							"Fundamentals and trading multiples for an index or a sector, with medians, ten years of median multiples and equally weighted performance. Price-based columns need the opt-in price provider.",
							"Fundamentaldaten und Handelsmultiplikatoren für einen Index oder einen Sektor, mit Medianen, zehn Jahren Median-Multiplikatoren und gleichgewichteter Wertentwicklung. Kursbasierte Spalten setzen den optionalen Kursanbieter voraus.",
						)}
					</p>
				</div>
				<div className="w-full max-w-xs space-y-1">
					<Label htmlFor="uni">{t("Universe", "Universum")}</Label>
					<select id="uni" name="universe" className="h-9 w-full rounded-md border border-input bg-background px-2 text-base md:text-sm text-foreground" value={u} onChange={(e) => navigate({ search: (p) => ({ ...p, u: e.target.value }), replace: true })}>
						<optgroup label={t("Indices", "Indizes")}>
							{(uni.data?.indices ?? [{ code: "DAX", name: "DAX", members: 0 }]).map((i) => (
								<option key={i.code} value={`index:${i.code}`}>
									{i.name} ({i.members})
								</option>
							))}
						</optgroup>
						<optgroup label={t("OICS sectors", "OICS-Sektoren")}>
							{uni.data?.sectors.map((s) => (
								<option key={s.code} value={`oics:${s.code}`}>
									{s.name} ({s.companies})
								</option>
							))}
						</optgroup>
					</select>
				</div>
			</header>

			{m.isPending ? (
				<div className="mt-8 space-y-3" role="status" aria-label={t("Loading monitor", "Monitor wird geladen")}>
					<Skeleton className="h-64 w-full" />
				</div>
			) : m.isError ? (
				<Card className="mt-8 p-0">
					<EmptyState icon={<Gauge className="size-5" aria-hidden="true" />} title={t("The monitor could not be loaded", "Der Monitor konnte nicht geladen werden")} body={(m.error as VError).message} />
				</Card>
			) : m.data.rows.length === 0 ? (
				<Card className="mt-8 p-0">
					<EmptyState icon={<Gauge className="size-5" aria-hidden="true" />} title={t("No members with standardised figures", "Keine Mitglieder mit standardisierten Zahlen")} body={t("Pick another index or sector.", "Einen anderen Index oder Sektor wählen.")} />
				</Card>
			) : (
				<div className="mt-8 space-y-10">
					<MembersTable data={m.data} showAll={cols === "all"} onShowAll={(v) => navigate({ search: (p) => ({ ...p, cols: v ? "all" : undefined }), replace: true, resetScroll: false })} />
					{(m.data.history.length > 0 || m.data.performance.length > 1) && (
						// The three small multiples share one grid, so none of them dwarfs the others.
						<section aria-label={t("Historical multiples and performance", "Historische Multiplikatoren und Wertentwicklung")} className="grid gap-8 md:grid-cols-2 xl:grid-cols-3">
							{m.data.history.length > 0 && (
								<>
									<LineChart title={t("Median EV / EBITDA at fiscal year end", "Median EV / EBITDA zum Geschäftsjahresende")} unit="x" points={m.data.history.filter((h) => h.ev_ebitda !== null).map((h) => [String(h.fiscal_year), h.ev_ebitda as number])} />
									<LineChart title={t("Median P / E at fiscal year end", "Median-KGV zum Geschäftsjahresende")} unit="x" points={m.data.history.filter((h) => h.pe !== null).map((h) => [String(h.fiscal_year), h.pe as number])} />
								</>
							)}
							{m.data.performance.length > 1 && (
								<LineChart title={t("Equally weighted performance, 12 months (start = 100)", "Gleichgewichtete Wertentwicklung, 12 Monate (Start = 100)")} unit="" points={m.data.performance.filter((p) => p.value !== null).map((p) => [p.month, p.value as number])} />
							)}
						</section>
					)}
					<ul className="list-disc space-y-1 pl-5 text-xs text-muted-foreground">
						{m.data.notes.map((n) => (
							<li key={n}>{n}</li>
						))}
					</ul>
				</div>
			)}
		</Page>
	);
}

function MembersTable({ data, showAll, onShowAll }: { data: Monitor; showAll: boolean; onShowAll: (v: boolean) => void }) {
	const t = useT();
	const n = data.rows.length;
	const sparse = data.columns.filter((c) => data.rows.filter((r) => r[c] === null || r[c] === undefined).length / n > MAX_EMPTY);
	const shown = showAll ? data.columns : data.columns.filter((c) => !sparse.includes(c));
	const cur = mainCurrency(data.rows);
	const scale = Object.fromEntries(
		data.columns.filter((c) => MONEY.has(c)).map((c) => [c, scaleFor(data.rows.map((r) => r[c]).filter((v): v is number => typeof v === "number"))]),
	) as Record<string, [number, "tn" | "bn" | "m" | ""]>;
	const cell = (c: string, v: number | null, rowCur: string | null) => {
		if (!MONEY.has(c)) return COL[c]?.fmt(v, rowCur) ?? "—";
		if (v === null || v === undefined) return "—";
		const [d] = scale[c];
		const num = (v / d).toLocaleString(numLocale(), { maximumFractionDigits: 1, minimumFractionDigits: d > 1 ? 1 : 0 });
		return rowCur && rowCur !== cur ? (
			<>
				{num}
				<span className="ml-1 text-xs text-muted-foreground">{rowCur}</span>
			</>
		) : (
			num
		);
	};
	const head = (c: string) => {
		const l = COL[c]?.label;
		const label = l ? t(l.en, l.de) : c;
		if (!MONEY.has(c)) return label;
		const unit = [scale[c]?.[1] ? scaleWord(scale[c][1] as "tn" | "bn" | "m") : "", cur].filter(Boolean).join("\u00a0");
		return (
			<>
				{label}
				{unit && <span className="block font-normal text-muted-foreground">{unit}</span>}
			</>
		);
	};
	return (
		<section aria-labelledby="monitor-members">
			<div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
				<h2 id="monitor-members" className="text-base font-semibold">
					{data.label}: {t(`${n} companies with figures`, `${n} Unternehmen mit Zahlen`)}
				</h2>
				{sparse.length > 0 && (
					<Button variant="ghost" size="sm" aria-pressed={showAll} onClick={() => onShowAll(!showAll)}>
						{showAll ? t("Hide mostly empty columns", "Weitgehend leere Spalten ausblenden") : t(`Show all columns (${sparse.length} mostly empty hidden)`, `Alle Spalten zeigen (${sparse.length} weitgehend leere ausgeblendet)`)}
					</Button>
				)}
			</div>
			{!data.prices_available && <p className="mt-1 text-sm text-warning">{t("No share prices for these members: market-based columns stay empty.", "Keine Aktienkurse für diese Mitglieder: marktbasierte Spalten bleiben leer.")}</p>}
			<ScrollRegion className="mt-3 overflow-hidden rounded-md border bg-card" label={t("Monitor table, scrolls sideways", "Monitortabelle, seitlich scrollbar")}>
				<table className="w-full text-sm">
					<caption className="sr-only">
						{t(
							`${data.label} valuation monitor. Amounts in ${cur ?? "each company’s currency"} unless marked otherwise.`,
							`Bewertungsmonitor ${data.label}. Beträge in ${cur ?? "der Währung des jeweiligen Unternehmens"}, sofern nicht anders gekennzeichnet.`,
						)}
					</caption>
					<thead className="bg-muted">
						<tr>
							<th scope="col" className="sticky left-0 z-10 min-w-[200px] bg-muted px-3 py-2 text-left align-bottom text-xs font-medium text-muted-foreground">
								{t("Company", "Unternehmen")}
							</th>
							<th scope="col" className="px-3 py-2 text-right align-bottom text-xs font-medium text-muted-foreground">FY</th>
							{shown.map((c) => (
								<th key={c} scope="col" className="px-3 py-2 text-right align-bottom text-xs font-medium text-muted-foreground">
									<span className="ml-auto block max-w-[11ch] text-balance">{head(c)}</span>
								</th>
							))}
						</tr>
					</thead>
					<tbody className="divide-y">
						<tr className="bg-muted/50 font-medium">
							<th scope="row" className="sticky left-0 z-10 bg-muted px-3 py-1.5 text-left">
								{t("Median", "Median")}
							</th>
							<td />
							{shown.map((c) => (
								<td key={c} className="px-3 py-1.5 text-right font-mono whitespace-nowrap tabular-nums">
									{MONEY.has(c) ? "—" : COL[c]?.fmt(data.aggregate[c]?.median ?? null, null)}
								</td>
							))}
						</tr>
						{data.rows.map((r) => (
							<tr key={r.company_id} className="group hover:bg-muted/50">
								<th scope="row" className="sticky left-0 z-10 bg-card px-3 py-1.5 text-left font-normal">
									<Link
										to="/companies/$slug/valuation"
										params={{ slug: r.slug }}
										title={r.name}
										className="block max-w-[16rem] truncate text-link underline-offset-2 hover:underline"
									>
										{r.name}
									</Link>
								</th>
								<td className="px-3 py-1.5 text-right font-mono whitespace-nowrap tabular-nums text-muted-foreground">{r.fiscal_year}</td>
								{shown.map((c) => (
									<td key={c} className={cn("px-3 py-1.5 text-right font-mono whitespace-nowrap tabular-nums", (r[c] === null || r[c] === undefined) && "text-subtle")}>
										{cell(c, r[c] as number | null, r.currency)}
									</td>
								))}
							</tr>
						))}
					</tbody>
				</table>
			</ScrollRegion>
		</section>
	);
}
