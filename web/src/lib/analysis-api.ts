/** Analysis API: cash-flow quality and DCF valuation. Contract: app/routers/analysis.py, method: docs/methods/analysis.md. */
import { keepPreviousData, queryOptions } from "@tanstack/react-query";

import { API_URL } from "#/lib/api";
import { fixed } from "#/lib/format";
import { numLocale, scale, apiFetch } from "#/lib/i18n";

export interface Source {
	source_filing_id?: string;
	filing_title?: string;
	concept?: string | null;
	page?: number | null;
	method?: string;
	line_item?: string;
	fiscal_year?: number;
	value?: number;
}
export interface CashRow {
	fiscal_year: number;
	revenue: number | null;
	net_income: number | null;
	operating_cash_flow: number | null;
	capex_total: number | null;
	d_and_a: number | null;
	fcf: number | null;
	cash_conversion: number | null;
	fcf_margin: number | null;
	capex_to_da: number | null;
	accruals_ratio: number | null;
	operating_nwc: number | null;
	delta_nwc: number | null;
	tax_rate: number | null;
	roic: number | null;
	null_reasons: Record<string, string>;
	sources: Source[];
}
export interface CashFlag {
	code: string;
	severity: "warning" | "info";
	years: number[];
	message: string;
}
export interface CashAnalysis {
	company: { id: string; slug: string; name: string };
	currency: string | null;
	is_financial: boolean;
	years: number[];
	rows: CashRow[];
	flags: CashFlag[];
	summary: Record<string, number | null>;
	thresholds: {
		accruals_high: number;
		accruals_watch: number;
		cash_conversion_low: number;
		capex_to_da_low: number;
	};
}

export interface Assumption {
	kind: string;
	value: number | null;
	basis?: string;
	detail?: string;
	as_of?: string;
	url?: string;
	note?: string;
	inputs?: (Source | null)[];
}
export interface ForecastRow {
	year: number;
	t: number;
	growth: number;
	margin: number;
	revenue: number;
	ebit: number;
	nopat: number;
	capex: number;
	d_and_a: number;
	nwc: number;
	delta_nwc: number;
	fcff: number;
	ebitda: number;
	discount_factor: number;
	pv_fcff: number;
}
export interface ScenarioResult {
	assumptions?: {
		growth_start: number;
		margin_target: number;
		terminal_growth: number;
		wacc: number;
	};
	enterprise_value?: number;
	equity_value?: number | null;
	per_share?: number | null;
	fcff?: number[];
	error?: string;
}
export interface TraceStep {
	step: string;
	/** the step's name in the site language (`step` stays the English key) */
	label?: string;
	formula: string;
	value: number | null;
	inputs: Record<string, number | null>;
	sources: (Source & Assumption & { kind?: string })[];
}
export interface DcfResult {
	company: { id: string; slug: string; name: string; country: string | null };
	currency: string | null;
	base_year: number;
	overrides: Record<string, number | string | boolean>;
	notes: string[];
	assumptions: Record<string, Assumption | Source | null>;
	history_fcff: {
		year: number;
		fcff: number;
		revenue: number | null;
		fcf_reported: number | null;
	}[];
	metric: "per_share" | "equity_value" | "enterprise_value";
	wacc: number;
	wacc_detail: {
		levered_beta: number;
		cost_of_equity: number;
		cost_of_debt: number;
		cost_of_debt_after_tax: number;
		weight_equity: number;
		weight_debt: number;
		wacc: number;
	} | null;
	base: {
		wacc: number;
		rows: ForecastRow[];
		pv_fcff_sum: number;
		terminal_value: number;
		pv_terminal_value: number;
		terminal_note: string;
		enterprise_value: number;
		net_debt: number | null;
		minorities: number;
		pensions: number;
		equity_value: number | null;
		per_share: number | null;
		implied: Record<string, number | null>;
	};
	scenarios: Record<"bear" | "base" | "bull", ScenarioResult>;
	scenario_deltas: Record<"bear" | "base" | "bull", Record<string, number>>;
	sensitivity: {
		metric: string;
		wacc: number[];
		terminal_growth: number[];
		values: (number | null)[][];
		base: { wacc: number; terminal_growth: number };
	};
	football_field: {
		method: string;
		low: number;
		high: number;
		base: number | null;
	}[];
	bridge: {
		label: string;
		value: number;
		kind: "add" | "subtract" | "total";
	}[];
	trace: TraceStep[];
	inputs: Record<string, unknown>;
	/** comparison with the market: user price, else the latest stored close (opt-in provider), in the reporting currency */
	market?: MarketBlock | null;
}

