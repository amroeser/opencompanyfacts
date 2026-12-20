import { useQuery } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { Calculator, TriangleAlert } from "lucide-react";
import { useMemo, useState } from "react";

import { useCompany } from "#/components/of/company-sections";
import { EmptyState } from "#/components/of/data";
import { ValuationFootball } from "#/components/of/valuation-charts";
import { Button } from "#/components/ui/button";
import { Card } from "#/components/ui/card";
import { Input } from "#/components/ui/input";
import { Label } from "#/components/ui/label";
import { Skeleton } from "#/components/ui/skeleton";
import { fixed } from "#/lib/format";
import { numLocale, type T, tr, useT } from "#/lib/i18n";
import { cn } from "#/lib/utils";
import { ToggleGroup, ToggleGroupItem } from "#/components/ui/toggle-group";
import {
	type Bench,
	fmtMoney,
	fmtNum,
	fmtPct,
	fmtX,
	qv,
	type VError,
	type Workbench,
	type WorkbenchInput,
} from "#/lib/valuation-api";
import { MultiplesHistory } from "#/components/of/multiples-history";
import { useUnsavedGuard } from "#/lib/unsaved-guard";

type Method = "overview" | "dcf" | "idw" | "eva" | "multiples" | "sotp" | "model";
const METHODS: { v: Method; label: { en: string; de: string } }[] = [
	{ v: "overview", label: { en: "Overview", de: "Überblick" } },
	{ v: "dcf", label: { en: "DCF / FTE", de: "DCF / FTE" } },
	{ v: "idw", label: { en: "IDW Ertragswert", de: "IDW-Ertragswert" } },
	{ v: "eva", label: { en: "EVA", de: "EVA" } },
	{ v: "multiples", label: { en: "Multiples", de: "Multiplikatoren" } },
	{ v: "sotp", label: { en: "Sum of the parts", de: "Sum of the Parts" } },
	{ v: "model", label: { en: "Forecast model", de: "Prognosemodell" } },
];

// the method tab lives in the URL: a link opens it, Back returns to the one before
type Search = { method?: Exclude<Method, "overview"> };
export const Route = createFileRoute("/companies/$slug/valuation")({
	head: () => ({ meta: [{ title: tr("Valuation · Open Company Facts", "Bewertung · Open Company Facts") }] }),
	validateSearch: (s: Record<string, unknown>): Search => {
		const m = METHODS.find((x) => x.v === s.method && x.v !== "overview");
		return m ? { method: m.v as Search["method"] } : {};
	},
	component: ValuationPage,
});

const numOrU = (s: string): number | undefined => {
	if (s.trim() === "") return undefined;
	const n = Number(s.replace(",", "."));
	return Number.isFinite(n) ? n : undefined;
};
/** the computed default as a field placeholder: plain digits, as one would type them */
const dflt = (v: number | null | undefined) =>
	v == null || !Number.isFinite(v) ? undefined : String(Number(v.toFixed(2)));
const pctOrU = (s: string) => {
	const n = numOrU(s);
	return n === undefined ? undefined : n / 100;
};

function ValuationPage() {
	const t = useT();
	const { company } = useCompany();
	const [input, setInput] = useState<WorkbenchInput>({});
	const method: Method = Route.useSearch().method ?? "overview";
	const navigate = Route.useNavigate();
	const setMethod = (m: Method) =>
		navigate({ search: m === "overview" ? {} : { method: m }, resetScroll: false });
	// Reset remounts the inputs, so their fields start from the defaults again
	const [resetN, setResetN] = useState(0);
	const wb = useQuery(qv.workbench(company?.id ?? "", input));

	if (!company || wb.isPending)
		return (
			<div className="space-y-4" role="status" aria-label={t("Loading valuation", "Bewertung wird geladen")}>
				<Skeleton className="h-8 w-72" />
				<Skeleton className="h-64 w-full" />
			</div>
		);
	if (wb.isError) {
		const e = wb.error as VError;
		return (
			<Card className="p-0">
				<EmptyState
					icon={<Calculator className="size-5" aria-hidden="true" />}
					title={e.status === 404 ? t("No figures to value yet", "Noch keine Zahlen für eine Bewertung") : t("The valuation could not be computed", "Die Bewertung konnte nicht berechnet werden")}
					body={e.message}
				/>
			</Card>
		);
	}
	const d = wb.data;
	const unit = d.football_field.unit;
	const cur = d.currency;
	const fv = (v: number) => (unit === "per_share" ? `${fmtNum(v)} ${cur ?? ""}` : fmtMoney(v, cur));
	return (
		<div className="space-y-8">
			<header className="flex flex-wrap items-end justify-between gap-4">
				<div>
					<h2 className="font-display text-lg font-semibold text-balance">{t("Standards-based valuation", "Bewertung nach Standards")}</h2>
					<p className="mt-1 max-w-[70ch] text-sm text-muted-foreground">
						{t(
							`Methods and disclosures follow the DVFA valuation guideline (2018), the DVFA research principles and IDW S 1. Every input shows its basis; change any of them on the left. Base year FY${d.base_year}, valuation date ${d.valuation_date}.`,
							`Methoden und Angaben folgen der DVFA-Bewertungsrichtlinie (2018), den DVFA-Grundsätzen für Research und IDW S 1. Jede Annahme nennt ihre Grundlage; links lässt sich jede ändern. Basisjahr FY${d.base_year}, Bewertungsstichtag ${d.valuation_date}.`,
						)}
					</p>
				</div>
				<div className="text-right text-sm">
					{d.price ? (
						<>
							<div className="font-mono">
								{fmtNum(d.price.close)} {d.price.currency}
							</div>
							<div className="text-xs text-muted-foreground">{t(`price on ${d.price.date} (opt-in provider)`, `Kurs vom ${d.price.date} (optionaler Anbieter)`)}</div>
						</>
					) : (
						<div className="text-xs text-muted-foreground">{t("No share price in this instance", "Kein Aktienkurs in dieser Instanz")}</div>
					)}
				</div>
			</header>
			{d.notes.length > 0 && (
				<ul className="space-y-1 rounded-md border border-warning/40 bg-warning-soft p-3 text-sm">
					{d.notes.map((n) => (
						<li key={n} className="flex gap-2">
							<TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
							{n}
						</li>
					))}
				</ul>
			)}
			<div className="grid gap-8 lg:grid-cols-[300px_minmax(0,1fr)]">
				<div className="order-2 lg:order-1">
					<InputsPanel
						key={resetN}
						d={d}
						input={input}
						onApply={setInput}
						onReset={() => {
							setInput({});
							setResetN((n) => n + 1);
						}}
					/>
				</div>
				<div className="order-1 min-w-0 space-y-8 lg:order-2">
					<ToggleGroup type="single" variant="outline" value={method} onValueChange={(v) => v && setMethod(v as Method)} aria-label={t("Method", "Methode")}>
						{METHODS.map((m) => (
							<ToggleGroupItem key={m.v} value={m.v}>
								{t(m.label.en, m.label.de)}
							</ToggleGroupItem>
						))}
					</ToggleGroup>
					{method === "overview" && <Overview d={d} fv={fv} />}
					{method === "dcf" && <DcfPanel d={d} fv={fv} />}
					{method === "idw" && <IdwPanel d={d} fv={fv} />}
					{method === "eva" && <EvaPanel d={d} />}
					{method === "multiples" && <MultiplesPanel d={d} onRemove={(id) => setInput((s) => ({ ...s, remove_peers: [...(s.remove_peers ?? []), id] }))} />}
					{method === "multiples" && company && <MultiplesHistory companyId={company.id} />}
					{method === "sotp" && <SotpPanel d={d} input={input} onApply={setInput} fv={fv} />}
					{method === "model" && <ModelPanel d={d} />}
				</div>
			</div>
			<p className="text-xs text-muted-foreground">{t("Standards and studies: ", "Standards und Studien: ")}{d.standards.join(" · ")}. {t("Teaching tool, no investment advice.", "Lehrwerkzeug, keine Anlageberatung.")}</p>
		</div>
	);
}

