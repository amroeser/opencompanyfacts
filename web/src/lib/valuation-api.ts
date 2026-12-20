/* Valuation workbench, research report, sector monitor and AI settings. Contract: docs/methods/valuation-standards.md */
import { keepPreviousData, queryOptions } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";

import { API_URL } from "#/lib/api";
import { fixed } from "#/lib/format";
import { numLocale, scale, apiFetch } from "#/lib/i18n";

export class VError extends Error {
	constructor(
		public status: number,
		message: string,
		public reason?: string,
	) {
		super(message);
	}
}

const BYOK_SLOT = "opencompanyfacts.aiByok";
export interface Byok {
	key: string;
	provider: string;
	model: string;
	base_url: string;
}

/** Bring-your-own AI credential: browser only (localStorage), sent per request, never stored on the server. */
export function readByok(): Byok {
	try {
		const raw = localStorage.getItem(BYOK_SLOT);
		if (raw)
			return {
				key: "",
				provider: "anthropic",
				model: "",
				base_url: "",
				...(JSON.parse(raw) as Partial<Byok>),
			};
		// older format (key + provider in two slots)
		return {
			key: localStorage.getItem("opencompanyfacts.aiKey") ?? "",
			provider:
				localStorage.getItem("opencompanyfacts.aiProvider") ?? "anthropic",
			model: "",
			base_url: "",
		};
	} catch {
		return { key: "", provider: "anthropic", model: "", base_url: "" };
	}
}
export function writeByok(b: Byok | null) {
	try {
		localStorage.removeItem("opencompanyfacts.aiKey");
		localStorage.removeItem("opencompanyfacts.aiProvider");
		if (b?.key) localStorage.setItem(BYOK_SLOT, JSON.stringify(b));
		else localStorage.removeItem(BYOK_SLOT);
	} catch {
		/* not remembered */
	}
	window.dispatchEvent(new Event(BYOK_EVENT));
}
const BYOK_EVENT = "opencompanyfacts-ai-byok";
function subscribeByok(cb: () => void) {
	window.addEventListener(BYOK_EVENT, cb);
	window.addEventListener("storage", cb); // set or removed in another tab
	return () => {
		window.removeEventListener(BYOK_EVENT, cb);
		window.removeEventListener("storage", cb);
	};
}
const hasOwnKey = () => !!readByok().key;
/** Whether this browser holds an own AI key. Read on the client only: the server and hydration render say false,
 *  so a button that depends on it hydrates without a mismatch and switches right after. */
export function useOwnAiKey(): boolean {
	return useSyncExternalStore(subscribeByok, hasOwnKey, () => false);
}
function byokHeaders(): Record<string, string> {
	const b = readByok();
	if (!b.key) return {};
	return {
		"X-AI-Key": b.key,
		"X-AI-Provider": b.provider,
		...(b.model ? { "X-AI-Model": b.model } : {}),
		...(b.base_url ? { "X-AI-Base-URL": b.base_url } : {}),
	};
}

async function req<T>(
	path: string,
	init?: RequestInit & { ai?: boolean; admin?: string },
): Promise<T> {
	const headers: Record<string, string> = {
		"Content-Type": "application/json",
	};
	if (init?.ai) Object.assign(headers, byokHeaders());
	if (init?.admin) headers.Authorization = `Bearer ${init.admin}`;
	const res = await apiFetch(`${API_URL}${path}`, {
		...init,
		headers: {
			...headers,
			...(init?.headers as Record<string, string> | undefined),
		},
	});
	if (!res.ok) {
		let msg = `${res.status} ${res.statusText}`;
		let reason: string | undefined;
		try {
			const j = await res.json();
			const d = j.detail ?? j;
			if (typeof d === "string") msg = d;
			else if (d && typeof d === "object") {
				msg = d.message ?? d.detail ?? d.title ?? msg;
				reason = d.reason;
			}
		} catch {
			/* not JSON */
		}
		throw new VError(res.status, msg, reason);
	}
	return res.json() as Promise<T>;
}