export interface StoredPrice {
	price: number | null;
	date: string | null;
	source: "stored" | "user";
	currency?: string | null;
	quote_currency?: string | null;
	converted_from?: string;
	fx_factor?: number;
	fx_basis?: string;
	symbol?: string;
	provider?: string;
	attribution?: string | null;
	note?: string;
}
export interface MarketBlock extends StoredPrice {
	shares?: number | null;
	market_cap?: number | null;
	enterprise_value_market?: number | null;
	value_per_share?: number | null;
	upside?: number | null;
	pe?: number | null;
	pb?: number | null;
	ev_ebitda?: number | null;
	ev_revenue?: number | null;
	fcf_yield?: number | null;
}

export type DcfParams = Partial<{
	/** price per share in the reporting currency; omitted: the API uses the latest stored close when one exists */
	price: number;
	growth_start: number;
	margin_target: number;
	terminal_growth: number;
	wacc: number;
	years: number;
	net_debt: number;
	erp: number;
	risk_free: number;
	unlevered_beta: number;
	debt_to_equity: number;
}>;

export class AnalysisError extends Error {
	constructor(
		public status: number,
		message: string,
	) {
		super(message);
	}
}

async function getJson<T>(path: string): Promise<T> {
	const res = await apiFetch(`${API_URL}${path}`);
	if (!res.ok) {
		let detail = `${res.status} ${res.statusText}`;
		try {
			const j = await res.json();
			detail = typeof j.detail === "string" ? j.detail : detail;
		} catch {
			/* not JSON */
		}
		throw new AnalysisError(res.status, detail);
	}
	return res.json() as Promise<T>;
}

const retry = (n: number, e: unknown) =>
	!(e instanceof AnalysisError && (e.status === 404 || e.status === 422)) &&
	n < 2;

export const qa = {
	cashflow: (id: string) =>
		queryOptions({
			queryKey: ["analysis", "cashflow", id],
			queryFn: () =>
				getJson<CashAnalysis>(`/v1/companies/${id}/analysis/cashflow`),
			enabled: !!id,
			retry,
			staleTime: 300_000,
		}),
	dcf: (id: string, p: DcfParams) => {
		const qs = new URLSearchParams(
			Object.entries(p)
				.filter(([, v]) => v !== undefined && v !== null && !Number.isNaN(v))
				.map(([k, v]) => [k, String(v)]),
		).toString();
		return queryOptions({
			queryKey: ["analysis", "dcf", id, qs],
			queryFn: () =>
				getJson<DcfResult>(
					`/v1/companies/${id}/analysis/dcf${qs ? `?${qs}` : ""}`,
				),
			enabled: !!id,
			retry,
			staleTime: 300_000,
			placeholderData: keepPreviousData,
		});
	},
};

/** Compact money: 184.5 bn EUR style, sign kept. */
/** `minDigits` below `digits` drops trailing zeros (axis ticks: "100 bn", not "100.0 bn"). */
export function money(
	v: number | null | undefined,
	currency: string | null,
	digits = 1,
	minDigits = digits,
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
	const n = (v / d).toLocaleString(numLocale(), {
		maximumFractionDigits: digits,
		minimumFractionDigits: s ? minDigits : 0,
	});
	return `${n}${s ? ` ${s}` : ""}${currency ? ` ${currency}` : ""}`;
}
export const pct = (v: number | null | undefined, digits = 1) =>
	v === null || v === undefined || Number.isNaN(v)
		? "—"
		: `${fixed(v * 100, digits)}%`;
export const times = (v: number | null | undefined, digits = 2) =>
	v === null || v === undefined || Number.isNaN(v)
		? "—"
		: `${fixed(v, digits)}×`;
export const perShare = (
	v: number | null | undefined,
	currency: string | null,
) =>
	v === null || v === undefined
		? "—"
		: `${v.toLocaleString(numLocale(), { maximumFractionDigits: 2, minimumFractionDigits: 2 })}${currency ? ` ${currency}` : ""}`;