/* ───────── inputs ───────── */

/** `placeholder` shows the value used when the field stays empty, so an empty field never reads as "nothing" */
function Field({ id, label, hint, value, onChange, suffix, placeholder }: { id: string; label: string; hint?: string; value: string; onChange: (v: string) => void; suffix?: string; placeholder?: string }) {
	return (
		<div className="space-y-1">
			<Label htmlFor={id}>{label}</Label>
			{/* the unit sits inside the field, so fields with and without a unit share one right edge */}
			<div className="relative">
				<Input
					id={id}
					name={id}
					inputMode="decimal"
					autoComplete="off"
					spellCheck={false}
					value={value}
					onChange={(e) => onChange(e.target.value)}
					placeholder={placeholder}
					aria-describedby={hint ? `${id}-h` : undefined}
					className={cn("font-mono", suffix && "pr-8")}
				/>
				{suffix && (
					<span className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-sm text-muted-foreground" aria-hidden="true">
						{suffix}
					</span>
				)}
			</div>
			{hint && (
				<p id={`${id}-h`} className="text-xs text-muted-foreground">
					{hint}
				</p>
			)}
		</div>
	);
}

function InputsPanel({ d, input, onApply, onReset }: { d: Workbench; input: WorkbenchInput; onApply: (i: WorkbenchInput) => void; onReset: () => void }) {
	const t = useT();
	const c = d.cost_of_capital;
	const [f, setF] = useState({
		tg: input.terminal_growth !== undefined ? String(input.terminal_growth * 100) : "",
		tgr: input.terminal_growth_rationale ?? "",
		rf: input.risk_free !== undefined ? String(input.risk_free * 100) : "",
		mrp: input.mrp !== undefined ? String(input.mrp * 100) : "",
		beta: input.beta !== undefined ? String(input.beta) : "",
		de: input.target_de !== undefined ? String(input.target_de) : "",
		low: input.chosen_low !== undefined ? String(input.chosen_low) : "",
		high: input.chosen_high !== undefined ? String(input.chosen_high) : "",
		why: input.rationale ?? "",
	});
	const [betaSrc, setBetaSrc] = useState(input.beta_source ?? "");
	const [mm, setMm] = useState(input.multiple_method ?? "median");
	const [personal, setPersonal] = useState(input.personal_taxes ?? true);
	const [legal, setLegal] = useState(input.legal_compensation ?? false);
	const [nd, setNd] = useState<Record<string, boolean>>(
		Object.fromEntries([...d.net_debt.items, ...d.net_debt.equity_bridge].map((i) => [i.code, i.included])),
	);
	const set = (k: keyof typeof f) => (v: string) => setF((s) => ({ ...s, [k]: v }));
	// typed but not recalculated yet: asked before leaving the page (another tab, another site)
	const form = JSON.stringify([f, betaSrc, mm, personal, legal, nd]);
	const [clean, setClean] = useState(form);
	useUnsavedGuard(form !== clean);
	const apply = () => {
		setClean(form);
		onApply({
			...input,
			terminal_growth: pctOrU(f.tg),
			terminal_growth_rationale: f.tgr || undefined,
			risk_free: pctOrU(f.rf),
			mrp: pctOrU(f.mrp),
			beta: numOrU(f.beta),
			target_de: numOrU(f.de),
			beta_source: (betaSrc || undefined) as WorkbenchInput["beta_source"],
			multiple_method: mm as WorkbenchInput["multiple_method"],
			personal_taxes: personal,
			legal_compensation: legal,
			net_debt_include: nd,
			chosen_low: numOrU(f.low),
			chosen_high: numOrU(f.high),
			rationale: f.why || undefined,
		});
	};
	return (
		<form
			className="space-y-5 lg:sticky lg:top-[var(--of-sticky-top,calc(var(--of-layout-header)+3.75rem))] lg:self-start"
			aria-label={t("Valuation inputs", "Bewertungsannahmen")}
			onSubmit={(e) => {
				e.preventDefault();
				apply();
			}}
		>
			<fieldset className="space-y-3">
				<legend className="caps mb-2">{t("Cost of capital", "Kapitalkosten")}</legend>
				<Field id="rf" label={t("Risk-free rate", "Risikoloser Zins")} suffix="%" value={f.rf} onChange={set("rf")} placeholder={dflt(c.risk_free.value * 100)} hint={t(`Default ${fmtPct(c.risk_free.value, 2)}: ${c.risk_free.basis}`, `Vorgabe ${fmtPct(c.risk_free.value, 2)}: ${c.risk_free.basis}`)} />
				<Field id="mrp" label={t("Market risk premium", "Marktrisikoprämie")} suffix="%" value={f.mrp} onChange={set("mrp")} placeholder={dflt(c.mrp.value * 100)} hint={t(`Default ${fmtPct(c.mrp.value, 2)}: ${c.mrp.basis}`, `Vorgabe ${fmtPct(c.mrp.value, 2)}: ${c.mrp.basis}`)} />
				<div className="space-y-1">
					<Label htmlFor="bsrc">{t("Beta source", "Beta-Quelle")}</Label>
					<select id="bsrc" className="h-9 w-full rounded-md border border-input bg-background px-2 text-sm" value={betaSrc} onChange={(e) => setBetaSrc(e.target.value as typeof betaSrc)}>
						<option value="">{t("Automatic", "Automatisch")} ({c.beta.source_choice})</option>
						<option value="own">{t("Own regression (Blume)", "Eigene Regression (Blume)")}</option>
						<option value="peers">{t("Peer median, relevered", "Median der Peergroup, relevered")}</option>
						<option value="damodaran">{t("Damodaran industry beta", "Branchenbeta nach Damodaran")}</option>
					</select>
				</div>
				<Field id="beta" label={t("Levered beta (override)", "Levered Beta (überschreiben)")} value={f.beta} onChange={set("beta")} placeholder={dflt(c.beta.value)} hint={t(`Now ${fmtNum(c.beta.value)}: ${c.beta.basis}`, `Derzeit ${fmtNum(c.beta.value)}: ${c.beta.basis}`)} />
				<Field id="de" label={t("Target debt / equity", "Ziel-Verschuldungsgrad (FK/EK)")} value={f.de} onChange={set("de")} placeholder={dflt(c.debt_to_equity)} hint={t(`Now ${fmtNum(c.debt_to_equity)} (${c.weights.basis})`, `Derzeit ${fmtNum(c.debt_to_equity)} (${c.weights.basis})`)} />
			</fieldset>
			<fieldset className="space-y-3">
				<legend className="caps mb-2">{t("Terminal value", "Endwert")}</legend>
				<Field id="tg" label={t("Terminal growth", "Wachstum im Endwert")} suffix="%" value={f.tg} onChange={set("tg")} placeholder={d.dcf ? dflt(d.dcf.terminal_growth.value * 100) : undefined} hint={d.dcf ? t(`Now ${fmtPct(d.dcf.terminal_growth.value)}`, `Derzeit ${fmtPct(d.dcf.terminal_growth.value)}`) : undefined} />
				<div className="space-y-1">
					<Label htmlFor="tgr">{t("Why this growth rate? (DVFA 6.2.5)", "Warum diese Wachstumsrate? (DVFA 6.2.5)")}</Label>
					<textarea id="tgr" name="tgr" className="min-h-16 w-full rounded-md border border-input bg-background p-2 text-sm" value={f.tgr} onChange={(e) => set("tgr")(e.target.value)} />
				</div>
			</fieldset>
			<fieldset className="space-y-2">
				<legend className="caps mb-2">{t("Net debt items", "Posten der Nettofinanzverschuldung")}</legend>
				{[...d.net_debt.items, ...d.net_debt.equity_bridge].map((i) => (
					<label key={i.code} className="flex min-h-6 items-start gap-2 text-sm">
						<input type="checkbox" className="mt-0.5" checked={!!nd[i.code]} disabled={i.value === null} onChange={(e) => setNd((s) => ({ ...s, [i.code]: e.target.checked }))} />
						<span>
							{i.label} <span className="font-mono text-xs text-muted-foreground">{fmtMoney(i.value, d.currency)}</span>
						</span>
					</label>
				))}
			</fieldset>
			<fieldset className="space-y-3">
				<legend className="caps mb-2">{t("Methods", "Methoden")}</legend>
				<div className="space-y-1">
					<Label htmlFor="mm">{t("Central measure for multiples", "Lagemaß für Multiplikatoren")}</Label>
					<select id="mm" className="h-9 w-full rounded-md border border-input bg-background px-2 text-sm" value={mm} onChange={(e) => setMm(e.target.value as typeof mm)}>
						<option value="median">{t("Median", "Median")}</option>
						<option value="mean">{t("Mean", "Mittelwert")}</option>
						<option value="trimmed">{t("Trimmed mean (10%)", "Getrimmter Mittelwert (10 %)")}</option>
						<option value="iqr">{t("Mean without outliers (1.5 × IQR)", "Mittelwert ohne Ausreißer (1,5 × IQR)")}</option>
					</select>
				</div>
				<label className="flex min-h-6 items-center gap-2 text-sm">
					<input type="checkbox" checked={personal} onChange={(e) => setPersonal(e.target.checked)} /> {t("IDW: personal taxes (Tax-CAPM)", "IDW: persönliche Steuern (Tax-CAPM)")}
				</label>
				<label className="flex min-h-6 items-center gap-2 text-sm">
					<input type="checkbox" checked={legal} onChange={(e) => setLegal(e.target.checked)} /> {t("IDW: market price as floor (legal compensation)", "IDW: Börsenkurs als Untergrenze (gesetzliche Abfindung)")}
				</label>
			</fieldset>
			<fieldset className="space-y-3">
				<legend className="caps mb-2">{t("Your chosen value (DVFA 3.3)", "Ihr gewählter Wert (DVFA 3.3)")}</legend>
				<div className="grid grid-cols-2 gap-2">
					<Field id="lo" label={t("Low", "Untergrenze")} value={f.low} onChange={set("low")} />
					<Field id="hi" label={t("High", "Obergrenze")} value={f.high} onChange={set("high")} />
				</div>
				<div className="space-y-1">
					<Label htmlFor="why">{t("Rationale", "Begründung")}</Label>
					<textarea id="why" name="why" className="min-h-20 w-full rounded-md border border-input bg-background p-2 text-sm" value={f.why} onChange={(e) => set("why")(e.target.value)} />
				</div>
			</fieldset>
			<div className="flex gap-2">
				<Button type="submit">{t("Recalculate", "Neu berechnen")}</Button>
				<Button type="button" variant="ghost" onClick={onReset}>
					{t("Reset", "Zurücksetzen")}
				</Button>
			</div>
		</form>
	);
}

