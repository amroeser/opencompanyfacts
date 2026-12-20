/* Side column of the research report: the DVFA checklist and the AI review. */
import { Sparkles } from "lucide-react";
import { useState } from "react";

import { Button } from "#/components/ui/button";
import { Card } from "#/components/ui/card";
import { Skeleton } from "#/components/ui/skeleton";
import { useLang, useT } from "#/lib/i18n";
import { aiReview, type Checklist } from "#/lib/valuation-api";
import type { Report } from "./model";

export function ChecklistPanel({
	cl,
	generated,
}: {
	cl: Checklist | null;
	generated: boolean;
}) {
	const t = useT();
	if (!cl) return <Skeleton className="h-40 w-full" />;
	const pct = Math.round(cl.score * 100);
	return (
		<Card className="space-y-3 p-4">
			<div className="flex items-baseline justify-between">
				<h3 className="text-base font-semibold">{t("DVFA checklist", "DVFA-Checkliste")}</h3>
				<span className="font-mono text-2xl">
					<span aria-hidden="true">{pct}%</span>
					<span className="sr-only">{t(`Completeness ${pct} percent`, `Vollständigkeit ${pct} Prozent`)}</span>
				</span>
			</div>
			<div className="h-1.5 rounded-full bg-muted" aria-hidden="true">
				<div
					className="h-1.5 rounded-full bg-[var(--of-chart-1)]"
					style={{ width: `${pct}%` }}
				/>
			</div>
			<p className="text-xs text-muted-foreground">
				{t(`${cl.passed} of ${cl.total} items done (weighted score).`, `${cl.passed} von ${cl.total} Punkten erfüllt (gewichtete Bewertung).`)}{" "}
				{generated
					? t("State of the report as last created, with your changes.", "Stand des zuletzt erstellten Berichts, mit Ihren Änderungen.")
					: t("State of the texts below; create the report with AI to fill it.", "Stand der Texte unten; erstellen Sie den Bericht mit KI, um sie zu füllen.")}
			</p>
			{/* the list scrolls inside the sticky column; a fade at the bottom shows that it goes on, and the bottom
			    padding lets the last item scroll clear of the fade */}
			<ul
				className="relative max-h-[50vh] space-y-2 overflow-y-auto overscroll-contain pb-8 text-sm [mask-image:linear-gradient(to_bottom,black_calc(100%-2rem),transparent)]"
				tabIndex={0}
				aria-label={t("Checklist items", "Punkte der Checkliste")}
			>
				{cl.items.map((i) => (
					<li key={i.id} className="flex gap-2">
						<span
							aria-hidden="true"
							className={i.passed ? "text-success" : "text-muted-foreground"}
						>
							{i.passed ? "✓" : "○"}
						</span>
						<span>
							<span className="sr-only">{i.passed ? t("Done: ", "Erfüllt: ") : t("Open: ", "Offen: ")}</span>
							{i.label}{" "}
							<span className="text-xs text-muted-foreground">({i.ref})</span>
							{i.hint && (
								<span className="block text-xs text-muted-foreground">
									{i.hint}
								</span>
							)}
						</span>
					</li>
				))}
			</ul>
		</Card>
	);
}

/** reads the report only when clicked (getReport), so typing does not re-render it */
export function ReviewPanel({ getReport }: { getReport: () => Report }) {
	const t = useT();
	const [lang] = useLang();
	const [busy, setBusy] = useState(false);
	const [fb, setFb] = useState("");
	const [err, setErr] = useState("");
	return (
		<Card className="space-y-2 p-4">
			<h3 className="text-base font-semibold">{t("AI review", "KI-Durchsicht")}</h3>
			<p className="text-xs text-muted-foreground">
				{t(
					"Feedback against the DVFA principles, as a lecturer would give it. Sends your report text to the configured AI provider.",
					"Rückmeldung anhand der DVFA-Grundsätze, wie sie ein Dozent geben würde. Sendet Ihren Berichtstext an den eingerichteten KI-Anbieter.",
				)}
			</p>
			<Button
				size="sm"
				variant="outline"
				disabled={busy}
				onClick={async () => {
					setBusy(true);
					setErr("");
					try {
						setFb(
							(
								await aiReview(
									getReport(),
									lang,
								)
							).feedback,
						);
					} catch (e) {
						setErr(
							t(
								`No review: ${(e as Error).message}. Try again, or check the model under Settings › AI.`,
								`Keine Durchsicht: ${(e as Error).message}. Erneut versuchen oder das Modell unter Einstellungen › KI prüfen.`,
							),
						);
					} finally {
						setBusy(false);
					}
				}}
			>
				<Sparkles aria-hidden="true" />
				{busy ? t("Reviewing…", "Wird durchgesehen…") : t("Review my report", "Meinen Bericht durchsehen")}
			</Button>
			{err && (
				<p className="text-sm text-danger" role="alert">
					{err}
				</p>
			)}
			{fb && <div className="whitespace-pre-wrap text-sm">{fb}</div>}
		</Card>
	);
}