const retry = (n: number, e: unknown) =>
	!(e instanceof VError && e.status < 500) && n < 1;

/* ───────── types (only the fields the UI reads) ───────── */

export interface Src {
	source_filing_id?: string;
	filing_title?: string;
	page?: number | null;
	line_item?: string;
	fiscal_year?: number;
	value?: number;
	basis?: string;
}
export interface BridgeItem {
	code: string;
	label: string;
	value: number | null;
	sign: string;
	included: boolean;
	group?: string;
	source?: Src | null;
}
export interface NetDebt {
	as_of: string;
	basis: string;
	net_debt: number | null;
	items: BridgeItem[];
	equity_bridge: BridgeItem[];
	equity_adjustment: number;
	note: string | null;
}
export interface ModelYear {
	year: number;
	income_statement: Record<string, number>;
	cash_flow: Record<string, number>;
	balance_sheet: Record<string, number>;
	balance_check: number;
	fcff: number;
	fcfe: number;
}
export interface ForecastModel {
	opening: Record<string, number>;
	opening_check: number;
	drivers: Record<string, number | number[] | null>;
	driver_basis: Record<string, string>;
	years: ModelYear[];
	balanced: boolean;
	opening_info: { plugs: Record<string, number>; note: string };
	history: {
		year: number;
		revenue: number | null;
		ebit: number | null;
		net_income: number | null;
	}[];
}
export interface CoC {
	approach: string;
	risk_free: { value: number; basis: string; as_of?: string; type: string };
	mrp: { value: number; basis: string; as_of?: string; type: string };
	beta: { value: number; kind: string; basis: string; source_choice: string };
	cost_of_equity: number;
	cost_of_debt: {
		pre_tax: number;
		after_tax: number;
		basis: string;
		non_interest_bearing: string;
	};
	tax_rate: number;
	debt_to_equity: number;
	weights: { equity: number; debt: number; basis: string };
	wacc: number;
	betas: {
		damodaran: { unlevered: number; industry: string; source: string } | null;
		own: {
			beta: number;
			blume: number;
			r2: number | null;
			n: number;
			basis: string;
		} | null;
		own_weekly: {
			beta: number;
			blume: number;
			n: number;
			basis: string;
		} | null;
		peer_median_unlevered: number | null;
		peers: {
			name: string;
			raw: number;
			blume: number;
			de: number;
			unlevered: number;
		}[];
		market?: string;
	};
}
export interface DcfBlock {
	entity: {
		rows: { year: number; fcff: number; wacc: number; pv: number }[];
		enterprise_value: number;
		equity_value: number | null;
		per_share?: number | null;
		terminal_value_share: number | null;
		pv_terminal_value: number;
	};
	fte: {
		equity_value: number;
		per_share?: number | null;
		cost_of_equity: number;
		terminal_value_share: number | null;
	};
	flags: string[];
	terminal_growth: { value: number; rationale: string };
}
export interface IdwBlock {
	base_rate: {
		unrounded: number;
		rounded: number;
		from: string;
		to: string;
		days: number;
		rounding: string;
		source: string;
		spot_10y: number;
		spot_30y: number;
	} | null;
	base_rate_error?: string;
	error?: string;
	cost_of_equity?: {
		k: number;
		formula: string;
		risk_free_after_tax: number | null;
		risk_premium: number;
	};
	rows?: {
		year: number;
		earnings: number;
		dividends: number;
		attributed: number;
		flow_to_owners: number;
		pv: number;
	}[];
	terminal?: {
		earnings: number;
		growth_retention: number;
		flow_to_owners: number;
		value_at_n: number;
		pv: number;
		growth: number;
		share_of_value: number | null;
	};
	value?: number;
	value_after_checks?: number;
	per_share?: number | null;
	lower_bound_checks?: {
		check: string;
		value: number;
		binding: boolean;
		exceeds_value?: boolean;
		explanation: string;
	}[];
	inputs?: {
		base_rate: number;
		mrp: number;
		mrp_range: number[];
		beta: number;
		growth_deduction: number;
		personal_taxes: boolean;
	};
	simplifications?: string[];
}
export interface EvaBlock {
	rows: {
		year: number;
		nopat: number;
		invested_capital_open: number;
		roic: number | null;
		economic_profit: number;
		pv: number;
	}[];
	invested_capital_0: number;
	enterprise_value: number;
	equity_value: number | null;
	per_share: number | null;
	conversions: { item: string; treatment: string }[];
}
export interface Agg {
	method: string;
	value: number | null;
	n: number;
	low: number | null;
	high: number | null;
	excluded: { peer: string; reason: string; value?: number }[];
}
export interface PeerRow {
	name: string;
	company_id: string;
	slug: string;
	country_code: string | null;
	fiscal_year: number | null;
	currency: string | null;
	market_cap: number | null;
	price_date: string | null;
	multiples: Record<string, number | null>;
	comparability: string;
	note: string | null;
}
export interface MultBlock {
	peer_basis: string;
	peers: PeerRow[];
	peer_count: number;
	peer_reason: string | null;
	central_measure: string;
	forecast_years: number[];
	forecast_rule: string;
	forward_note: string;
	aggregate: Record<string, Agg>;
	implied: Record<
		string,
		Record<
			string,
			{
				equity_value: number | null;
				per_share: number | null;
				multiple?: number | null;
				note?: string;
			}
		>
	>;
	closest_comparable: { peer: string } | null;
	labels: Record<string, string>;
	available: boolean;
	note: string | null;
}
export interface FFRange {
	method: string;
	low: number;
	high: number;
	mid: number;
	basis: string;
}
export interface Football {
	ranges: FFRange[];
	chosen: {
		low: number;
		high: number;
		rationale: string;
		rationale_missing: boolean;
	} | null;
	unit: "per_share" | "equity_value";
	dvfa_two_methods: boolean;
}
export interface Bench {
	input: string;
	value: number;
	benchmark: number;
	low: number;
	high: number;
	status: "ok" | "justify";
	source: string;
	note: string | null;
}
export interface Workbench {
	company: { id: string; slug: string; name: string; oics_code: string | null };
	currency: string | null;
	base_year: number;
	valuation_date: string;
	shares: number | null;
	price: {
		date: string;
		close: number;
		currency: string;
		avg_3m: number | null;
		low_52w: number | null;
		high_52w: number | null;
		note: string;
	} | null;
	net_debt: NetDebt;
	model: ForecastModel | null;
	cost_of_capital: CoC;
	dcf: DcfBlock | null;
	idw: IdwBlock | null;
	eva: EvaBlock | null;
	multiples: MultBlock;
	sotp: {
		segments: unknown[];
		enterprise_value: number;
		equity_value: number | null;
		per_share: number | null;
	} | null;
	football_field: Football;
	benchmarks: { rows: Bench[]; kpmg_sector: string | null };
	notes: string[];
	standards: string[];
}
export type WorkbenchInput = Partial<{
	valuation_date: string;
	terminal_growth: number;
	terminal_growth_rationale: string;
	drivers: Record<string, number>;
	risk_free: number;
	mrp: number;
	beta: number;
	beta_source: "own" | "peers" | "damodaran";
	target_de: number;
	cost_of_debt: number;
	net_debt_include: Record<string, boolean>;
	multiple_method: "median" | "mean" | "trimmed" | "iqr";
	remove_peers: string[];
	add_peers: string[];
	personal_taxes: boolean;
	idw_mrp: number;
	base_rate: number;
	growth_deduction: number;
	legal_compensation: boolean;
	liquidation_value: number;
	segments: {
		name: string;
		multiple?: number;
		value_of_metric?: number;
		enterprise_value?: number;
	}[];
	holding_discount: number;
	chosen_low: number;
	chosen_high: number;
	rationale: string;
}>;