/* ───────── panels ───────── */

const Warn = () => <TriangleAlert className="mt-0.5 size-3.5 shrink-0 text-warning" aria-hidden="true" />;

function Panel({ title, children, ref_ }: { title: string; children: React.ReactNode; ref_?: string }) {
	return (
		<section className="space-y-3" aria-label={title}>
			<div className="flex flex-wrap items-baseline justify-between gap-2">
				<h3 className="text-base font-semibold tracking-tight">{title}</h3>
				{ref_ && <span className="text-xs text-muted-foreground">{ref_}</span>}
			</div>
			{children}
		</section>
	);
}

function KV({ rows }: { rows: [string, React.ReactNode, string?][] }) {
	return (
		<dl className="divide-y rounded-md border text-sm">
			{rows.map(([k, v, note]) => (
				<div key={k} className="grid gap-1 px-3 py-2 sm:grid-cols-[200px_minmax(0,1fr)]">
					<dt className="text-muted-foreground">{k}</dt>
					<dd>
						<span className="font-mono">{v}</span>
						{note && <span className="block text-xs text-muted-foreground">{note}</span>}
					</dd>
				</div>
			))}
		</dl>
	);
}

/** Columns after the first are figures (right, mono, never wrapped) unless listed in `text` (left, sans, may wrap). */
function Table({ head, rows, caption, text = [] }: { head: string[]; rows: React.ReactNode[][]; caption: string; text?: number[] }) {
	return (
		<div className="overflow-x-auto rounded-md border" role="region" aria-label={caption} tabIndex={0}>
			<table className="w-full text-sm">
				<caption className="sr-only">{caption}</caption>
				<thead className="bg-muted">
					<tr>
						{head.map((h, i) => (
							<th key={h} scope="col" className={`px-3 py-2 font-medium ${i && !text.includes(i) ? "text-right" : "text-left"}`}>
								{h}
							</th>
						))}
					</tr>
				</thead>
				<tbody className="divide-y">
					{rows.map((r, ri) => (
						// biome-ignore lint/suspicious/noArrayIndexKey: static rows
						<tr key={ri}>
							{r.map((c, i) =>
								i === 0 ? (
									<th key="h" scope="row" className="px-3 py-1.5 text-left font-normal">
										{c}
									</th>
								) : (
									// biome-ignore lint/suspicious/noArrayIndexKey: fixed columns
									<td key={i} className={text.includes(i) ? "px-3 py-1.5 text-left text-xs text-muted-foreground" : "whitespace-nowrap px-3 py-1.5 text-right font-mono tabular-nums"}>
										{c}
									</td>
								),
							)}
						</tr>
					))}
				</tbody>
			</table>
		</div>
	);
}

