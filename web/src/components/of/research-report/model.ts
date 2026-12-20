/* The research report as kept in this browser: shape, local storage slot and the empty starting point. */
import type { GeneratedReport, Prefill } from "#/lib/valuation-api";

export type Rec = {
	rating?: string;
	type?: "absolute" | "relative";
	reference_index?: string | null;
	horizon_months?: number;
	rationale?: string;
	ai_draft?: boolean;
	label?: string;
	confirmed?: boolean;
};
export interface Report {
	version: 1;
	company: string;
	product_type: "basis" | "update" | "comment";
	sections: Record<string, string>;
	meta: Record<string, string | string[]>;
	valuation: Record<string, unknown>;
	recommendation: Rec;
	citations?: GeneratedReport["citations"];
	job_id?: string;
}

const slot = (slug: string) => `opencompanyfacts.report.${slug}`;
export function load(slug: string): Report | null {
	try {
		const raw = localStorage.getItem(slot(slug));
		return raw ? (JSON.parse(raw) as Report) : null;
	} catch {
		return null;
	}
}
export function save(slug: string, r: Report) {
	try {
		localStorage.setItem(slot(slug), JSON.stringify(r));
	} catch {
		/* storage blocked: the report lives in this tab only; export it as JSON */
	}
}
export const empty = (slug: string, disclaimer: string): Report => ({
	version: 1,
	company: slug,
	product_type: "basis",
	sections: {},
	meta: {
		disclaimer,
		documentation_date: new Date().toISOString().slice(0, 10),
		supervisory_authority: "",
		conflicts_of_interest: "",
		author: "",
		sources: [],
	},
	valuation: {},
	recommendation: {},
});

/** what the page starts from: the copy saved in this browser, else an empty report with the suggested sources */
export const initial = (slug: string, p: Prefill): Report => {
	const saved = load(slug);
	if (saved) return saved;
	const e = empty(slug, p.default_disclaimer);
	return { ...e, meta: { ...e.meta, sources: p.suggested_sources } };
};