export interface Section {
	key: string;
	title: string;
	ref: string;
	guidance: string;
}
export interface Passage {
	chunk_id: string;
	filing_id: string;
	filing_title: string;
	page_from: number | null;
	text: string;
}
export interface Prefill {
	company: { id: string; slug: string; name: string };
	currency: string | null;
	facts: Record<string, Record<string, unknown>>;
	sections: Section[];
	product_types: Record<string, { label: string; required_sections: string[] }>;
	default_disclaimer: string;
	suggested_sources: string[];
}
export interface CheckItem {
	id: string;
	ref: string;
	label: string;
	passed: boolean;
	hint: string | null;
	weight: number;
}
export interface Checklist {
	product_type: string;
	items: CheckItem[];
	score: number;
	passed: number;
	total: number;
}
export interface AiStatus {
	enabled: boolean;
	provider: string;
	model: string;
	features: Record<string, boolean>;
	feature_labels: Record<string, string>;
	allow_byok: boolean;
	usage_this_month: number;
	monthly_token_budget: number | null;
	data_notice: string;
}
export interface AiCheck {
	citations: {
		id: string;
		filing_id?: string;
		filing_title?: string;
		page?: number | null;
	}[];
	unknown_citations: string[];
	unverified_numbers: string[];
	has_citations: boolean;
	/** citation gate (app/ai/claims.py): sentences removed (claim in no source) and marked (claim only in an uncited source) */
	removed_sentences?: string[];
	marked_sentences?: string[];
}