function Overview({ d, fv }: { d: Workbench; fv: (v: number) => string }) {
	const t = useT();
	const ff = d.football_field;
	return (
		<div className="space-y-8">
			<ValuationFootball
				ranges={ff.ranges}
				chosen={ff.chosen}
				price={ff.unit === "per_share" && d.price ? d.price.close : null}
				fmt={fv}
				tickFmt={(v) => (Math.abs(v) >= 1e6 ? fmtMoney(v, null, 0) : v.toLocaleString(numLocale(), { maximumFractionDigits: 0 }))}
				unitLabel={ff.unit === "per_share" ? t("Value per share", "Wert je Aktie") : t("Equity value", "Eigenkapitalwert")}
			/>
			<ul className="space-y-1 text-sm">
				<Check ok={ff.dvfa_two_methods} text={t("At least two independent valuation methods (DVFA research principles 3.3)", "Mindestens zwei unabhängige Bewertungsverfahren (DVFA-Grundsätze für Research 3.3)")} />
				<Check ok={!!ff.chosen && !ff.chosen.rationale_missing} text={t("Chosen value or range marked, with a rationale", "Gewählter Wert oder Wertebereich markiert, mit Begründung")} />
				<Check ok={d.multiples.peer_count >= 5} text={t(`Peer group of at least 5 (${d.multiples.peer_count} with a market value)`, `Peergroup mit mindestens 5 Unternehmen (${d.multiples.peer_count} mit Marktwert)`)} />
			</ul>
			<CocPanel d={d} />
			<NetDebtPanel d={d} />
		</div>
	);
}

function Check({ ok, text }: { ok: boolean; text: string }) {
	const t = useT();
	return (
		<li className="flex items-start gap-2">
			<span className={`mt-0.5 rounded-sm px-1.5 text-xs ${ok ? "bg-success-soft text-success" : "bg-warning-soft text-warning"}`}>{ok ? t("Done", "Erfüllt") : t("Open", "Offen")}</span>
			{text}
		</li>
	);
}

function CocPanel({ d }: { d: Workbench }) {
	const t = useT();
	const c = d.cost_of_capital;
	return (
		<Panel title={t("Cost of capital", "Kapitalkosten")} ref_={t("DVFA guideline 6.2", "DVFA-Richtlinie 6.2")}>
			<KV
				rows={[
					[t("Risk-free rate", "Risikoloser Zins"), fmtPct(c.risk_free.value, 2), `${c.risk_free.basis}${c.risk_free.as_of ? `, ${c.risk_free.as_of}` : ""} · ${c.risk_free.type}`],
					[t("Market risk premium", "Marktrisikoprämie"), fmtPct(c.mrp.value, 2), `${c.mrp.basis} · ${c.mrp.type}`],
					["Beta", fmtNum(c.beta.value), `${c.beta.kind}: ${c.beta.basis}`],
					[t("Cost of equity", "Eigenkapitalkosten"), fmtPct(c.cost_of_equity, 2), t("risk-free + beta × MRP (CAPM)", "risikoloser Zins + Beta × MRP (CAPM)")],
					[t("Cost of debt", "Fremdkapitalkosten"), t(`${fmtPct(c.cost_of_debt.pre_tax, 2)} pre-tax · ${fmtPct(c.cost_of_debt.after_tax, 2)} after tax`, `${fmtPct(c.cost_of_debt.pre_tax, 2)} vor Steuern · ${fmtPct(c.cost_of_debt.after_tax, 2)} nach Steuern`), `${c.cost_of_debt.basis}. ${c.cost_of_debt.non_interest_bearing}`],
					[t("Weights", "Gewichte"), t(`E ${fmtPct(c.weights.equity, 0)} · D ${fmtPct(c.weights.debt, 0)}`, `EK ${fmtPct(c.weights.equity, 0)} · FK ${fmtPct(c.weights.debt, 0)}`), c.weights.basis],
					["WACC", fmtPct(c.wacc, 2), c.approach],
				]}
			/>
			<BenchTable rows={d.benchmarks.rows} sector={d.benchmarks.kpmg_sector} />
		</Panel>
	);
}

