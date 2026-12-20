import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { createFileRoute, Link } from "@tanstack/react-router";
import { FileText } from "lucide-react";
import {
	useCallback,
	useEffect,
	useLayoutEffect,
	useRef,
	useState,
} from "react";
import { useCompany } from "#/components/of/company-sections";
import { EmptyState } from "#/components/of/data";
import { ReportFlow } from "#/components/of/report-flow";
import {
	initial,
	type Rec,
	type Report,
	save,
} from "#/components/of/research-report/model";
import {
	MetaForm,
	Recommendation,
	RecommendationDraft,
	ReportFileActions,
	ValuationLink,
} from "#/components/of/research-report/report-forms";
import { SectionEditor } from "#/components/of/research-report/section-editor";
import {
	ChecklistPanel,
	ReviewPanel,
} from "#/components/of/research-report/side-panels";
import { Button } from "#/components/ui/button";
import { Card } from "#/components/ui/card";
import { Skeleton } from "#/components/ui/skeleton";
import {
	checklist,
	type GeneratedReport,
	type Prefill,
	qv,
	type VError,
	useOwnAiKey,
} from "#/lib/valuation-api";
import { prefetchCompanyTab } from "#/lib/api";
import { tr, useT } from "#/lib/i18n";

export const Route = createFileRoute("/companies/$slug/research")({
	head: () => ({ meta: [{ title: tr("Research report · Open Company Facts", "Research-Bericht · Open Company Facts") }] }),
	// the editor itself is never server-rendered (its state starts from localStorage), so only the browser prefetches
	loader: ({ context, params }) =>
		prefetchCompanyTab(context.queryClient, params.slug, (id) => [qv.prefill(id), qv.aiStatus()]),
	component: ResearchPage,
});

function ResearchPage() {
	const t = useT();
	const { slug, company } = useCompany();
	const pre = useQuery(qv.prefill(company?.id ?? ""));
	// error first: a failed /prefill must not leave the loading skeleton up forever
	if (pre.isError)
		return (
			<Card className="p-0">
				<EmptyState
					icon={<FileText className="size-5" aria-hidden="true" />}
					title={t("The report material could not be loaded", "Das Material für den Bericht konnte nicht geladen werden")}
					body={t(`${(pre.error as VError).message}. Try again in a minute; the other tabs of this company still work.`, `${(pre.error as VError).message}. Bitte in einer Minute erneut versuchen; die anderen Tabs dieses Unternehmens funktionieren weiterhin.`)}
					action={
						<Button variant="outline" size="sm" onClick={() => void pre.refetch()}>
							{t("Try again", "Erneut versuchen")}
						</Button>
					}
				/>
			</Card>
		);
	if (!company || !pre.data)
		return (
			<div
				className="space-y-3"
				role="status"
				aria-label={t("Loading research report", "Research-Bericht wird geladen")}
			>
				<Skeleton className="h-8 w-80" />
				<Skeleton className="h-48 w-full" />
			</div>
		);
	// mounted once the material exists, so the report state starts from it (lazy init, no effect, no empty render)
	return <ResearchEditor key={slug} slug={slug} p={pre.data} />;
}