export interface MonitorRow {
	company_id: string;
	name: string;
	slug: string;
	country_code: string | null;
	currency: string | null;
	fiscal_year: number;
	[k: string]: number | string | null;
}
export interface Monitor {
	universe: string;
	kind: string;
	label: string;
	rows: MonitorRow[];
	aggregate: Record<string, { median: number | null; n: number }>;
	history: {
		fiscal_year: number;
		ev_ebitda: number | null;
		pe: number | null;
		n_ev_ebitda: number;
		n_pe: number;
	}[];
	performance: { month: string; value: number | null; n: number }[];
	prices_available: boolean;
	columns: string[];
	price_columns: string[];
	notes: string[];
}

/* ───────── queries ───────── */

export const qv = {
	workbench: (id: string, input: WorkbenchInput) =>
		queryOptions({
			queryKey: ["valuation", "workbench", id, JSON.stringify(input)],
			queryFn: () =>
				req<Workbench>(`/v1/companies/${id}/valuation/workbench`, {
					method: "POST",
					body: JSON.stringify(input),
				}),
			enabled: !!id,
			retry,
			staleTime: 300_000,
			placeholderData: keepPreviousData,
		}),
	prefill: (id: string) =>
		queryOptions({
			queryKey: ["research", "prefill", id],
			queryFn: () => req<Prefill>(`/v1/companies/${id}/research/prefill`),
			enabled: !!id,
			retry,
			staleTime: 600_000,
		}),
	aiStatus: () =>
		queryOptions({
			queryKey: ["ai", "status"],
			queryFn: () => req<AiStatus>("/v1/ai/status"),
			staleTime: 60_000,
			retry,
		}),
	universes: () =>
		queryOptions({
			queryKey: ["monitor", "universes"],
			queryFn: () =>
				req<{
					indices: { code: string; name: string; members: number }[];
					sectors: { code: string; name: string; companies: number }[];
				}>("/v1/monitor/universes"),
			staleTime: 600_000,
			retry,
		}),
	monitor: (kind: "index" | "oics", code: string) =>
		queryOptions({
			queryKey: ["monitor", kind, code],
			queryFn: () =>
				req<Monitor>(`/v1/monitor?${kind}=${encodeURIComponent(code)}`),
			enabled: !!code,
			retry,
			staleTime: 300_000,
			placeholderData: keepPreviousData,
		}),
};

export const checklist = (report: unknown) =>
	req<Checklist>("/v1/research/checklist", {
		method: "POST",
		body: JSON.stringify(report),
	});