const BENCH_LABEL = (t: T): Record<string, string> => ({
	wacc: "WACC",
	risk_free: t("Risk-free rate", "Risikoloser Zins"),
	mrp: t("Market risk premium", "Marktrisikoprämie"),
	beta_levered: t("Levered beta", "Levered Beta"),
	cost_of_debt: t("Cost of debt", "Fremdkapitalkosten"),
	terminal_growth: t("Terminal growth", "Wachstum im Endwert"),
});

function BenchTable({ rows, sector }: { rows: Bench[]; sector: string | null }) {
	const t = useT();
	const f = (k: string, v: number) => (k === "beta_levered" ? fmtNum(v) : fmtPct(v, 1));
	return (
		<div className="space-y-2">
			<h4 className="text-sm font-medium">{t("Benchmarks: KPMG Cost of Capital Study 2024", "Vergleichswerte: KPMG Kapitalkostenstudie 2024")}{sector ? ` (${sector})` : ""} {t("and IDW FAUB", "und IDW FAUB")}</h4>
			<Table
				caption={t("Inputs compared with benchmarks", "Annahmen im Vergleich mit Vergleichswerten")}
				head={[t("Input", "Annahme"), t("Yours", "Ihr Wert"), t("Benchmark", "Vergleichswert"), t("Band", "Bandbreite"), t("Status", "Status")]}
				rows={rows.map((r) => [
					BENCH_LABEL(t)[r.input] ?? r.input,
					f(r.input, r.value),
					f(r.input, r.benchmark),
					`${f(r.input, r.low)} – ${f(r.input, r.high)}`,
					<span key="s" className={r.status === "ok" ? "text-success" : "text-warning"}>
						{r.status === "ok" ? t("within", "im Rahmen") : t("justify", "begründen")}
					</span>,
				])}
			/>
			<ul className="space-y-1 text-xs text-muted-foreground">
				{rows
					.filter((r) => r.note)
					.map((r) => (
						<li key={r.input} className="flex gap-1.5"><Warn />{r.note}</li>
					))}
			</ul>
		</div>
	);
}

function NetDebtPanel({ d }: { d: Workbench }) {
	const t = useT();
	const n = d.net_debt;
	return (
		<Panel title={t("Net debt bridge", "Überleitung der Nettofinanzverschuldung")} ref_={t("DVFA guideline 5 and 6.1.3", "DVFA-Richtlinie 5 und 6.1.3")}>
			<p className="text-sm text-muted-foreground">
				{n.as_of} · {n.basis}
			</p>
			<Table
				caption={t("Net debt items", "Posten der Nettofinanzverschuldung")}
				head={[t("Item", "Posten"), d.currency ? t(`Value, ${d.currency}`, `Wert, ${d.currency}`) : t("Value", "Wert"), t("Sign", "Vorzeichen"), t("Included", "Einbezogen"), t("Source", "Quelle")]}
				text={[4]}
				rows={[...n.items, ...n.equity_bridge].map((i) => [
					i.label,
					fmtMoney(i.value, null),
					i.sign.replace("-", "\u2212"),
					i.included ? t("yes", "ja") : t("no", "nein"),
					<SourceCell key="src" s={i.source} />,
				])}
			/>
			<p className="text-sm">
				{t("Net debt: ", "Nettofinanzverschuldung: ")}<span className="font-mono">{fmtMoney(n.net_debt, d.currency)}</span>
				{n.note && <span className="block text-xs text-muted-foreground">{n.note}</span>}
			</p>
		</Panel>
	);
}

/** "10-K · FY2026, p. 41": the form code from the filing title, with the full title on hover */
function SourceCell({ s }: { s?: { filing_title?: string; page?: number | null; fiscal_year?: number; basis?: string } | null }) {
	const t = useT();
	if (!s?.filing_title) return <>{s?.basis ?? "—"}</>;
	const form = s.filing_title.match(/\(([^)]+)\)/)?.[1];
	const short = form ? [form, s.fiscal_year ? `FY${s.fiscal_year}` : null].filter(Boolean).join(" · ") : s.filing_title;
	return <span title={s.filing_title}>{short}{s.page ? t(`, p. ${s.page}`, `, S. ${s.page}`) : ""}</span>;
}