function ResearchEditor({ slug, p }: { slug: string; p: Prefill }) {
	const tt = useT();
	const ai = useQuery(qv.aiStatus());
	const ownKey = useOwnAiKey(); // own AI key in this browser (client only, no hydration mismatch)
	const [rep, setRep] = useState<Report>(() => initial(slug, p));
	// the latest report for callbacks and the pagehide flush; updated after render, not during it
	const repRef = useRef(rep);
	useLayoutEffect(() => {
		repRef.current = rep;
	}, [rep]);

	// saved to this browser 400 ms after the last keystroke, and at once when the page is left or hidden
	useEffect(() => {
		const t = setTimeout(() => save(slug, rep), 400);
		return () => clearTimeout(t);
	}, [rep, slug]);
	useEffect(() => {
		const flush = () => save(slug, repRef.current);
		window.addEventListener("pagehide", flush);
		return () => {
			window.removeEventListener("pagehide", flush);
			flush();
		};
	}, [slug]);

	// what the server holds of the last AI run: hand edits after it are saved as a version before the next report
	const saved = useRef<Report | null>(null);
	const getReport = useCallback(
		() => repRef.current as unknown as GeneratedReport,
		[],
	);
	const getRep = useCallback(() => repRef.current, []);

	// DVFA checklist of the texts: asked 500 ms after the last change; the previous result stays while it loads
	const [snap, setSnap] = useState({ n: 0, rep });
	useEffect(() => {
		// the first run (mount) has the text the initial snapshot already holds: no second request
		const t = setTimeout(
			() => setSnap((s) => (s.rep === rep ? s : { n: s.n + 1, rep })),
			500,
		);
		return () => clearTimeout(t);
	}, [rep]);
	const cl = useQuery({
		queryKey: ["research", "checklist", slug, snap.n],
		queryFn: () => checklist(snap.rep),
		placeholderData: keepPreviousData,
		staleTime: Number.POSITIVE_INFINITY,
		gcTime: 30_000,
		retry: false,
	}).data ?? null;

	// stable setters (functional updates): memoised children re-render only when their own slice changes
	const upd = useCallback(
		(patch: Partial<Report>) => setRep((r) => ({ ...r, ...patch })),
		[],
	);
	const setMeta = useCallback(
		(k: string, v: string) =>
			setRep((r) => ({ ...r, meta: { ...r.meta, [k]: v } })),
		[],
	);
	const setSection = useCallback(
		(k: string, v: string) =>
			setRep((r) => ({ ...r, sections: { ...r.sections, [k]: v } })),
		[],
	);
	const setValuation = useCallback(
		(patch: Report["valuation"]) =>
			setRep((r) => ({ ...r, valuation: { ...r.valuation, ...patch } })),
		[],
	);
	const setRec = useCallback(
		(patch: Partial<Rec>) =>
			setRep((r) => ({
				...r,
				recommendation: { ...r.recommendation, ...patch },
			})),
		[],
	);
	const markSaved = useCallback(() => {
		saved.current = repRef.current;
	}, []);

	// a finished AI run replaces the texts; stable, so the memoised ReportFlow does not re-render on every keystroke
	const applyReport = useCallback(
		(g: GeneratedReport, jobId: string) => {
			const next: Report = {
				version: 1,
				company: slug,
				product_type: g.product_type,
				sections: { ...g.sections },
				citations: g.citations,
				meta: g.meta,
				valuation: g.valuation,
				recommendation: g.recommendation,
				job_id: jobId,
			};
			saved.current = next;
			setRep(next);
		},
		[slug],
	);

	const aiOn = !!ai.data?.enabled || (!!ai.data?.allow_byok && ownKey);
	const required = p.product_types[rep.product_type]?.required_sections ?? [];

	return (
		<div className="space-y-8">
			<header className="flex flex-wrap items-end justify-between gap-4 print:hidden">
				<div>
					<h2 className="mt-1 font-display text-lg font-semibold">
						{tt(`Equity research on ${p.company.name}`, `Aktienanalyse zu ${p.company.name}`)}
					</h2>
					<p className="mt-1 max-w-[70ch] text-sm text-muted-foreground">
						{tt(
							"Structure after the DVFA research principles (2018). Each section shows material from the filings with sources; you write the text. The report is saved in this browser only. Export it as JSON to keep or hand it in.",
							"Aufbau nach den DVFA-Grundsätzen für Finanzanalysen (2018). Jeder Abschnitt zeigt Material aus den Veröffentlichungen mit Quellen; den Text schreiben Sie selbst. Der Bericht wird nur in diesem Browser gespeichert. Als JSON exportieren, um ihn aufzubewahren oder abzugeben.",
						)}
					</p>
				</div>
				<ReportFileActions rep={rep} onImport={setRep} />
			</header>

			<ReportFlow
				company={p.company.id}
				name={p.company.name}
				aiOn={aiOn}
				jobId={rep.job_id}
				dirty={!!rep.job_id && rep !== saved.current}
				getReport={getReport}
				onSaved={markSaved}
				onReport={applyReport}
			/>
			{rep.recommendation.ai_draft && (
				<RecommendationDraft
					rep={rep}
					setRec={setRec}
					onSaved={markSaved}
				/>
			)}
			<p className="text-sm text-muted-foreground print:hidden">
				{tt("Score and risk-profile fit: see", "Score und Passung zum Risikoprofil: siehe")}{" "}
				<Link
					to="/companies/$slug/decision"
					params={{ slug }}
					className="text-link hover:underline"
				>
					{tt("Decision support", "Entscheidungshilfe")}
				</Link>
				{tt(". Its results are part of the evidence for the automated report.", ". Die Ergebnisse fließen als Belege in den automatisierten Bericht ein.")}
			</p>

			<div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_300px]">
				<article className="min-w-0 space-y-8" aria-label={tt("Report", "Bericht")}>
					{/* open while no AI run has written the texts: then writing them yourself is the way in */}
					<details open={!rep.job_id} className="group rounded-lg border p-4 print:border-0 print:p-0">
						<summary className="cursor-pointer font-medium print:hidden">
							{tt(
								"Write or improve the text yourself (DVFA sections, recommendation, sources)",
								"Text selbst schreiben oder verbessern (DVFA-Abschnitte, Empfehlung, Quellen)",
							)}
						</summary>
						<p className="mt-2 text-sm text-muted-foreground print:hidden">
							{tt("Optional.", "Optional.")}{" "}
							{rep.job_id
								? tt("Changes here go into the next report you create.", "Änderungen hier fließen in den nächsten erstellten Bericht ein.")
								: tt("Without an AI run these texts stay in this browser; export them as JSON or print them.", "Ohne KI-Lauf bleiben diese Texte in diesem Browser; als JSON exportieren oder drucken.")}
						</p>
						<div className="mt-6 space-y-8">
							<div className="hidden print:block">
								<h1 className="text-2xl font-semibold">
									{p.company.name}: {p.product_types[rep.product_type]?.label}
								</h1>
								<p className="text-sm">
									{rep.meta.author} · {rep.meta.documentation_date}
								</p>
							</div>
							<MetaForm
									meta={rep.meta}
									productType={rep.product_type}
									productTypes={p.product_types}
									setMeta={setMeta}
									upd={upd}
								/>
							{p.sections
								.filter(
									(s) => required.includes(s.key) && s.key !== "recommendation",
								)
								.map((s) => (
									<SectionEditor
										key={s.key}
										sKey={s.key}
										title={s.title}
										refText={s.ref}
										guidance={s.guidance}
										value={rep.sections[s.key] ?? ""}
										onChange={setSection}
										facts={p.facts[s.key]}
										cites={rep.citations?.[s.key]}
										aiOn={aiOn && s.key !== "valuation"}
										company={p.company.id}
									/>
								))}
							{rep.product_type === "update" && (
								<SectionEditor
									sKey="change_rationale"
									title={tt("What changed since the last report", "Was sich seit dem letzten Bericht geändert hat")}
									refText="DVFA 3.10"
									guidance={tt("Explain the reason for the new assessment.", "Den Grund für die neue Einschätzung erläutern.")}
									value={rep.sections.change_rationale ?? ""}
									onChange={setSection}
									aiOn={false}
									company={p.company.id}
								/>
							)}
							{required.includes("valuation") && (
								<ValuationLink
									valuation={rep.valuation}
									setValuation={setValuation}
									companyId={p.company.id}
									slug={slug}
								/>
							)}
							{required.includes("recommendation") && (
								<Recommendation
									rec={rep.recommendation}
									setRec={setRec}
								/>
							)}
							<section className="space-y-2 text-sm">
								<h3 className="text-base font-semibold">
									{tt("Sources and disclaimer", "Quellen und Haftungsausschluss")}
								</h3>
								<ul className="list-disc pl-5">
									{(rep.meta.sources as string[] | undefined)?.map((s) => (
										<li key={s}>{s}</li>
									))}
								</ul>
								<p className="text-muted-foreground">
									{rep.meta.disclaimer as string}
								</p>
							</section>
						</div>
					</details>
				</article>
				<aside
					className="space-y-6 lg:sticky lg:top-[var(--of-sticky-top,calc(var(--of-layout-header)+3.75rem))] lg:self-start print:hidden"
					aria-label={tt("Checklist", "Checkliste")}
				>
					<ChecklistPanel cl={cl} generated={!!rep.job_id} />
					{aiOn && <ReviewPanel getReport={getRep} />}
					{!aiOn && (
						<p className="text-xs text-muted-foreground">
							{tt("AI help is off. An administrator can enable it under", "Die KI-Hilfe ist aus. Ein Administrator kann sie aktivieren unter")}{" "}
							<Link to="/settings/ai" className="text-link hover:underline">
								{tt("Settings › AI", "Einstellungen › KI")}
							</Link>
							{tt(", or you can add your own key there.", ", oder Sie hinterlegen dort einen eigenen Schlüssel.")}
						</p>
					)}
				</aside>
			</div>
		</div>
	);
}
