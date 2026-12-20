/* One DVFA section of the research report: guidance, material from the data with sources, the text and an optional AI draft. */
import { Link } from "@tanstack/react-router";
import { Sparkles } from "lucide-react";
import { memo, useState } from "react";

import { Button } from "#/components/ui/button";
import { fixed } from "#/lib/format";
import { type T, tr, useLang, useT } from "#/lib/i18n";
import {
	type AiCheck,
	aiDraft,
	type GeneratedReport,
	type Passage,
} from "#/lib/valuation-api";

export function citeLink(
	filingId?: string | null,
	title?: string | null,
	page?: number | null,
	t: T = tr,
) {
	if (!filingId) return <span>{title}</span>;
	return (
		<Link
			to="/filings/$id"
			params={{ id: filingId }}
			className="text-link hover:underline"
		>
			{title ?? t("filing", "Bericht")}
			{page ? t(`, p. ${page}`, `, S. ${page}`) : ""}
		</Link>
	);
}

function Material({ facts }: { facts?: Record<string, unknown> }) {
	const t = useT();
	if (!facts) return null;
	const passages = (
		["passages", "declaration_of_conformity", "off_balance_sheet"] as const
	).flatMap((k) => (facts[k] as Passage[] | undefined) ?? []);
	const filings =
		(facts.filings as
			| { filing_id: string; title: string; released: string }[]
			| undefined) ?? [];
	const items =
		(facts.items as { label: string; value: string | null }[] | undefined) ??
		[];
	const peers =
		(facts.peers as { name: string; slug: string }[] | undefined) ?? [];
	const news =
		(facts.news as
			| { title: string; url: string; date: string; source_name: string }[]
			| undefined) ?? [];
	const esg =
		(facts.esg_values as
			| {
					label: string;
					value: number;
					unit: string;
					fiscal_year: number;
					source_filing_id: string;
					source_page: number | null;
			  }[]
			| undefined) ?? [];
	const holders =
		(facts.institutional_13f as
			| { manager: string; value_usd: number }[]
			| undefined) ?? [];
	const ratios = facts.ratios as
		| Record<string, Record<string, number>>
		| undefined;
	const years = (facts.years as number[] | undefined) ?? [];
	if (
		!passages.length &&
		!filings.length &&
		!items.length &&
		!peers.length &&
		!news.length &&
		!esg.length &&
		!holders.length &&
		!ratios
	)
		return null;
	return (
		<details className="rounded-md border bg-muted/40 p-3 text-sm print:hidden">
			<summary className="inline-flex min-h-6 cursor-pointer items-center font-medium">
				{t("Material from the data, with sources", "Material aus den Daten, mit Quellen")}
			</summary>
			<div className="mt-3 space-y-3">
				{items.length > 0 && (
					<ul className="grid gap-1 sm:grid-cols-2">
						{items
							.filter((i) => i.value)
							.map((i) => (
								<li key={i.label}>
									<span className="text-muted-foreground">{i.label}:</span>{" "}
									{i.value}
								</li>
							))}
					</ul>
				)}
				{ratios && years.length > 0 && (
					<div
						className="overflow-x-auto"
						role="region"
						aria-label={t("Key ratios", "Kennzahlen")}
						tabIndex={0}
					>
						<table className="w-full text-xs">
							<caption className="sr-only">{t("Key ratios by fiscal year", "Kennzahlen nach Geschäftsjahr")}</caption>
							<thead>
								<tr>
									<th scope="col" className="text-left font-medium">
										{t("Ratio", "Kennzahl")}
									</th>
									{years.map((y) => (
										<th key={y} scope="col" className="text-right font-medium">
											FY{y}
										</th>
									))}
								</tr>
							</thead>
							<tbody>
								{Object.entries(ratios).map(([k, v]) => (
									<tr key={k}>
										<th scope="row" className="text-left font-normal">
											{k.replaceAll("_", " ")}
										</th>
										{years.map((y) => (
											<td key={y} className="text-right font-mono">
												{v[y] === undefined || v[y] === null
													? "—"
													: Math.abs(v[y]) > 1000
														? v[y].toExponential(2)
														: fixed(v[y], 2)}
											</td>
										))}
									</tr>
								))}
							</tbody>
						</table>
					</div>
				)}
				{filings.length > 0 && (
					<p>
						{t("Filings:", "Berichte:")}{" "}
						{filings.map((f, i) => (
							<span key={f.filing_id}>
								{i > 0 && " · "}
								{citeLink(f.filing_id, `${f.title} (${f.released})`, null, t)}
							</span>
						))}
					</p>
				)}
				{passages.map((x) => (
					<blockquote key={x.chunk_id} className="border-l-2 pl-3">
						<p className="line-clamp-5">{x.text}</p>
						<footer className="mt-1 text-xs">
							{citeLink(x.filing_id, x.filing_title, x.page_from, t)}
						</footer>
					</blockquote>
				))}
				{esg.length > 0 && (
					<ul className="list-disc pl-5">
						{esg.map((e) => (
							<li key={`${e.label}${e.fiscal_year}`}>
								{e.label} FY{e.fiscal_year}: {e.value} {e.unit} (
								{citeLink(e.source_filing_id, t("source", "Quelle"), e.source_page, t)})
							</li>
						))}
					</ul>
				)}
				{holders.length > 0 && (
					<p>
						{t("Largest US institutional holders (13F):", "Größte institutionelle Anleger in den USA (13F):")}{" "}
						{holders.map((h) => h.manager).join(", ")}
					</p>
				)}
				{peers.length > 0 && (
					<p>{t("Peers:", "Vergleichsunternehmen:")} {peers.map((x) => x.name).join(", ")}</p>
				)}
				{news.length > 0 && (
					<ul className="list-disc pl-5">
						{news.map((n) => (
							<li key={n.url}>
								<a
									href={n.url}
									className="text-link hover:underline"
									rel="noreferrer noopener"
									target="_blank"
								>
									{n.title}
								</a>{" "}
								<span className="text-xs text-muted-foreground">
									{n.source_name}, {n.date}
								</span>
							</li>
						))}
					</ul>
				)}
			</div>
		</details>
	);
}