function DcfPanel({ d, fv }: { d: Workbench; fv: (v: number) => string }) {
	const t = useT();
	if (!d.dcf) return <p className="text-sm text-muted-foreground">{t("The DCF needs the forecast model, which could not be built for this company.", "Das DCF-Verfahren braucht das Prognosemodell, das sich für dieses Unternehmen nicht aufstellen ließ.")}</p>;
	const e = d.dcf.entity;
	return (
		<div className="space-y-8">
			<Panel title={t("Entity DCF (WACC)", "Entity-DCF (WACC)")} ref_={t("DVFA guideline 6.1.3", "DVFA-Richtlinie 6.1.3")}>
				<KV
					rows={[
						[t("Enterprise value", "Unternehmenswert (EV)"), fmtMoney(e.enterprise_value, d.currency)],
						[t("Equity value", "Eigenkapitalwert"), fmtMoney(e.equity_value, d.currency), t("EV − net debt − minorities + non-operating assets", "EV − Nettofinanzverschuldung − Minderheiten + nicht betriebsnotwendiges Vermögen")],
						[t("Per share", "Je Aktie"), e.per_share != null ? fv(e.per_share) : "—"],
						[t("Terminal value share of EV", "Anteil des Endwerts am EV"), fmtPct(e.terminal_value_share), t("DVFA 6.2.5 asks to disclose it", "nach DVFA 6.2.5 offenzulegen")],
						[t("Terminal growth", "Wachstum im Endwert"), fmtPct(d.dcf.terminal_growth.value), d.dcf.terminal_growth.rationale],
					]}
				/>
				<Table caption={t("Discounted FCFF", "Diskontierter FCFF")} head={[t("Year", "Jahr"), "FCFF", "WACC", t("Present value", "Barwert")]} rows={e.rows.map((r) => [r.year, fmtMoney(r.fcff, d.currency), fmtPct(r.wacc, 2), fmtMoney(r.pv, d.currency)])} />
				{d.dcf.flags.map((f) => (
					<p key={f} className="flex gap-1.5 text-sm text-warning">
						<Warn />
						{f}
					</p>
				))}
			</Panel>
			<Panel title={t("Flow to equity", "Flow to Equity")} ref_={t("DVFA guideline 6.1.2", "DVFA-Richtlinie 6.1.2")}>
				<KV
					rows={[
						[t("Equity value", "Eigenkapitalwert"), fmtMoney(d.dcf.fte.equity_value, d.currency), t("FCFE = net income + D&A − capex − ΔNWC + net borrowing", "FCFE = Jahresüberschuss + Abschreibungen − Investitionen − ΔNWC + Nettokreditaufnahme")],
						[t("Per share", "Je Aktie"), d.dcf.fte.per_share != null ? fv(d.dcf.fte.per_share) : "—"],
						[t("Cost of equity", "Eigenkapitalkosten"), fmtPct(d.dcf.fte.cost_of_equity, 2)],
						[t("Terminal value share", "Anteil des Endwerts"), fmtPct(d.dcf.fte.terminal_value_share)],
					]}
				/>
			</Panel>
		</div>
	);
}

function IdwPanel({ d, fv }: { d: Workbench; fv: (v: number) => string }) {
	const t = useT();
	const i = d.idw;
	if (!i) return <p className="text-sm text-muted-foreground">{t("The Ertragswert needs the forecast model.", "Der Ertragswert braucht das Prognosemodell.")}</p>;
	if (i.error) return <p className="text-sm text-warning">{i.error}</p>;
	return (
		<Panel title={t("IDW S 1 Ertragswert (capitalised earnings value)", "Ertragswert nach IDW S 1")} ref_="IDW S 1 i.d.F. 2008">
			{i.base_rate ? (
				<KV
					rows={[
						["Basiszinssatz", fmtPct(i.base_rate.rounded, 2), t(`${fmtPct(i.base_rate.unrounded, 3)} unrounded, rounded to ${i.base_rate.rounding}; average ${i.base_rate.from} – ${i.base_rate.to} (${i.base_rate.days} days)`, `${fmtPct(i.base_rate.unrounded, 3)} ungerundet, gerundet auf ${i.base_rate.rounding}; Durchschnitt ${i.base_rate.from} – ${i.base_rate.to} (${i.base_rate.days} Tage)`)],
						[t("Spot rates", "Kassazinsen"), t(`10y ${fmtPct(i.base_rate.spot_10y, 2)} · 30y ${fmtPct(i.base_rate.spot_30y, 2)}`, `10 J. ${fmtPct(i.base_rate.spot_10y, 2)} · 30 J. ${fmtPct(i.base_rate.spot_30y, 2)}`), i.base_rate.source],
					]}
				/>
			) : (
				<p className="text-sm text-muted-foreground">{i.base_rate_error ?? t("Base rate from the risk-free rate (non-EUR company).", "Basiszins aus dem risikolosen Zins (Unternehmen außerhalb des Euroraums).")}</p>
			)}
			<KV
				rows={[
					[t("Cost of equity", "Eigenkapitalkosten"), fmtPct(i.cost_of_equity?.k, 2), i.cost_of_equity?.formula],
					["MRP", fmtPct(i.inputs?.mrp, 2), t(`IDW FAUB range ${fmtPct(i.inputs?.mrp_range[0])} – ${fmtPct(i.inputs?.mrp_range[1])}`, `Bandbreite IDW FAUB ${fmtPct(i.inputs?.mrp_range[0])} – ${fmtPct(i.inputs?.mrp_range[1])}`)],
					[t("Growth deduction", "Wachstumsabschlag"), fmtPct(i.inputs?.growth_deduction)],
					["Ertragswert", fmtMoney(i.value, d.currency)],
					[t("Per share", "Je Aktie"), i.per_share != null ? fv(i.per_share) : "—"],
					[t("Terminal share", "Anteil der ewigen Rente"), fmtPct(i.terminal?.share_of_value)],
				]}
			/>
			<Table
				caption={t("Flows to owners", "Zuflüsse an die Anteilseigner")}
				head={[t("Year", "Jahr"), t("Earnings", "Ergebnis"), t("Dividends", "Ausschüttungen"), t("Attributed", "Zugerechnet"), t("Flow to owners", "Zufluss an Anteilseigner"), t("Present value", "Barwert")]}
				rows={(i.rows ?? []).map((r) => [r.year, fmtMoney(r.earnings, d.currency), fmtMoney(r.dividends, d.currency), fmtMoney(r.attributed, d.currency), fmtMoney(r.flow_to_owners, d.currency), fmtMoney(r.pv, d.currency)])}
			/>
			<h4 className="text-sm font-medium">{t("Lower-bound checks", "Prüfung der Wertuntergrenzen")}</h4>
			<ul className="space-y-2 text-sm">
				{(i.lower_bound_checks ?? []).map((c) => (
					<li key={c.check}>
						<span className="font-medium">{c.check}</span>: <span className="font-mono">{fmtMoney(c.value, d.currency)}</span> {c.binding ? t("(binding)", "(maßgeblich)") : c.exceeds_value ? t("(above the value, not applied)", "(über dem Wert, nicht angewandt)") : ""}
						<span className="block text-xs text-muted-foreground">{c.explanation}</span>
					</li>
				))}
			</ul>
			<ul className="list-disc space-y-1 pl-5 text-xs text-muted-foreground">
				{(i.simplifications ?? []).map((s) => (
					<li key={s}>{s}</li>
				))}
			</ul>
		</Panel>
	);
}

