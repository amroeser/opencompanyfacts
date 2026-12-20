/* One flow for the report: language, optional AI, one button -> PDF and presentation with all five parts.
   With "with AI" the AI writes the qualitative analysis and the DVFA sections (and so fills the checklist) first; both go straight into
   the PDF and the presentation. AI costs arise only when the box is ticked and the button is clicked. */
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Link } from "@tanstack/react-router";
import {
	CircleCheck,
	CircleDashed,
	CircleX,
	Download,
	FileText,
	LoaderCircle,
} from "lucide-react";
import { memo, useEffect, useRef, useState } from "react";

import {
	type CompanyLoad,
	getLoad,
	LoadProgress,
	MissingList,
} from "#/components/of/company-load";
import { Button } from "#/components/ui/button";
import { Card } from "#/components/ui/card";
import { Input } from "#/components/ui/input";
import { Label } from "#/components/ui/label";
import {
	type Estimate,
	fmtNum,
	fmtPct,
	type GeneratedReport,
	type Job,
	type QualitativeEstimate,
	qualitative,
	type ReportPdfJob,
	reportJobs,
	reportPdf,
	type ScenarioKey,
	type ScenarioRequest,
	type ScenarioResult,
} from "#/lib/valuation-api";
import {
	pdfJobOpen as jobOpen,
	pdfJobQuery,
	ReportList,
	trackReport,
} from "#/lib/background-reports";
import { fixed } from "#/lib/format";
import { currentLang, numLocale, type T, useLang, useT } from "#/lib/i18n";

export type Lang = "de" | "en";
const KEYS: ScenarioKey[] = ["down", "base", "up"];
const NAMES = (t: T): Record<ScenarioKey, string> => ({
	down: t("Downside", "Downside"),
	base: t("Base", "Basis"),
	up: t("Upside", "Upside"),
});
const DRIVERS: { key: string; label: string; label_de: string; pct: boolean }[] = [
	{ key: "g0", label: "Revenue growth, first year", label_de: "Umsatzwachstum im ersten Jahr", pct: true },
	{ key: "margin", label: "Margin", label_de: "Marge", pct: true },
	{ key: "capex_pct", label: "Investment, share of revenue", label_de: "Investitionen in % des Umsatzes", pct: true },
	{ key: "beta", label: "Beta", label_de: "Beta", pct: false },
	{ key: "base_rate", label: "Base rate", label_de: "Basiszins", pct: true },
	{ key: "mrp", label: "Market risk premium after tax", label_de: "Marktrisikoprämie nach Steuern", pct: true },
	{ key: "growth", label: "Growth deduction", label_de: "Wachstumsabschlag", pct: true },
];
const TYPE_TEXT = (t: T): Record<string, string> => ({
	full: t("Full report with valuation and scenarios.", "Vollständiger Bericht mit Bewertung und Szenarien."),
	financial: t(
		"Bank, insurer or securities dealer: no earnings value, because money is the raw material of the business. The report shows suitable ratios instead.",
		"Bank, Versicherer oder Wertpapierhändler: kein Ertragswert, weil Geld der Rohstoff des Geschäfts ist. Der Bericht zeigt stattdessen geeignete Kennzahlen.",
	),
	short: t(
		"Short profile: inputs for a valuation are missing. Nothing is guessed.",
		"Kurzprofil: Für eine Bewertung fehlen Eingangsgrößen. Nichts wird geschätzt.",
	),
});
const PARTS = (t: T) => [
	t("Overview and hypotheses", "Überblick und Hypothesen"),
	t("Qualitative analysis", "Qualitative Analyse"),
	t("Quantitative analysis", "Quantitative Analyse"),
	t("Planning and valuation", "Planung und Bewertung"),
	t("Result and investment case", "Ergebnis und Investment Case"),
];
const parse = (s: string): number | null => {
	const v = Number(s.replace(",", "."));
	return s.trim() === "" || Number.isNaN(v) ? null : v;
};
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const loadOpen = (l: CompanyLoad | undefined) =>
	l?.status === "queued" || l?.status === "running";