/** memo: typing in one section re-renders only that section, not every section and its material lists */
export const SectionEditor = memo(function SectionEditor({
	sKey,
	title,
	refText,
	guidance,
	value,
	onChange,
	facts,
	aiOn,
	company,
	cites,
}: {
	sKey: string;
	title: string;
	refText: string;
	guidance: string;
	value: string;
	/** stable across renders (functional update by key), so memo holds */
	onChange: (key: string, v: string) => void;
	facts?: Record<string, unknown>;
	aiOn: boolean;
	company: string;
	cites?: GeneratedReport["citations"][string];
}) {
	const t = useT();
	const [lang] = useLang();
	const [busy, setBusy] = useState(false);
	const [draft, setDraft] = useState<{ text: string; check: AiCheck } | null>(
		null,
	);
	const [err, setErr] = useState("");
	const id = `sec-${sKey}`;
	return (
		<section className="space-y-2" aria-labelledby={`${id}-t`}>
			<div className="flex flex-wrap items-baseline justify-between gap-2">
				<h3 id={`${id}-t`} className="text-base font-semibold tracking-tight">
					{title}
				</h3>
				<span className="text-xs text-muted-foreground print:hidden">
					{refText}
				</span>
			</div>
			<p id={`${id}-g`} className="text-sm text-muted-foreground print:hidden">
				{guidance}
			</p>
			<Material facts={facts} />
			<label htmlFor={id} className="sr-only">
				{title}
			</label>
			<textarea
				id={id}
				name={id}
				aria-describedby={`${id}-g`}
				className="min-h-32 w-full rounded-md border border-input bg-background p-3 text-sm print:hidden"
				value={value}
				onChange={(e) => onChange(sKey, e.target.value)}
			/>
			<div className="hidden whitespace-pre-wrap text-sm print:block">
				{value}
			</div>
			{cites && cites.length > 0 && (
				<ul
					className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground"
					aria-label={t(`Sources for ${title}`, `Quellen zu ${title}`)}
				>
					{cites.map((c) => (
						<li key={c.id}>
							[{c.id}]{" "}
							{c.filing_id
								? citeLink(c.filing_id, c.filing_title, c.page, t)
								: (c.label ?? t("Open Company Facts data", "Daten von Open Company Facts"))}
						</li>
					))}
				</ul>
			)}
			{aiOn && (
				<div className="space-y-2 print:hidden">
					<Button
						type="button"
						size="sm"
						variant="outline"
						disabled={busy}
						onClick={async () => {
							setBusy(true);
							setErr("");
							try {
								const r = await aiDraft(
									company,
									sKey,
									value,
									lang,
								);
								setDraft({ text: r.text, check: r.check });
							} catch (e) {
								setErr(
									t(
										`No draft: ${(e as Error).message}. Try again, or check the model under Settings › AI.`,
										`Kein Entwurf: ${(e as Error).message}. Erneut versuchen oder das Modell unter Einstellungen › KI prüfen.`,
									),
								);
							} finally {
								setBusy(false);
							}
						}}
					>
						<Sparkles aria-hidden="true" />
						{busy ? t("Drafting…", "Entwurf entsteht…") : t("AI draft with sources", "KI-Entwurf mit Quellen")}
					</Button>
					{err && (
						<p className="text-sm text-danger" role="alert">
							{err}
						</p>
					)}
					{draft && (
						<div className="rounded-md border border-info/40 bg-info-soft p-3 text-sm">
							<p className="text-xs font-medium">
								{t(
									"AI draft: check every statement against its source before using it.",
									"KI-Entwurf: Jede Aussage vor der Verwendung an ihrer Quelle prüfen.",
								)}
							</p>
							<p className="mt-2 whitespace-pre-wrap">{draft.text}</p>
							<ul className="mt-2 space-y-0.5 text-xs">
								{draft.check.citations.map((c) => (
									<li key={c.id}>
										[{c.id}] {citeLink(c.filing_id, c.filing_title, c.page, t)}
									</li>
								))}
							</ul>
							{(draft.check.removed_sentences?.length ?? 0) > 0 && (
								<details className="mt-2 text-xs text-warning">
									<summary>
										{t(
											`${draft.check.removed_sentences?.length} sentence(s) removed: their number or quotation is in none of the sources`,
											`${draft.check.removed_sentences?.length} Satz/Sätze entfernt: Zahl oder Zitat steht in keiner Quelle`,
										)}
									</summary>
									<ul className="mt-1 list-disc pl-4">
										{draft.check.removed_sentences?.map((s) => <li key={s}>{s}</li>)}
									</ul>
								</details>
							)}
							{draft.check.unverified_numbers.length > 0 && (
								<p className="mt-2 text-xs text-warning">
									{t("Numbers not found in the sources:", "In den Quellen nicht gefundene Zahlen:")}{" "}
									{draft.check.unverified_numbers.join(", ")}
								</p>
							)}
							<div className="mt-2 flex gap-2">
								<Button
									size="sm"
									onClick={() =>
										onChange(sKey, value ? `${value}\n\n${draft.text}` : draft.text)
									}
								>
									{t("Insert into section", "In den Abschnitt einfügen")}
								</Button>
								<Button
									size="sm"
									variant="ghost"
									onClick={() => setDraft(null)}
								>
									{t("Discard", "Verwerfen")}
								</Button>
							</div>
						</div>
					)}
				</div>
			)}
		</section>
	);
});