/* ───────── fair value history + reverse DCF ───────── */

export interface FairValuePoint {
	fiscal_year: number;
	date: string;
	date_estimated: boolean;
	backfilled: boolean;
	plotted: boolean;
	filing: { id: string | null; title: string | null; released_at: string | null };
	risk_free: { value: number | null; as_of: string | null; basis?: string; url?: string; note?: string };
	metric?: "per_share" | "equity_value" | "enterprise_value";
	base?: number | null;
	bear?: number | null;
	bull?: number | null;
	split_factor?: number;
	inputs?: { growth_start: number; margin_start: number; margin_target: number; terminal_growth: number; wacc: number; tax_rate: number; years: number };
	shares?: { value: number | null };
	notes?: string[];
	error?: string;
}
export interface FairValueHistory {
	company: { id: string; slug: string; name: string };
	metric: "per_share" | "equity_value" | "enterprise_value" | null;
	currency: string | null;
	points: FairValuePoint[];
	/** set for banks and insurers: the reason why there is no cash-flow valuation */
	not_applicable?: string;
	splits: { between: [number, number]; ratio: number; observed: number }[];
	method: Record<string, string>;
	/** weekly stored closes converted to the reporting currency (opt-in provider; never exported) */
	stored_prices?: { points: { date: string; price: number }[]; currency?: string | null; basis?: string; latest?: StoredPrice | null; note?: string } | null;
}
export interface ReverseDcf {
	metric: "per_share" | "equity_value";
	target: number;
	model_value: number | null;
	margin_of_safety: number | null;
	wacc: number;
	years: number;
	terminal_growth: number;
	held: Record<string, number | null>;
	implied: Record<string, { field: string; value: number | null; status: "solved" | "below_range" | "above_range" | "undefined" }>;
	explanation: string;
	price_source: string;
	price_used?: number | null;
}

const qsOf = (p: Record<string, number | undefined>) =>
	new URLSearchParams(
		Object.entries(p)
			.filter(([, v]) => v !== undefined && v !== null && !Number.isNaN(v))
			.map(([k, v]) => [k, String(v)]),
	).toString();

export const qfv = {
	history: (id: string, p: { terminal_growth?: number; margin_target?: number; wacc?: number; years?: number }) => {
		const qs = qsOf(p);
		return queryOptions({
			queryKey: ["analysis", "fair-value-history", id, qs],
			queryFn: () => getJson<FairValueHistory>(`/v1/companies/${id}/analysis/fair-value-history${qs ? `?${qs}` : ""}`),
			enabled: !!id,
			retry,
			staleTime: 300_000,
			placeholderData: keepPreviousData,
		});
	},
	reverse: (id: string, price: number | undefined, overrides: DcfParams) =>
		queryOptions({
			queryKey: ["analysis", "reverse-dcf", id, price, overrides],
			// GET (simple request, no CORS preflight); POST with a JSON body exists for API clients
			queryFn: () =>
				getJson<ReverseDcf>(
					`/v1/companies/${id}/analysis/reverse-dcf?${qsOf({ ...(overrides as Record<string, number | undefined>), price })}`,
				),
			enabled: !!id && !!price && price > 0,
			retry,
			staleTime: 300_000,
			placeholderData: keepPreviousData,
		}),
};

/** Parse pasted `date,price` lines (ISO date; comma, semicolon or tab). Same rules as app/analysis/prices.py. */
export function parsePrices(text: string, max = 5000): { date: string; price: number }[] {
	const sample = text.slice(0, 2000);
	const delim = (sample.match(/;/g)?.length ?? 0) > (sample.match(/,/g)?.length ?? 0) ? ";" : sample.includes("\t") ? "\t" : ",";
	const out: { date: string; price: number }[] = [];
	for (const line of text.split(/\r?\n/)) {
		const [d, p] = line.split(delim).map((s) => s?.trim());
		if (!d || !p || !/^\d{4}-\d{2}-\d{2}/.test(d)) continue;
		const v = Number(p.replace(/\s/g, ""));
		if (Number.isFinite(v) && v > 0) out.push({ date: d.slice(0, 10), price: v });
		if (out.length >= max) break;
	}
	return out.sort((a, b) => a.date.localeCompare(b.date));
}