/** a company load started for the report; followed every 4 s while it runs, then left alone */
const loadQuery = (id: string) =>
	queryOptions({
		queryKey: ["company-load-job", id],
		queryFn: () => getLoad(id),
		staleTime: 3_000,
		refetchInterval: (q) => (loadOpen(q.state.data) || !q.state.data ? 4_000 : false),
	});
const when = (iso: string) =>
	`${new Date(iso).toLocaleString(numLocale(), {
		dateStyle: "medium",
		timeStyle: "short",
		timeZone: "UTC",
	})} UTC`;
const usd = (x: number) => (currentLang() === "de" ? `${fixed(x, x < 0.1 ? 4 : 2)} USD` : `USD ${fixed(x, x < 0.1 ? 4 : 2)}`);

type StepState = "waiting" | "running" | "done" | "skipped" | "failed";
interface Steps {
	qual?: { state: StepState; note: string };
	text?: { state: StepState; note: string };
	files: { state: StepState; note: string };
}

function costLine(q: QualitativeEstimate | null, r: Estimate | null, t: T): string {
	if (!q && !r) return "";
	if (q?.free)
		return t(
			"No cost per token with this provider (subscription or local model).",
			"Bei diesem Anbieter keine Kosten je Token (Abonnement oder lokales Modell).",
		);
	const qc = !q || q.already_paid ? 0 : q.cost_usd;
	const rc = r ? r.cost_usd : 0;
	const paid = q?.already_paid
		? t(
				" The qualitative text for this evidence is already paid for.",
				" Der qualitative Text zu diesen Belegen ist bereits bezahlt.",
			)
		: "";
	if (qc == null || rc == null)
		return t(
			`The price of this model is not known.${paid} Nothing is charged until you click the button.`,
			`Der Preis dieses Modells ist nicht bekannt.${paid} Kosten entstehen erst mit dem Klick auf die Schaltfläche.`,
		);
	return t(
		`Estimated AI cost: about ${usd(qc + rc)}.${paid} Nothing is charged until you click the button.`,
		`Geschätzte KI-Kosten: etwa ${usd(qc + rc)}.${paid} Kosten entstehen erst mit dem Klick auf die Schaltfläche.`,
	);
}

