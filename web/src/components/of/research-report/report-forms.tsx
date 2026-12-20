/* Forms of the research report: file actions, the report's meta data, valuation facts and the recommendation. */
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Download, Printer, Upload } from "lucide-react";
import { memo, useRef, useState } from "react";

import { Button } from "#/components/ui/button";
import { Card } from "#/components/ui/card";
import { Input } from "#/components/ui/input";
import { Label } from "#/components/ui/label";
import { useT } from "#/lib/i18n";
import {
	type GeneratedReport,
	type Prefill,
	qv,
	reportJobs,
	type Workbench,
} from "#/lib/valuation-api";
import type { Rec, Report } from "./model";

export function ReportFileActions({
	rep,
	onImport,
}: {
	rep: Report;
	onImport: (r: Report) => void;
}) {
	const t = useT();
	const file = useRef<HTMLInputElement>(null);
	const [msg, setMsg] = useState("");
	const blocked =
		!!rep.recommendation.ai_draft && !rep.recommendation.confirmed;
	return (
		<div className="flex flex-wrap items-center gap-2">
			{rep.job_id && (
				<Button
					variant="outline"
					onClick={async () => {
						try {
							const r = await reportJobs.save(
								rep.job_id as string,
								rep as unknown as GeneratedReport,
								!!rep.recommendation.confirmed,
							);
							setMsg(t(`Saved as version ${r.version}.`, `Als Version ${r.version} gespeichert.`));
						} catch (e) {
							setMsg(
								t(
									`Not saved: ${(e as Error).message}. Try again; your text stays in this browser.`,
									`Nicht gespeichert: ${(e as Error).message}. Versuchen Sie es erneut; Ihr Text bleibt in diesem Browser.`,
								),
							);
						}
					}}
				>
					{t("Save version", "Version speichern")}
				</Button>
			)}
			<Button
				variant="outline"
				disabled={blocked}
				title={blocked ? t("Confirm the AI recommendation first", "Bestätigen Sie zuerst die KI-Empfehlung") : undefined}
				onClick={() => window.print()}
			>
				<Printer aria-hidden="true" />
				{t("Print / PDF", "Drucken / PDF")}
			</Button>
			<Button
				variant="outline"
				disabled={blocked}
				onClick={() => {
					const url = URL.createObjectURL(
						new Blob([JSON.stringify(rep, null, 2)], {
							type: "application/json",
						}),
					);
					const a = document.createElement("a");
					a.href = url;
					a.download = `research-${rep.company}.json`;
					a.click();
					URL.revokeObjectURL(url);
				}}
			>
				<Download aria-hidden="true" />
				{t("Export JSON", "JSON exportieren")}
			</Button>
			<Button variant="outline" onClick={() => file.current?.click()}>
				<Upload aria-hidden="true" />
				{t("Import", "Importieren")}
			</Button>
			<input
				ref={file}
				type="file"
				accept="application/json"
				className="sr-only"
				aria-label={t("Import report file", "Berichtsdatei importieren")}
				onChange={async (e) => {
					const f = e.target.files?.[0];
					if (!f) return;
					try {
						const r = JSON.parse(await f.text()) as Report;
						if (r.version !== 1 || typeof r.sections !== "object")
							throw new Error("bad");
						onImport(r);
						setMsg(t("Report imported.", "Bericht importiert."));
					} catch {
						setMsg(t("This file is not a report export.", "Diese Datei ist kein Berichtsexport."));
					}
				}}
			/>
			<span className="text-sm text-muted-foreground" aria-live="polite">
				{blocked
					? t("Confirm the AI recommendation before printing or exporting.", "Bestätigen Sie die KI-Empfehlung vor dem Drucken oder Exportieren.")
					: msg}
			</span>
		</div>
	);
}