function EvaPanel({ d }: { d: Workbench }) {
	const t = useT();
	const e = d.eva;
	if (!e) return <p className="text-sm text-muted-foreground">{t("Economic profit needs the forecast model and a known net debt.", "Der Economic Profit braucht das Prognosemodell und eine bekannte Nettofinanzverschuldung.")}</p>;
	return (
		<Panel title={t("Economic profit (EVA)", "Economic Profit (EVA)")} ref_={t("DVFA guideline 7", "DVFA-Richtlinie 7")}>
			<KV
				rows={[
					[t("Invested capital (start)", "Investiertes Kapital (Anfang)"), fmtMoney(e.invested_capital_0, d.currency)],
					[t("Enterprise value", "Unternehmenswert (EV)"), fmtMoney(e.enterprise_value, d.currency), t("invested capital + PV of economic profit", "investiertes Kapital + Barwert des Economic Profit")],
					[t("Equity value", "Eigenkapitalwert"), fmtMoney(e.equity_value, d.currency)],
				]}
			/>
			<Table
				caption={t("Economic profit by year", "Economic Profit nach Jahren")}
				head={[t("Year", "Jahr"), "NOPAT", t("Invested capital", "Investiertes Kapital"), "ROIC", t("Economic profit", "Economic Profit"), t("PV", "Barwert")]}
				rows={e.rows.map((r) => [r.year, fmtMoney(r.nopat, d.currency), fmtMoney(r.invested_capital_open, d.currency), fmtPct(r.roic), fmtMoney(r.economic_profit, d.currency), fmtMoney(r.pv, d.currency)])}
			/>
			<h4 className="text-sm font-medium">{t("Conversions", "Anpassungen")}</h4>
			<ul className="list-disc space-y-1 pl-5 text-sm">
				{e.conversions.map((c) => (
					<li key={c.item}>
						<span className="font-medium">{c.item}</span>: {c.treatment}
					</li>
				))}
			</ul>
		</Panel>
	);
}

function MultiplesPanel({ d, onRemove }: { d: Workbench; onRemove: (id: string) => void }) {
	const t = useT();
	const m = d.multiples;
	const keys = Object.keys(m.labels);
	return (
		<Panel title={t("Trading multiples", "Börsenmultiplikatoren")} ref_={t("DVFA guideline 2–4", "DVFA-Richtlinie 2–4")}>
			<p className="text-sm text-muted-foreground">
				{t(
					`Peers: ${m.peer_basis}. Central measure: ${m.central_measure}. Forecast years ${m.forecast_years.join(" and ")} (${m.forecast_rule}).`,
					`Peergroup: ${m.peer_basis}. Lagemaß: ${m.central_measure}. Prognosejahre ${m.forecast_years.join(" und ")} (${m.forecast_rule}).`,
				)}
			</p>
			{m.note && <p className="flex gap-1.5 text-sm text-warning"><Warn />{m.note}</p>}
			{m.peer_reason && <p className="flex gap-1.5 text-sm text-warning"><Warn />{m.peer_reason}</p>}
			{m.closest_comparable && <p className="text-sm">{t("Closest comparable: ", "Am besten vergleichbar: ")}{m.closest_comparable.peer}</p>}
			<Table
				caption={t("Peer group", "Peergroup")}
				head={[t("Peer", "Vergleichsunternehmen"), ...keys.map((k) => m.labels[k]), t("Comparability", "Vergleichbarkeit"), ""]}
				rows={m.peers.map((p) => [
					`${p.name} (${p.country_code ?? "?"})`,
					...keys.map((k) => fmtX(p.multiples[k])),
					<span key="c" className="block min-w-48 text-left font-sans text-xs text-muted-foreground">
						{p.comparability}
						{p.note ? ` · ${p.note}` : ""}
						{p.price_date ? t(` · price ${p.price_date}`, ` · Kurs ${p.price_date}`) : ""}
					</span>,
					<Button key="r" size="sm" variant="ghost" onClick={() => onRemove(p.company_id)} aria-label={t(`Remove ${p.name} from the peer group`, `${p.name} aus der Peergroup entfernen`)}>
						{t("Remove", "Entfernen")}
					</Button>,
				])}
			/>
			<Table
				caption={t("Aggregated multiples and implied values", "Aggregierte Multiplikatoren und implizite Werte")}
				head={[t("Multiple", "Multiplikator"), t("Central (LTM)", "Lagemaß (LTM)"), "n", t("Implied per share (LTM)", "Implizit je Aktie (LTM)"), ...m.forecast_years.map((y) => t(`Implied ${y}`, `Implizit ${y}`)), t("Excluded", "Ausgeschlossen")]}
				rows={keys.map((k) => [
					m.labels[k],
					fmtX(m.aggregate[k].value),
					m.aggregate[k].n,
					fmtNum(m.implied[k].ltm.per_share),
					...m.forecast_years.map((y) => fmtNum(m.implied[k][String(y)]?.per_share)),
					<span key="x" className="block text-left font-sans text-xs text-muted-foreground">
						{m.aggregate[k].excluded.map((x) => `${x.peer}: ${x.reason}`).join("; ") || "—"}
					</span>,
				])}
			/>
			<p className="text-xs text-muted-foreground">{m.forward_note}</p>
		</Panel>
	);
}