export const ReportFlow = memo(function ReportFlow({
	company,
	name,
	aiOn,
	jobId,
	dirty,
	onReport,
	onSaved,
	getReport,
}: {
	company: string;
	/** shown in the message when the report is ready */
	name?: string;
	aiOn: boolean;
	/** research job of the last AI run: its texts and recommendation go into the report without new AI costs */
	jobId?: string;
	/** the texts were changed by hand since the last save: they are saved as a version first */
	dirty: boolean;
	onReport: (r: GeneratedReport, jobId: string) => void;
	onSaved: () => void;
	getReport: () => GeneratedReport;
}) {
	const t = useT();
	const names = NAMES(t);
	const driverLabel = (d: (typeof DRIVERS)[number]) => t(d.label, d.label_de);
	const [edits, setEdits] = useState<Record<string, string>>({});
	const [probs, setProbs] = useState<Record<ScenarioKey, string>>({
		down: "",
		base: "",
		up: "",
	});
	const [body, setBody] = useState<ScenarioRequest>({});
	const [siteLang] = useLang()
  const [lang, setLang] = useState<'de' | 'en'>(siteLang)   // the report's language: the site language unless picked here (picking does not switch the site)
	const [withAi, setWithAi] = useState(false);
	const [steps, setSteps] = useState<Steps | null>(null);
	const [pdfId, setPdfId] = useState<string | null>(null);
	const [loadId, setLoadId] = useState<string | null>(null);
	const [msg, setMsg] = useState("");
	const qc = useQueryClient();
	const [running, setRunning] = useState(false);
	// the AI-text loops below run in a click handler and deliberately outlive the page: the message promises that the
	// PDF starts after the AI texts even when the reader browses on. Once the page is gone they only stop writing state.
	const alive = useRef(true);
	useEffect(() => {
		alive.current = true;
		return () => {
			alive.current = false;
		};
	}, []);
	const sc = useQuery({
		queryKey: ["report-pdf", company, body],
		queryFn: () => reportPdf.scenarios(company, body),
		placeholderData: (p: ScenarioResult | undefined) => p,
		retry: false,
	});

	// drivers as typed now; also used by the button, so a click right after typing does not use old values
	const request = (): ScenarioRequest => {
		const overrides: NonNullable<ScenarioRequest["overrides"]> = {};
		for (const [id, text] of Object.entries(edits)) {
			const [s, k] = id.split(":") as [ScenarioKey, string];
			const v = parse(text);
			if (v === null) continue;
			overrides[s] = {
				...overrides[s],
				[k]: DRIVERS.find((d) => d.key === k)?.pct ? v / 100 : v,
			};
		}
		const p = KEYS.map((k) => parse(probs[k]));
		const probabilities = p.every((x) => x !== null)
			? {
					down: (p[0] as number) / 100,
					base: (p[1] as number) / 100,
					up: (p[2] as number) / 100,
				}
			: undefined;
		return {
			...(Object.keys(overrides).length ? { overrides } : {}),
			...(probabilities ? { probabilities } : {}),
		};
	};
	// biome-ignore lint/correctness/useExhaustiveDependencies: request() reads exactly these two states
	useEffect(() => {
		const timer = setTimeout(() => setBody(request()), 500);
		return () => clearTimeout(timer);
	}, [edits, probs]);

	// what the AI would cost: asked only when the box is ticked; asking costs nothing; cached for 5 minutes
	const estQ = useQuery({
		queryKey: ["ai-estimate", company, lang],
		queryFn: async () => {
			const [q, r] = await Promise.allSettled([
				qualitative.estimate(company, lang),
				reportJobs.estimate(company, lang, { profile: "standard" }),
			]);
			return {
				q: q.status === "fulfilled" ? q.value : null,
				r: r.status === "fulfilled" ? r.value : null,
				error:
					r.status === "rejected"
						? t(
								`The cost could not be estimated: ${(r.reason as Error).message}. The report can still be created; the cost shows up in the progress.`,
								`Die Kosten konnten nicht geschätzt werden: ${(r.reason as Error).message}. Der Bericht lässt sich trotzdem erstellen; die Kosten erscheinen im Fortschritt.`,
							)
						: "",
			};
		},
		enabled: withAi && aiOn,
		staleTime: 5 * 60_000,
		retry: false,
	});
	const est: { q: QualitativeEstimate | null; r: Estimate | null } | null =
		withAi && aiOn && estQ.data ? estQ.data : null;
	const estMsg = !(withAi && aiOn)
		? ""
		: estQ.isFetching && !estQ.data
			? t("Estimating the AI cost…", "KI-Kosten werden geschätzt…")
			: (estQ.data?.error ?? "");

	// data were missing: the company is loaded first, then the report is made by the server; follow both
	const loadQ = useQuery({ ...loadQuery(loadId ?? ""), enabled: !!loadId });
	const load: CompanyLoad | null = loadId ? (loadQ.data ?? null) : null;
	const loadReportJob = load?.report_job_id;
	const scRefetch = sc.refetch;
	useEffect(() => {
		if (!loadReportJob) return;
		setPdfId(loadReportJob);
		void scRefetch();
	}, [loadReportJob, scRefetch]);

	// the load failed: nothing more will come, so the button is free again
	const loadFailed = load?.status === "failed";
	useEffect(() => {
		if (loadFailed) setRunning(false);
	}, [loadFailed]);

	// the background tracker polls this job every 2 s into the same cache entry; this page only reads it, with a slow
	// refetch as a fallback in case the tracker has let go of the job
	const jobQ = useQuery({
		...pdfJobQuery(pdfId ?? ""),
		enabled: !!pdfId,
		refetchInterval: (q) => (jobOpen(q.state.data) ? 10_000 : false),
	});
	const job: ReportPdfJob | null = pdfId
		? (jobQ.data ?? { id: pdfId, status: "queued", result: null, error: null })
		: null;
	// the job ended: close the progress step once
	const ended = job && !jobOpen(job) ? job : null;
	// biome-ignore lint/correctness/useExhaustiveDependencies: only the transition (id + status) matters, not the object identity
	useEffect(() => {
		if (!ended) return;
		setRunning(false);
		setSteps((s) =>
			s && s.files.state === "running"
				? {
						...s,
						files: {
							state: ended.status === "done" ? "done" : "failed",
							note:
								ended.status === "done" && ended.result
									? t(`${ended.result.pages} pages`, `${ended.result.pages} Seiten`)
									: (ended.error ?? ""),
						},
					}
				: s,
		);
	}, [ended?.id, ended?.status]);

	const step = (k: keyof Steps, state: StepState, note = "") => {
		if (alive.current)
			setSteps((s) => (s ? { ...s, [k]: { state, note } } : s));
	};


	/** the qualitative AI text: started after the click, answered from the store when the evidence is unchanged */
	const qualText = async (): Promise<void> => {
		step("qual", "running", t("estimating", "wird geschätzt"));
		const e = est?.q ?? (await qualitative.estimate(company, lang));
		if (!e.available && !e.already_paid)
			return step("qual", "skipped", t("AI is not configured for this part", "KI ist für diesen Teil nicht eingerichtet"));
		const r = await qualitative.start(company, e, lang);
		if (!r.id)
			return step(
				"qual",
				"done",
				t("unchanged evidence: taken from the store, no new cost", "unveränderte Belege: aus dem Speicher übernommen, keine neuen Kosten"),
			);
		for (;;) {
			const j = await qualitative.job(r.id);
			const done = Object.values(j.progress).filter((v) => v === "done").length;
			if (j.status === "done")
				return step("qual", "done", t(`${usd(j.cost_usd)} spent`, `${usd(j.cost_usd)} verbraucht`));
			if (j.status === "failed" || j.status === "cancelled")
				return step("qual", "failed", j.error ?? j.status);
			step("qual", "running", t(`${done} steps done · ${usd(j.cost_usd)} spent`, `${done} Schritte erledigt · ${usd(j.cost_usd)} verbraucht`));
			await sleep(1500);
		}
	};

	/** the DVFA sections, the checklist and the recommendation draft (research job) */
	/** starts the research job; when data are missing the server loads the company first (no AI cost yet) and the job starts after it */
	const startResearch = async (): Promise<string> => {
		step("text", "running", t("estimating", "wird geschätzt"));
		const e =
			est?.r ??
			(await reportJobs.estimate(company, lang, { profile: "standard" }));
		const opts = { profile: "standard" as const, confirm: e.confirm };
		const r = await reportJobs.start(company, lang, opts);
		if (r.id) return r.id;
		if (!r.load_id) throw new Error(t("The report could not be started.", "Der Bericht konnte nicht gestartet werden."));
		step(
			"text",
			"waiting",
			t("data are missing: the company is loaded first, the AI starts afterwards", "Daten fehlen: Das Unternehmen wird zuerst geladen, die KI startet danach"),
		);
		// the load query (4 s) drives the progress shown; this loop only waits for it, sharing its cache
		setLoadId(r.load_id);
		const latest = () =>
			qc.fetchQuery({ ...loadQuery(r.load_id as string), staleTime: 4_500 });
		let l = await latest();
		while (loadOpen(l)) {
			await sleep(4000);
			l = await latest();
		}
		const again = await reportJobs.start(company, lang, {
			...opts,
			skip_load: true,
		});
		if (!again.id) throw new Error(t("The report could not be started.", "Der Bericht konnte nicht gestartet werden."));
		return again.id;
	};

	const researchText = async (id: string): Promise<string | undefined> => {
		step("text", "running", "");
		const r = { id };
		for (;;) {
			const j: Job = await reportJobs.get(r.id);
			if (j.status === "done" && j.report) {
				if (alive.current) onReport(j.report, j.id);
				step(
					"text",
					"done",
					`${j.report.checklist ? t(`DVFA checklist ${Math.round(j.report.checklist.score * 100)}%`, `DVFA-Checkliste ${Math.round(j.report.checklist.score * 100)} %`) : t("done", "fertig")}${j.cost ? ` · ${usd(j.cost.usd)}` : ""}`,
				);
				return j.id;
			}
			if (["failed", "cancelled", "paused"].includes(j.status)) {
				step(
					"text",
					"failed",
					`${j.error ?? j.status}${j.resume_at ? t(` Resumes at ${when(j.resume_at)}; create the report again afterwards.`, ` Wird um ${when(j.resume_at)} fortgesetzt; danach den Bericht erneut erstellen.`) : ""}`,
				);
				return undefined;
			}
			step(
				"text",
				"running",
				`${Math.round(j.progress * 100)}%${j.cost ? t(` · ${usd(j.cost.usd)} spent`, ` · ${usd(j.cost.usd)} verbraucht`) : ""}`,
			);
			await sleep(1500);
		}
	};

	const create = async () => {
		setMsg("");
		setPdfId(null);
		setLoadId(null);
		setRunning(true);
		const ai = withAi && aiOn;
		setSteps({
			...(ai
				? {
						qual: { state: "waiting", note: "" },
						text: { state: "waiting", note: "" },
					}
				: {}),
			files: { state: "waiting", note: "" },
		});
		const here = window.location.pathname;
		const aiToast = `ai:${company}`;
		try {
			let rid = jobId;
			if (ai) {
				toast.loading(t(`Report ${name ?? company}: the AI is writing`, `Bericht ${name ?? company}: Die KI schreibt`), {
					id: aiToast,
					duration: Number.POSITIVE_INFINITY,
					description: t(
						"You can keep browsing in this tab. Do not close or reload it until the PDF has started.",
						"Sie können in diesem Tab weiter surfen. Schließen oder laden Sie ihn nicht neu, bis das PDF gestartet ist.",
					),
				});
				// data first (loaded if missing), then both AI texts on the same data
				const started = await startResearch().catch((e) => {
					step("text", "failed", (e as Error).message);
					return undefined;
				});
				setLoadId(null);
				const [, r] = await Promise.all([
					qualText().catch((e) => step("qual", "failed", (e as Error).message)),
					started
						? researchText(started).catch((e) => {
								step("text", "failed", (e as Error).message);
								return undefined;
							})
						: undefined,
				]);
				rid = r ?? rid;
			} else if (rid && dirty) {
				await reportJobs.save(
					rid,
					getReport(),
					!!getReport().recommendation.confirmed,
				);
				onSaved();
			}
			step("files", "running", "");
			const j = await reportPdf.create(company, {
				...request(),
				presentation: true,
				language: lang,
				...(rid ? { research_job_id: rid } : {}),
			});
			toast.dismiss(aiToast);
			trackReport({ id: j.id, loadId: j.load_id, label: t(`Report ${name ?? company} (${lang === "de" ? "Deutsch" : "English"})`, `Bericht ${name ?? company} (${lang === "de" ? "Deutsch" : "English"})`), subject: company, from: here });
			if (j.load_id) {
				step("files", "running", t("data are missing: loading the company first", "Daten fehlen: Das Unternehmen wird zuerst geladen"));
				setLoadId(j.load_id);
			} else if (j.id) setPdfId(j.id);
		} catch (e) {
			toast.dismiss(aiToast);
			setMsg(
				t(
					`The report could not be created: ${(e as Error).message}. Try again in a minute; if it keeps failing, create it without AI.`,
					`Der Bericht konnte nicht erstellt werden: ${(e as Error).message}. Bitte in einer Minute erneut versuchen; schlägt es weiter fehl, ohne KI erstellen.`,
				),
			);
			step("files", "failed", (e as Error).message);
			setRunning(false);
		}
	};
	const edit = (id: string, v: string) => {
		setPdfId(null);
		setEdits((x) => ({ ...x, [id]: v }));
	};
	const resetDrivers = () => {
		const before = edits;
		setEdits({});
		toast(t("Drivers reset to the computed values.", "Treiber auf die berechneten Werte zurückgesetzt."), {
			action: { label: t("Undo", "Rückgängig"), onClick: () => setEdits(before) },
		});
	};
	const r = sc.data;
	const loading =
		!!load && (load.status === "queued" || load.status === "running");
	const busy = running || loading;
	const cost = costLine(est?.q ?? null, est?.r ?? null, t);
	const stateLabel: Record<StepState, string> = {
		waiting: t("waiting", "wartet"),
		running: t("running", "läuft"),
		done: t("done", "fertig"),
		skipped: t("skipped", "übersprungen"),
		failed: t("failed", "fehlgeschlagen"),
	};
	return (
		<Card className="space-y-4 p-4 print:hidden" aria-label={t("Create the report", "Bericht erstellen")}>
			<h3 className="flex items-center gap-2 text-base font-semibold">
				<FileText className="size-4" aria-hidden="true" />
				{t("Report: PDF and presentation", "Bericht: PDF und Präsentation")}
			</h3>
			<p className="text-sm">
				{t("Both files have the same five parts: ", "Beide Dateien haben dieselben fünf Teile: ")}
				{PARTS(t).join(", ")}.
				{r ? ` ${TYPE_TEXT(t)[r.type]}` : ""}
				{r && r.missing.length > 0 ? t(` Missing: ${r.missing.join(", ")}.`, ` Es fehlt: ${r.missing.join(", ")}.`) : ""}
			</p>
			{sc.isError && (
				<p className="text-sm text-danger" role="alert">
					{(sc.error as Error).message}
				</p>
			)}
			<div className="flex flex-wrap items-end gap-4">
				<div className="space-y-1">
					<Label htmlFor="report-language">
						{t("Language of PDF and presentation", "Sprache von PDF und Präsentation")}
					</Label>
					<select
						id="report-language"
						className="h-9 rounded-md border border-input bg-background px-2 text-sm"
						value={lang}
						disabled={busy}
						onChange={(e) => setLang(e.target.value as Lang)}
					>
						<option value="de">Deutsch</option>
						<option value="en">English</option>
					</select>
				</div>
				<div className="space-y-1">
					{/* a control with its text: body size, not the 12px field label */}
					<label className="flex min-h-9 items-center gap-2 text-sm">
						<input
							type="checkbox"
							checked={withAi}
							disabled={busy || !aiOn}
							onChange={(e) => setWithAi(e.target.checked)}
							aria-describedby="report-ai-hint"
						/>
						{t("with AI", "mit KI")}
					</label>
				</div>
				<Button onClick={create} disabled={busy}>
					{busy && (
						<LoaderCircle
							className="animate-spin motion-reduce:animate-none"
							aria-hidden="true"
						/>
					)}
					{busy ? t("Creating the report…", "Bericht wird erstellt…") : t("Create report", "Bericht erstellen")}
				</Button>
				{job?.status === "done" && (
					<Button asChild variant="outline">
						<a href={reportPdf.downloadUrl(job.id)}>
							<Download aria-hidden="true" />
							{t("Download PDF", "PDF herunterladen")}
						</a>
					</Button>
				)}
				{job?.status === "done" && job.result?.presentation && (
					<Button asChild variant="outline">
						<a href={reportPdf.presentationUrl(job.id)}>
							<Download aria-hidden="true" />
							{t("Download presentation", "Präsentation herunterladen")}
						</a>
					</Button>
				)}
			</div>
			<ReportList subject={company} exclude={job?.id} />
			<p
				id="report-ai-hint"
				className="text-xs text-muted-foreground"
				aria-live="polite"
			>
				{!aiOn ? (
					<>
						{t("AI is off. Connect a model under", "KI ist aus. Verbinden Sie unter")}{" "}
						<Link to="/settings/ai" className="text-link hover:underline">
							{t("Settings › AI", "Einstellungen › KI")}
						</Link>{" "}
						{t(
							"to let it write the qualitative analysis and the DVFA sections.",
							"ein Modell, damit es die qualitative Analyse und die DVFA-Abschnitte schreibt.",
						)}
					</>
				) : withAi ? (
					<>
						{t(
							"The AI writes the qualitative analysis and the DVFA sections, fills the checklist and drafts a recommendation; all of it goes straight into the PDF and the presentation.",
							"Die KI schreibt die qualitative Analyse und die DVFA-Abschnitte, füllt die Checkliste und entwirft eine Empfehlung; alles geht direkt in PDF und Präsentation.",
						)}{" "}
						{estMsg || cost}
					</>
				) : jobId ? (
					t(
						"Without AI: the texts of your last AI run are used again, at no cost. The rest of the report needs no AI.",
						"Ohne KI: Die Texte Ihres letzten KI-Laufs werden kostenlos wiederverwendet. Der Rest des Berichts braucht keine KI.",
					)
				) : (
					t(
						"Without AI the report is made from figures and fixed rules only, at no cost.",
						"Ohne KI entsteht der Bericht kostenlos nur aus Zahlen und festen Regeln.",
					)
				)}
			</p>
			<p className="text-xs text-muted-foreground">
				{t(
					"For research and private use only, not investment advice. The valuation follows IDW S 1; it is not an auditor's opinion.",
					"Nur für Recherche und private Nutzung, keine Anlageberatung. Die Bewertung folgt IDW S 1; sie ist kein Gutachten eines Wirtschaftsprüfers.",
				)}
			</p>
			{steps && (
				<ol className="space-y-1 text-sm" aria-label={t("Progress", "Fortschritt")}>
					{(
						[
							["qual", t("AI: qualitative analysis", "KI: qualitative Analyse")],
							["text", t("AI: DVFA sections, checklist and recommendation draft", "KI: DVFA-Abschnitte, Checkliste und Empfehlungsentwurf")],
							["files", t("PDF and presentation", "PDF und Präsentation")],
						] as const
					).map(([k, label]) => {
						const s = steps[k];
						if (!s) return null;
						return (
							<li key={k} className="flex items-start gap-2">
								{s.state === "done" ? (
									<CircleCheck
										className="mt-0.5 size-4 shrink-0 text-success"
										aria-hidden="true"
									/>
								) : s.state === "running" ? (
									<LoaderCircle
										className="mt-0.5 size-4 shrink-0 animate-spin motion-reduce:animate-none"
										aria-hidden="true"
									/>
								) : s.state === "failed" ? (
									<CircleX
										className="mt-0.5 size-4 shrink-0 text-danger"
										aria-hidden="true"
									/>
								) : (
									<CircleDashed
										className="mt-0.5 size-4 shrink-0 text-muted-foreground"
										aria-hidden="true"
									/>
								)}
								<span>
									<span className="sr-only">{stateLabel[s.state]}: </span>
									{label}
									{s.note && (
										<span className="block text-xs text-muted-foreground">
											{s.note}
										</span>
									)}
								</span>
							</li>
						);
					})}
				</ol>
			)}
			{load && loading && (
				<div className="space-y-2">
					<p className="text-sm">
						{t(
							"Data for this report are missing. The company is loaded now; the report is made by itself afterwards.",
							"Für diesen Bericht fehlen Daten. Das Unternehmen wird jetzt geladen; der Bericht entsteht danach von selbst.",
						)}
					</p>
					<LoadProgress load={load} />
				</div>
			)}
			{load?.status === "done" && (
				<MissingList items={load.missing} title={t("Could not be found:", "Nicht gefunden:")} />
			)}
			{load?.error && (
				<p className="text-sm text-danger" role="alert">
					{load.error}
				</p>
			)}
			<p className="text-sm text-muted-foreground" aria-live="polite">
				{msg ||
					job?.error ||
					(job?.status === "done" && job.result
						? t(`${job.result.pages} pages, made in ${job.result.total_s} s.`, `${job.result.pages} Seiten, erstellt in ${job.result.total_s} s.`)
						: "")}
			</p>
			{r?.scenarios && (
				<details className="rounded-lg border p-3">
					<summary className="cursor-pointer text-sm font-medium">
						{t("Scenarios: change drivers or set probabilities (optional)", "Szenarien: Treiber ändern oder Wahrscheinlichkeiten setzen (optional)")}
					</summary>
					<div
						className="mt-3 overflow-x-auto"
						role="region"
						aria-label={t("Scenarios", "Szenarien")}
						tabIndex={0}
					>
						<table className="w-full text-sm">
							<caption className="sr-only">
								{t("Drivers and value per share in three scenarios", "Treiber und Wert je Aktie in drei Szenarien")}
							</caption>
							<thead>
								<tr className="border-b">
									<th scope="col" className="py-1 text-left font-medium">
										{t("Driver", "Treiber")}
									</th>
									{KEYS.map((k) => (
										<th
											key={k}
											scope="col"
											className="px-2 py-1 text-right font-medium"
										>
											{names[k]}
										</th>
									))}
								</tr>
							</thead>
							<tbody>
								{DRIVERS.filter((d) =>
									KEYS.some((k) => r.scenarios?.[k].drivers[d.key] != null),
								).map((d) => (
									<tr key={d.key} className="border-b">
										<th scope="row" className="py-1 text-left font-normal">
											{driverLabel(d)}
											{d.pct ? " (%)" : ""}
										</th>
										{KEYS.map((k) => {
											const id = `${k}:${d.key}`;
											const v = r.scenarios?.[k].drivers[d.key];
											return (
												<td key={k} className="px-2 py-1 text-right">
													<Input
														aria-label={`${driverLabel(d)}, ${names[k]}`}
														inputMode="decimal"
														className="ml-auto h-8 w-24 text-right font-mono"
														value={edits[id] ?? ""}
														placeholder={
															v == null ? "" : fmtNum(d.pct ? v * 100 : v, 2)
														}
														onChange={(e) => edit(id, e.target.value)}
													/>
												</td>
											);
										})}
									</tr>
								))}
								<tr className="border-b">
									<th scope="row" className="py-1 text-left font-normal">
										{t("Capitalisation rate", "Kapitalisierungszins")}
									</th>
									{KEYS.map((k) => (
										<td key={k} className="px-2 py-1 text-right font-mono">
											{fmtPct(r.scenarios?.[k].k, 2)}
										</td>
									))}
								</tr>
								<tr className="border-b">
									<th scope="row" className="py-1 text-left font-semibold">
										{t("Value per share", "Wert je Aktie")} ({r.currency})
									</th>
									{KEYS.map((k) => (
										<td
											key={k}
											className="px-2 py-1 text-right font-mono font-semibold"
										>
											{fmtNum(r.scenarios?.[k].per_share, 2)}
										</td>
									))}
								</tr>
								<tr>
									<th scope="row" className="py-1 text-left font-normal">
										{t("Your probability (%), optional", "Ihre Wahrscheinlichkeit (%), optional")}
									</th>
									{KEYS.map((k) => (
										<td key={k} className="px-2 py-1 text-right">
											<Input
												aria-label={t(`Probability, ${names[k]}`, `Wahrscheinlichkeit, ${names[k]}`)}
												inputMode="decimal"
												className="ml-auto h-8 w-24 text-right font-mono"
												value={probs[k]}
												onChange={(e) =>
													setProbs((x) => ({ ...x, [k]: e.target.value }))
												}
											/>
										</td>
									))}
								</tr>
							</tbody>
						</table>
					</div>
					<p className="mt-2 text-sm" aria-live="polite">
						{r.price
							? t(`Price ${fmtNum(r.price.close, 2)} ${r.price.currency ?? ""} on ${r.price.date}. `, `Kurs ${fmtNum(r.price.close, 2)} ${r.price.currency ?? ""} am ${r.price.date}. `)
							: t("No usable price. ", "Kein verwendbarer Kurs. ")}
						{r.gap && Math.abs(r.gap.deviation) >= 0.2
							? t(
									`Value and price differ strongly: the base value is ${fmtPct(Math.abs(r.gap.deviation), 0)} ${r.gap.deviation < 0 ? "below" : "above"} the price. The report shows why. `,
									`Wert und Kurs weichen stark ab: Der Basiswert liegt ${fmtPct(Math.abs(r.gap.deviation), 0)} ${r.gap.deviation < 0 ? "unter" : "über"} dem Kurs. Der Bericht zeigt, warum. `,
								)
							: ""}
						{r.weighted != null
							? t(`Weighted with your probabilities: ${fmtNum(r.weighted, 2)} ${r.currency ?? ""}.`, `Gewichtet mit Ihren Wahrscheinlichkeiten: ${fmtNum(r.weighted, 2)} ${r.currency ?? ""}.`)
							: ""}
					</p>
					{Object.keys(edits).length > 0 && (
						<Button variant="ghost" size="sm" onClick={resetDrivers}>
							{t("Reset drivers", "Treiber zurücksetzen")}
						</Button>
					)}
				</details>
			)}
		</Card>
	);
});