export const aiDraft = (
	company: string,
	section: string,
	notes: string,
	language: "de" | "en",
) =>
	req<{ text: string; check: AiCheck; label: string; ai: { model: string } }>(
		"/v1/ai/research/draft",
		{
			method: "POST",
			ai: true,
			body: JSON.stringify({ company, section, notes, language }),
		},
	);
export const aiReview = (report: unknown, language: "de" | "en") =>
	req<{ feedback: string; checklist: Checklist; ai: { model: string } }>(
		"/v1/ai/research/review",
		{ method: "POST", ai: true, body: JSON.stringify({ report, language }) },
	);
export interface ModelOpt {
	id: string;
	label: string;
}
export const byokModels = (provider: string, base_url: string, key: string) =>
	req<{ models: ModelOpt[] }>("/v1/ai/models", {
		method: "POST",
		headers: key ? { "X-AI-Key": key } : {},
		body: JSON.stringify({ provider, base_url: base_url || null }),
	});
export interface ClaudeCode {
	allowed: boolean;
	found: boolean;
	version: string | null;
	install_hint: string;
	notice: string;
	models: ModelOpt[];
}
export const claudeCodeStatus = () => req<ClaudeCode>("/v1/ai/claude-code");

export interface JobStep {
	key: string;
	title: string;
	status: "pending" | "running" | "done";
	note?: string;
}
export interface Job {
	id: string;
	status:
		| "queued"
		| "running"
		| "paused"
		| "cancel_requested"
		| "cancelled"
		| "failed"
		| "done";
	provider: string;
	model: string | null;
	steps: JobStep[];
	progress: number;
	error: string | null;
	resume_at: string | null;
	tokens: { input: number; output: number; budget: number | null };
	cost?: {
		usd: number;
		budget_usd: number | null;
		estimate_usd: number | null;
		profile: string;
		cached_calls: number;
	};
	report: GeneratedReport | null;
	versions: { n: number; at: string; source: string }[];
	needs_secret: boolean;
}
export interface GeneratedReport {
	version: 1;
	company: string;
	product_type: "basis" | "update" | "comment";
	sections: Record<string, string>;
	citations: Record<
		string,
		{
			id: string;
			filing_id?: string;
			filing_title?: string;
			page?: number | null;
			label?: string;
		}[]
	>;
	meta: Record<string, string | string[]>;
	valuation: Record<string, unknown>;
	recommendation: {
		rating?: string;
		type?: "absolute" | "relative";
		reference_index?: string | null;
		horizon_months?: number;
		rationale?: string;
		ai_draft?: boolean;
		label?: string;
		confirmed?: boolean;
	};
	checklist?: { score: number; passed: number; total: number };
}
export interface Estimate {
	confirm?: string;
	input_tokens: number;
	output_tokens: number;
	provider: string;
	model: string | null;
	cost_usd: number | null;
	cost_note: string | null;
	calls?: number;
	profiles?: Record<string, Estimate & { label: string }>;
}
export interface JobOptions {
	profile: "standard" | "ausgewogen" | "sparsam";
	budget_usd?: number;
	batch?: boolean;
	models?: Record<string, string>;
	confirm?: string;
	skip_load?: boolean;
}
export const reportJobs = {
	estimate: (company: string, language: "de" | "en", options?: JobOptions) =>
		req<Estimate>("/v1/ai/research/estimate", {
			method: "POST",
			ai: true,
			body: JSON.stringify({ company, language, ...options }),
		}),
	start: (company: string, language: "de" | "en", options?: JobOptions) =>
		req<{ id: string | null; status: string; load_id?: string }>(
			"/v1/ai/research/jobs",
			{
				method: "POST",
				ai: true,
				body: JSON.stringify({ company, language, ...options }),
			},
		),
	get: (id: string) => req<Job>(`/v1/ai/research/jobs/${id}`),
	cancel: (id: string) =>
		req<{ status: string }>(`/v1/ai/research/jobs/${id}/cancel`, {
			method: "POST",
		}),
	resume: (id: string) =>
		req<{ status: string }>(`/v1/ai/research/jobs/${id}/resume`, {
			method: "POST",
			ai: true,
		}),
	save: (
		id: string,
		report: GeneratedReport,
		confirm_recommendation: boolean,
	) =>
		req<{ version: number; report: GeneratedReport }>(
			`/v1/ai/research/jobs/${id}/versions`,
			{
				method: "POST",
				body: JSON.stringify({ report, confirm_recommendation }),
			},
		),
	list: (company: string) =>
		req<{
			items: {
				id: string;
				status: string;
				model: string | null;
				created_at: string;
			}[];
		}>(`/v1/companies/${company}/research/jobs`),
};