/** memo with stable setters: re-renders only when the meta data or the product type change */
export const MetaForm = memo(function MetaForm({
	meta,
	productType,
	productTypes,
	setMeta,
	upd,
}: {
	meta: Report["meta"];
	productType: Report["product_type"];
	productTypes: Prefill["product_types"];
	setMeta: (k: string, v: string) => void;
	upd: (r: Partial<Report>) => void;
}) {
	const t = useT();
	const field = (k: string, label: string, hint?: string) => (
		<div className="space-y-1">
			<Label htmlFor={`m-${k}`}>{label}</Label>
			<Input
				id={`m-${k}`}
				name={k}
				autoComplete="off"
				value={(meta[k] as string) ?? ""}
				onChange={(e) => setMeta(k, e.target.value)}
				aria-describedby={hint ? `m-${k}-h` : undefined}
			/>
			{hint && (
				<p id={`m-${k}-h`} className="text-xs text-muted-foreground">
					{hint}
				</p>
			)}
		</div>
	);
	return (
		<fieldset className="grid gap-4 rounded-lg border p-4 sm:grid-cols-2 print:hidden">
			<legend className="caps px-1">{t("About this report (DVFA 2.1–2.6)", "Zu diesem Bericht (DVFA 2.1–2.6)")}</legend>
			<div className="space-y-1">
				<Label htmlFor="ptype">{t("Product type", "Produktart")}</Label>
				<select
					id="ptype"
					className="h-9 w-full rounded-md border border-input bg-background px-2 text-sm"
					value={productType}
					onChange={(e) =>
						upd({ product_type: e.target.value as Report["product_type"] })
					}
				>
					{Object.entries(productTypes).map(([k, v]) => (
						<option key={k} value={k}>
							{v.label}
						</option>
					))}
				</select>
			</div>
			{field("author", t("Author and role", "Verfasser und Funktion"), t("e.g. name, student of …", "z. B. Name, Studierende(r) der …"))}
			{field(
				"supervisory_authority",
				t("Professional principles / supervisory authority", "Berufsgrundsätze / Aufsichtsbehörde"),
				t("e.g. DVFA principles; no supervision (student work)", "z. B. DVFA-Grundsätze; keine Aufsicht (studentische Arbeit)"),
			)}
			{field(
				"conflicts_of_interest",
				t("Conflicts of interest", "Interessenkonflikte"),
				t("holdings in the company, or 'none'", "Beteiligungen am Unternehmen oder „keine“"),
			)}
			{field("documentation_date", t("Date of the analysis", "Datum der Analyse"))}
			{field("price_reference", t("Price and date the valuation refers to", "Kurs und Datum, auf die sich die Bewertung bezieht"))}
		</fieldset>
	);
});

/** memo with a stable setter that merges into the latest valuation (no lost updates from a stale closure) */
export const ValuationLink = memo(function ValuationLink({
	valuation: v,
	setValuation,
	companyId,
	slug,
}: {
	valuation: Report["valuation"];
	setValuation: (patch: Report["valuation"]) => void;
	companyId: string;
	slug: string;
}) {
	const t = useT();
	const wb = useQuery({ ...qv.workbench(companyId, {}), enabled: false });
	const take = async () => {
		const r = (await wb.refetch()).data as Workbench | undefined;
		if (!r) return;
		const methods = [
			r.dcf ? "dcf" : null,
			r.dcf ? "fte" : null,
			r.idw?.value ? "idw" : null,
			r.eva ? "eva" : null,
			r.multiples.available ? "multiples" : null,
		].filter(Boolean);
		setValuation({
				methods,
				peer_count: r.multiples.peer_count,
				peer_reason: r.multiples.peer_reason ?? "",
				multiple_years: r.multiples.forecast_years,
				central_measure: r.multiples.central_measure,
				net_debt_items: r.net_debt.items
					.filter((i) => i.included)
					.map((i) => i.label),
				risk_free: r.cost_of_capital.risk_free.value,
				mrp: r.cost_of_capital.mrp.value,
				beta: r.cost_of_capital.beta.value,
				weights_basis: r.cost_of_capital.weights.basis,
				tv_share: r.dcf?.entity.terminal_value_share ?? null,
				terminal_growth: r.dcf?.terminal_growth.value ?? null,
				forecast_years: r.model?.years.length ?? 0,
		});
	};
	return (
		<section
			className="space-y-3 rounded-lg border p-4"
			aria-label={t("Valuation inputs used in the report", "Im Bericht verwendete Bewertungsannahmen")}
		>
			<h3 className="text-base font-semibold">
				{t("Valuation facts for the checklist", "Bewertungsangaben für die Checkliste")}
			</h3>
			<p className="text-sm text-muted-foreground">
				{t("Take the methods and inputs from the", "Übernehmen Sie Methoden und Annahmen aus der")}{" "}
				<Link
					to="/companies/$slug/valuation"
					params={{ slug }}
					className="text-link hover:underline"
				>
					{t("Valuation workbench", "Bewertungswerkbank")}
				</Link>
				{t(", then state your chosen range and why.", " und nennen Sie dann Ihre gewählte Spanne und die Begründung.")}
			</p>
			<Button
				type="button"
				variant="outline"
				onClick={take}
				disabled={wb.isFetching}
				className="print:hidden"
			>
				{wb.isFetching ? t("Loading…", "Wird geladen …") : t("Take inputs from the workbench", "Annahmen aus der Werkbank übernehmen")}
			</Button>
			{Array.isArray(v.methods) && (
				<p className="text-sm">{t("Methods:", "Methoden:")} {(v.methods as string[]).join(", ")}</p>
			)}
			<div className="grid gap-3 sm:grid-cols-2">
				<div className="space-y-1">
					<Label htmlFor="v-lo">{t("Chosen value, low", "Gewählter Wert, untere Grenze")}</Label>
					<Input
						id="v-lo"
						inputMode="decimal"
						value={(v.chosen_low as string | number | undefined) ?? ""}
						name="chosen_low"
						autoComplete="off"
						onChange={(e) =>
							setValuation({
								chosen_low:
									e.target.value === "" ? undefined : Number(e.target.value),
							})
						}
					/>
				</div>
				<div className="space-y-1">
					<Label htmlFor="v-hi">{t("Chosen value, high", "Gewählter Wert, obere Grenze")}</Label>
					<Input
						id="v-hi"
						inputMode="decimal"
						value={(v.chosen_high as string | number | undefined) ?? ""}
						name="chosen_high"
						autoComplete="off"
						onChange={(e) =>
							setValuation({
								chosen_high:
									e.target.value === "" ? undefined : Number(e.target.value),
							})
						}
					/>
				</div>
			</div>
			<div className="space-y-1">
				<Label htmlFor="v-why">{t("Why this value? (selection rationale)", "Warum dieser Wert? (Begründung der Auswahl)")}</Label>
				<textarea
					id="v-why"
					name="valuation_rationale"
					className="min-h-16 w-full rounded-md border border-input bg-background p-2 text-sm"
					value={(v.rationale as string) ?? ""}
					onChange={(e) => setValuation({ rationale: e.target.value })}
				/>
			</div>
			<div className="space-y-1">
				<Label htmlFor="v-tg">{t("Why this terminal growth?", "Warum diese Wachstumsrate in der ewigen Rente?")}</Label>
				<Input
					id="v-tg"
					name="terminal_growth_rationale"
					autoComplete="off"
					value={(v.terminal_growth_rationale as string) ?? ""}
					onChange={(e) =>
						setValuation({ terminal_growth_rationale: e.target.value })
					}
				/>
			</div>
		</section>
	);
});