function SotpPanel({ d, input, onApply, fv }: { d: Workbench; input: WorkbenchInput; onApply: (i: WorkbenchInput) => void; fv: (v: number) => string }) {
	const t = useT();
	const [segs, setSegs] = useState(input.segments?.length ? input.segments : [{ name: "Segment A", multiple: undefined, value_of_metric: undefined }]);
	return (
		<Panel title={t("Sum of the parts", "Sum of the Parts")} ref_={t("DVFA guideline 1", "DVFA-Richtlinie 1")}>
			<p className="text-sm text-muted-foreground">{t("No segment figures are standardised in this instance. Enter each segment's metric (e.g. EBITDA from the segment note) and the multiple you apply.", "In dieser Instanz sind keine Segmentzahlen standardisiert. Für jedes Segment die Bezugsgröße (z. B. EBITDA aus der Segmentberichterstattung) und den angesetzten Multiplikator eingeben.")}</p>
			{segs.map((s, i) => (
				// biome-ignore lint/suspicious/noArrayIndexKey: editable list
				<div key={i} className="grid gap-2 sm:grid-cols-3">
					<Field id={`sn${i}`} label={t("Segment", "Segment")} value={s.name} onChange={(v) => setSegs((x) => x.map((y, j) => (j === i ? { ...y, name: v } : y)))} />
					<Field id={`sm${i}`} label={t("Metric value", "Bezugsgröße")} value={s.value_of_metric?.toString() ?? ""} onChange={(v) => setSegs((x) => x.map((y, j) => (j === i ? { ...y, value_of_metric: numOrU(v) } : y)))} />
					<Field id={`sx${i}`} label={t("Multiple", "Multiplikator")} value={s.multiple?.toString() ?? ""} onChange={(v) => setSegs((x) => x.map((y, j) => (j === i ? { ...y, multiple: numOrU(v) } : y)))} />
				</div>
			))}
			<div className="flex gap-2">
				<Button type="button" variant="outline" onClick={() => setSegs((x) => [...x, { name: `Segment ${String.fromCharCode(65 + x.length)}`, multiple: undefined, value_of_metric: undefined }])}>
					{t("Add segment", "Segment hinzufügen")}
				</Button>
				<Button type="button" onClick={() => onApply({ ...input, segments: segs.filter((s) => s.multiple !== undefined && s.value_of_metric !== undefined) })}>
					{t("Value the parts", "Teile bewerten")}
				</Button>
			</div>
			{d.sotp && (
				<KV
					rows={[
						[t("Enterprise value", "Unternehmenswert (EV)"), fmtMoney(d.sotp.enterprise_value, d.currency)],
						[t("Equity value", "Eigenkapitalwert"), fmtMoney(d.sotp.equity_value, d.currency)],
						[t("Per share", "Je Aktie"), d.sotp.per_share != null ? fv(d.sotp.per_share) : "—"],
					]}
				/>
			)}
		</Panel>
	);
}

/** [code, English, German] */
type Row = [string, string, string];
const IS_ROWS: Row[] = [
	["revenue", "Revenue", "Umsatzerlöse"],
	["ebitda", "EBITDA", "EBITDA"],
	["d_and_a", "D&A", "Abschreibungen"],
	["ebit", "EBIT", "EBIT"],
	["interest_expense", "Interest expense", "Zinsaufwand"],
	["tax", "Tax", "Steuern"],
	["net_income", "Net income", "Jahresüberschuss"],
];
const BS_ROWS: Row[] = [
	["cash", "Cash", "Liquide Mittel"],
	["receivables", "Receivables", "Forderungen"],
	["inventories", "Inventories", "Vorräte"],
	["fixed_assets", "Fixed assets", "Anlagevermögen"],
	["total_assets", "Total assets", "Bilanzsumme"],
	["debt", "Debt", "Finanzverbindlichkeiten"],
	["revolver", "Revolver", "Kreditlinie"],
	["equity", "Equity", "Eigenkapital"],
];
const CF_ROWS: Row[] = [
	["operating", "Operating cash flow", "Operativer Cashflow"],
	["capex", "Capex", "Investitionen"],
	["dividends", "Dividends", "Dividenden"],
	["financing", "Financing cash flow", "Cashflow aus Finanzierungstätigkeit"],
	["net_change_cash", "Change in cash", "Veränderung der liquiden Mittel"],
];

function ModelPanel({ d }: { d: Workbench }) {
	const t = useT();
	const m = d.model;
	const years = useMemo(() => m?.years ?? [], [m]);
	if (!m) return <p className="text-sm text-muted-foreground">{t("The forecast model needs total assets and equity for the base year.", "Das Prognosemodell braucht Bilanzsumme und Eigenkapital des Basisjahres.")}</p>;
	const block = (title: string, rows: Row[], key: "income_statement" | "balance_sheet" | "cash_flow") => (
		<Table caption={title} head={[title, ...years.map((y) => `${y.year}e`)]} rows={rows.map(([k, en, de]) => [t(en, de), ...years.map((y) => fmtMoney(y[key][k], d.currency))])} />
	);
	return (
		<Panel title={t("Closed forecast model", "Geschlossenes Prognosemodell")} ref_={t("DVFA research principles 3.9", "DVFA-Grundsätze für Research 3.9")}>
			<p className="text-sm">
				{t("Balance check: ", "Bilanzausgleich: ")}{m.balanced ? <span className="text-success">{t("every year balances", "in jedem Jahr ausgeglichen")}</span> : <span className="text-warning">{t("does not balance", "nicht ausgeglichen")}</span>}. {m.opening_info.note}
			</p>
			{block(t("Income statement", "Gewinn- und Verlustrechnung"), IS_ROWS, "income_statement")}
			{block(t("Balance sheet", "Bilanz"), BS_ROWS, "balance_sheet")}
			{block(t("Cash flow statement", "Kapitalflussrechnung"), CF_ROWS, "cash_flow")}
			<h4 className="text-sm font-medium">{t("Drivers and their basis", "Werttreiber und ihre Grundlage")}</h4>
			<Table
				caption={t("Forecast drivers", "Prognosetreiber")}
				head={[t("Driver", "Treiber"), t("Value", "Wert"), t("Basis", "Grundlage")]}
				rows={Object.entries(m.driver_basis).map(([k, b]) => {
					const v = m.drivers[k];
					const show = Array.isArray(v) ? v.map((x) => fmtPct(x)).join(" → ") : typeof v === "number" ? (["dso", "dio", "dpo"].includes(k) ? t(`${fixed(v, 0)} days`, `${fixed(v, 0)} Tage`) : fmtPct(v)) : "—";
					return [k, show, <span key="b" className="block text-left font-sans text-xs text-muted-foreground">{b}</span>];
				})}
			/>
		</Panel>
	);
}