export type ScenarioKey = "down" | "base" | "up";
export interface ScenarioRequest {
	overrides?: Partial<Record<ScenarioKey, Record<string, number>>>;
	probabilities?: Record<ScenarioKey, number>;
}
export interface ScenarioResult {
	type: "full" | "financial" | "short";
	missing: string[];
	limits: string[];
	currency: string | null;
	price: { date: string; close: number; currency: string | null } | null;
	gap: { deviation: number } | null;
	weighted: number | null;
	scenarios: Record<
		ScenarioKey,
		{
			drivers: Record<string, number | null>;
			k: number | null;
			per_share: number | null;
		}
	> | null;
}
export interface ReportPdfJob {
	id: string;
	status: "queued" | "running" | "done" | "failed";
	result: {
		pages: number;
		total_s: number;
		type: string;
		presentation?: string | null;
		presentation_language?: "de" | "en";
		slides?: number;
	} | null;
	error: string | null;
}
export const reportPdf = {
	scenarios: (company: string, body: ScenarioRequest) =>
		req<ScenarioResult>(`/v1/companies/${company}/report-pdf/scenarios`, {
			method: "POST",
			body: JSON.stringify(body),
		}),
	create: (
		company: string,
		body: ScenarioRequest & {
			research_job_id?: string;
			presentation?: boolean;
			language?: "de" | "en";
		},
	) =>
		req<{ id: string | null; status: string; load_id?: string }>(
			`/v1/companies/${company}/report-pdf`,
			{ method: "POST", body: JSON.stringify(body) },
		),
	get: (id: string) => req<ReportPdfJob>(`/v1/report-pdf/${id}`),
	downloadUrl: (id: string) => `${API_URL}/v1/report-pdf/${id}/download`,
	presentationUrl: (id: string) =>
		`${API_URL}/v1/report-pdf/${id}/presentation`,
};

export interface QualitativeEvidence {
	id: string;
	kind: "quote" | "fact" | "event" | "rule";
	text: string;
	lang: string | null;
	claim?: boolean;
	source: {
		type: string;
		title: string | null;
		filing_id?: string | null;
		page?: number | null;
		date?: string | null;
		url?: string | null;
	};
}
export interface QualitativeDoc {
	as_of: string;
	note: string;
	chapters: {
		key: string;
		title: string;
		evidence: number;
		gaps: string[];
		blocks: { key: string; label: string; items: string[]; texts?: string[] }[];
	}[];
	evidence: QualitativeEvidence[];
	rules_matched: {
		key: string;
		name: string;
		items: { date: string; stage: string; title: string; url: string }[];
	}[];
	ai: {
		summary?: { sentences: { text: string }[] } | null;
		gaps?: string[];
		chapters: Record<
			string,
			{ sentences: { text: string; ids: string[]; claim: boolean }[] }
		>;
	} | null;
}
export interface QualitativeEstimate {
	cost_usd: number | null;
	max_usd: number | null;
	critic_usd?: number | null;
	budget_usd: number;
	chapters: number;
	model: string | null;
	available: boolean;
	already_paid: boolean;
	free: boolean;
	confirm: string;
}
export interface QualitativeJob {
	id: string;
	status: "queued" | "running" | "done" | "cancelled" | "failed";
	progress: Record<string, string>;
	cost_usd: number;
	error: string | null;
}
export const qualitative = {
	get: (company: string, language: "de" | "en" = "de") =>
		req<QualitativeDoc>(
			`/v1/companies/${company}/qualitative?language=${language}`,
		),
	estimate: (company: string, language: "de" | "en" = "de") =>
		req<QualitativeEstimate>(
			`/v1/companies/${company}/qualitative/estimate?language=${language}`,
			{ ai: true },
		),
	start: (
		company: string,
		e: QualitativeEstimate,
		language: "de" | "en" = "de",
	) =>
		req<{ id?: string; status: string }>(
			`/v1/companies/${company}/qualitative/ai`,
			{
				method: "POST",
				ai: true,
				body: JSON.stringify({
					profile: "sparsam",
					budget_usd: e.budget_usd,
					confirm: e.confirm,
					language,
				}),
			},
		),
	job: (id: string) => req<QualitativeJob>(`/v1/qualitative/jobs/${id}`),
	cancel: (id: string) =>
		req<{ cancelled: boolean }>(`/v1/qualitative/jobs/${id}/cancel`, {
			method: "POST",
		}),
};