export function RecommendationDraft({
	rep,
	setRec,
	onSaved,
}: {
	rep: Report;
	setRec: (patch: Partial<Rec>) => void;
	onSaved: () => void;
}) {
	const t = useT();
	const rec = rep.recommendation;
	const [msg, setMsg] = useState("");
	return (
		<Card
			className="space-y-3 p-4 print:hidden"
			aria-label={t("Recommendation of the AI", "Empfehlung der KI")}
		>
			<div className="flex flex-wrap items-baseline justify-between gap-2">
				<h3 className="text-base font-semibold">
					{t("Recommendation", "Empfehlung")} {rec.confirmed ? t("(confirmed by you)", "(von Ihnen bestätigt)") : t("(AI draft)", "(KI-Entwurf)")}
				</h3>
				{!rec.confirmed && (
					<span className="rounded border border-warning/40 bg-warning-soft px-2 py-0.5 text-xs">
						{t("AI draft, not confirmed", "KI-Entwurf, nicht bestätigt")}
					</span>
				)}
			</div>
			<p className="text-sm">
				<span className="font-medium">{rec.rating ?? t("No rating", "Keine Einstufung")}</span>
				{rec.horizon_months ? t(` · ${rec.horizon_months} months`, ` · ${rec.horizon_months} Monate`) : ""}
				{rec.rationale ? ` · ${rec.rationale}` : ""}
			</p>
			<p className="text-xs text-muted-foreground">
				{rec.confirmed
					? t("Create the report again: PDF and presentation then show it without the draft label.", "Erstellen Sie den Bericht erneut: PDF und Präsentation zeigen sie dann ohne den Entwurfshinweis.")
					: t("PDF and presentation name it as an AI draft until you confirm it. Edit it below under “Write or improve the text yourself” if you disagree. Not investment advice.", "PDF und Präsentation weisen sie als KI-Entwurf aus, bis Sie sie bestätigen. Wenn Sie anderer Meinung sind, bearbeiten Sie sie unten unter „Text selbst schreiben oder verbessern“. Keine Anlageberatung.")}
			</p>
			{!rec.confirmed && rep.job_id && (
				<div className="flex flex-wrap items-center gap-3">
					<Button
						variant="outline"
						onClick={async () => {
							try {
								const next = {
									...rep,
									recommendation: { ...rec, confirmed: true },
								};
								const r = await reportJobs.save(
									rep.job_id as string,
									next as unknown as GeneratedReport,
									true,
								);
								setRec({ confirmed: true });
								onSaved();
								setMsg(t(`Confirmed and saved as version ${r.version}.`, `Bestätigt und als Version ${r.version} gespeichert.`));
							} catch (e) {
								setMsg(
									t(
										`Not saved: ${(e as Error).message}. Try again; your text stays in this browser.`,
										`Nicht gespeichert: ${(e as Error).message}. Versuchen Sie es erneut; Ihr Text bleibt in diesem Browser.`,
									),
								);
							}
						}}
					>
						{t("I have reviewed this recommendation and confirm it", "Ich habe diese Empfehlung geprüft und bestätige sie")}
					</Button>
				</div>
			)}
			<p className="text-sm text-muted-foreground" aria-live="polite">
				{msg}
			</p>
		</Card>
	);
}