export const byokTest = () =>
	req<{ ok: boolean; reply?: string; message?: string; model?: string }>(
		"/v1/ai/test",
		{ method: "POST", ai: true },
	);

export interface AdminAi {
	provider: string;
	model: string;
	cheap_model: string;
	base_url: string;
	features: Record<string, boolean>;
	feature_labels: Record<string, string>;
	monthly_token_budget: number | null;
	allow_byok: boolean;
	key_source: string;
	key_masked: string | null;
	can_store_keys: boolean;
	usage_this_month: number;
	data_notice: string;
	updated_at: string | null;
}
export const adminAi = {
	get: (token: string) =>
		req<AdminAi>("/v1/admin/ai/settings", { admin: token }),
	save: (token: string, body: Record<string, unknown>) =>
		req<AdminAi>("/v1/admin/ai/settings", {
			method: "POST",
			admin: token,
			body: JSON.stringify(body),
		}),
	test: (token: string) =>
		req<{ ok: boolean; reply?: string; message?: string; model?: string }>(
			"/v1/admin/ai/test",
			{ method: "POST", admin: token },
		),
	models: (
		token: string,
		body: { provider: string; base_url?: string; api_key?: string },
	) =>
		req<{ models: ModelOpt[] }>("/v1/admin/ai/models", {
			method: "POST",
			admin: token,
			body: JSON.stringify(body),
		}),
};

/* ───────── formatting ───────── */
export function fmtMoney(
	v: number | null | undefined,
	cur: string | null,
	digits = 1,
): string {
	if (v === null || v === undefined || Number.isNaN(v)) return "—";
	const a = Math.abs(v);
	const [d, s] =
		a >= 1e12
			? [1e12, scale("tn")]
			: a >= 1e9
				? [1e9, scale("bn")]
				: a >= 1e6
					? [1e6, scale("m")]
					: [1, ""];
	return `${(v / d).toLocaleString(numLocale(), { maximumFractionDigits: digits, minimumFractionDigits: s ? digits : 0 })}${s ? ` ${s}` : ""}${cur ? ` ${cur}` : ""}`;
}
export const fmtPct = (v: number | null | undefined, digits = 1) =>
	v === null || v === undefined || Number.isNaN(v)
		? "—"
		: `${fixed(v * 100, digits)}%`;
export const fmtX = (v: number | null | undefined, digits = 1) =>
	v === null || v === undefined || Number.isNaN(v)
		? "—"
		: `${fixed(v, digits)}×`;
export const fmtNum = (v: number | null | undefined, digits = 2) =>
	v === null || v === undefined || Number.isNaN(v)
		? "—"
		: v.toLocaleString(numLocale(), {
				maximumFractionDigits: digits,
				minimumFractionDigits: digits,
			});