/** memo with a stable setter that patches the latest recommendation */
export const Recommendation = memo(function Recommendation({
	rec,
	setRec,
}: {
	rec: Rec;
	setRec: (patch: Partial<Rec>) => void;
}) {
	const t = useT();
	return (
		<section
			className="space-y-3 rounded-lg border p-4"
			aria-label={t("Recommendation", "Empfehlung")}
		>
			<h3 className="text-base font-semibold">{t("Recommendation (DVFA 3.10)", "Empfehlung (DVFA 3.10)")}</h3>
			{rec.ai_draft ? (
				<p
					className="rounded-md border border-warning/40 bg-warning-soft p-2 text-sm"
					role="note"
				>
					{rec.label ?? t("AI draft, educational, not investment advice", "KI-Entwurf, zu Lernzwecken, keine Anlageberatung")}.{" "}
					{t("Check it, edit it and confirm it before you print or export the report.", "Prüfen, bearbeiten und bestätigen Sie sie, bevor Sie den Bericht drucken oder exportieren.")}
				</p>
			) : (
				<p className="text-sm text-muted-foreground">{t("Your own judgement.", "Ihr eigenes Urteil.")}</p>
			)}
			<div className="grid gap-3 sm:grid-cols-2">
				<div className="space-y-1">
					<Label htmlFor="r-rating">{t("Rating", "Einstufung")}</Label>
					<Input
						id="r-rating"
						value={rec.rating ?? ""}
						name="rating"
						autoComplete="off"
						onChange={(e) => setRec({ rating: e.target.value })}
						placeholder={t("e.g. Buy, Hold or Sell…", "z. B. Kaufen, Halten oder Verkaufen …")}
					/>
				</div>
				<div className="space-y-1">
					<Label htmlFor="r-type">{t("Type", "Art")}</Label>
					<select
						id="r-type"
						className="h-9 w-full rounded-md border border-input bg-background px-2 text-sm"
						value={rec.type ?? ""}
						onChange={(e) =>
							setRec({ type: (e.target.value || undefined) as Rec["type"] })
						}
					>
						<option value="">{t("Choose…", "Auswählen …")}</option>
						<option value="absolute">{t("Absolute (share price)", "Absolut (Aktienkurs)")}</option>
						<option value="relative">{t("Relative (to an index)", "Relativ (zu einem Index)")}</option>
					</select>
				</div>
				{rec.type === "relative" && (
					<div className="space-y-1">
						<Label htmlFor="r-idx">{t("Reference index", "Referenzindex")}</Label>
						<Input
							id="r-idx"
							value={rec.reference_index ?? ""}
							name="reference_index"
							autoComplete="off"
							onChange={(e) => setRec({ reference_index: e.target.value })}
						/>
					</div>
				)}
				{rec.rationale !== undefined && (
					<div className="space-y-1 sm:col-span-2">
						<Label htmlFor="r-why">{t("Rationale", "Begründung")}</Label>
						<textarea
							id="r-why"
							className="min-h-16 w-full rounded-md border border-input bg-background p-2 text-sm"
							value={rec.rationale ?? ""}
							name="recommendation_rationale"
							onChange={(e) => setRec({ rationale: e.target.value })}
						/>
					</div>
				)}
				<div className="space-y-1">
					<Label htmlFor="r-h">{t("Horizon (months)", "Horizont (Monate)")}</Label>
					<Input
						id="r-h"
						inputMode="numeric"
						value={rec.horizon_months?.toString() ?? ""}
						name="horizon_months"
						autoComplete="off"
						onChange={(e) =>
							setRec({
								horizon_months: e.target.value
									? Number(e.target.value)
									: undefined,
							})
						}
					/>
				</div>
			</div>
			{rec.ai_draft && (
				<label className="flex min-h-6 items-center gap-2 text-sm print:hidden">
					<input
						type="checkbox"
						checked={!!rec.confirmed}
						onChange={(e) => setRec({ confirmed: e.target.checked })}
					/>
					{t("I have reviewed this recommendation and take responsibility for it", "Ich habe diese Empfehlung geprüft und übernehme die Verantwortung dafür")}
				</label>
			)}
		</section>
	);
});
