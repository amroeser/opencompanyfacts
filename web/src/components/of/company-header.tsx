/* S03 header: identity, listing status, index memberships, latest stored price, actions.
 * Identifiers moved to the overview's "Profile & identifiers" card; the header answers "who is this, where is it listed,
 * what does it trade at" in two lines. Section navigation lives in company-nav.tsx. */
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Code2, Rss } from "lucide-react";

import { cn } from "#/lib/utils";
import { fixed } from "#/lib/format";
import { currentLang, numLocale, regionName, scale, useLang, useT, type T, apiFetch } from "#/lib/i18n";
import { API_URL, type Company, companyFeedUrl } from "#/lib/api";
import { qp } from "#/lib/prices-api";
import { displayPath, qOics } from "#/lib/oics-api";
import { Button } from "#/components/ui/button";
import { Skeleton } from "#/components/ui/skeleton";
import { StatusPill } from "./data";
import { Breadcrumbs } from "./shell";
import { FollowButton } from "./follow-button";
import { CompanyLogo } from "./company-logo";
import { CompanySectionNav } from "./company-nav";
import { FreshnessBadge } from "./freshness-badge";

interface IndexMembership { code: string; name: string; as_of: string | null }

export function useCompanyIndices(companyId: string | undefined) {
	return useQuery({
		queryKey: ["company-indices", companyId],
		queryFn: async () => {
			const r = await apiFetch(`${API_URL}/v1/companies/${companyId}/indices`);
			if (!r.ok) return [] as IndexMembership[];
			return (await r.json()) as IndexMembership[];
		},
		enabled: !!companyId,
		staleTime: 600_000,
	});
}

const STATUS_LABEL = (t: T): Record<string, string> => ({
	listed: t("Listed", "Börsennotiert"),
	delisted: t("Delisted", "Delistet"),
	suspended: t("Suspended", "Handel ausgesetzt"),
	debt_only: t("Debt issuer", "Anleiheemittent"),
	inactive: t("Inactive entity", "Inaktive Gesellschaft"),
	unknown: t("Listing status unknown", "Börsenstatus unbekannt"),
});

export function formatPrice(v: number, currency: string | null) {
	const n = v.toLocaleString(numLocale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 });
	if (currentLang() === "de") return `${n}${currency ? `\u00a0${currency}` : ""}`;
	return `${currency ? `${currency} ` : ""}${n}`;
}

export function compactMoney(v: number, currency: string | null) {
	const abs = Math.abs(v);
	const [d, s] = abs >= 1e12 ? [1e12, "tn" as const] : abs >= 1e9 ? [1e9, "bn" as const] : abs >= 1e6 ? [1e6, "m" as const] : [1, null];
	const n = (v / d).toLocaleString(numLocale(), { maximumFractionDigits: 1 });
	if (currentLang() === "de") return `${n}${s ? `\u00a0${scale(s)}` : ""}${currency ? `\u00a0${currency}` : ""}`;
	return `${currency ? `${currency} ` : ""}${n}${s ?? ""}`;
}

export function CompanyHeader({ company: c }: { company: Company }) {
	const t = useT();
	const [lang] = useLang();
	const status = c.listing_status;
	const indices = useCompanyIndices(c.id);
	const market = useQuery({ ...qp.market(c.id), retry: false });
	const m = market.data;
	const mcap = m?.metrics.find((x) => x.code === "market_cap")?.value ?? null;
	const oics = useQuery(qOics.company(c.slug));
	const oicsName = oics.data ? displayPath(oics.data.path).map((p) => p.name).slice(-1)[0] : null;
	// one label, shown once: the OICS name when it resolves, the filed industry when there is none (no swap on screen)
	const industry = oics.isPending ? null : (oicsName ?? c.industry?.label ?? null);
	return (
		<header>
			{/* the same sans breadcrumb as list pages; mono stays for figures, codes and dates */}
			<Breadcrumbs items={[{ label: t("Companies", "Unternehmen"), to: "/companies" }, ...(c.country_name || c.country_code ? [{ label: regionName(c.country_code, c.country_name, lang) as string }] : []), { label: c.name }]} />

			<div className="mt-2 flex flex-col gap-5 sm:flex-row sm:items-start sm:justify-between sm:gap-8">
				<div className="flex min-w-0 flex-1 gap-4">
					<CompanyLogo name={c.name} logoUrl={c.logo?.url} size="lg" />
					<div className="min-w-0">
						<div className="flex flex-wrap items-center gap-x-3 gap-y-2">
							<h1 className="min-w-0 font-display text-xl break-words text-balance">{c.name}</h1>
							<StatusPill kind={status === "listed" ? "listed" : status === "suspended" ? "suspended" : "delisted"}>
								{STATUS_LABEL(t)[status] ?? status}
							</StatusPill>
							<FreshnessBadge companyId={c.id} />
						</div>
						{/* one line whatever arrives: the industry gives way (truncates) instead of wrapping the line */}
						<p className="mt-1.5 flex gap-x-4 text-sm whitespace-nowrap text-muted-foreground">
							{c.ticker && (
								<span className="shrink-0">
									<span className="sr-only">{t("Ticker ", "Ticker ")}</span>
									<span className="font-mono text-foreground" translate="no">{c.ticker}</span>
									{c.mic && <> {t("on", "an")} <span className="font-mono" translate="no">{c.mic}</span></>}
								</span>
							)}
							{oics.isPending ? (
								<Skeleton className="h-4 w-32 shrink self-center" aria-hidden="true" />
							) : industry ? (
								<span className="max-w-[40ch] min-w-0 truncate" title={industry}>{industry}</span>
							) : null}
							{(c.country_name || c.country_code) && <span className="shrink-0">{regionName(c.country_code, c.country_name, lang)}</span>}
						</p>
						{/* one chip row (it scrolls sideways when there are more chips than room), so the skeleton and the chips
						    are the same height and the tabs below do not jump */}
						{indices.isPending && <Skeleton className="mt-3 h-7 w-48 max-w-full rounded-full" aria-hidden="true" />}
						{indices.data && indices.data.length > 0 && (
							<ul aria-label={t("Index memberships", "Indexzugehörigkeiten")} className="mt-3 flex h-7 max-w-full gap-1.5 overflow-x-auto [scrollbar-width:none]">
								{indices.data.map((i) => (
									<li key={i.code} className="shrink-0">
										<Link
											to="/indices/$code"
											params={{ code: i.code }}
											title={`${i.name}${i.as_of ? t(`, members as of ${i.as_of}`, `, Mitglieder per ${i.as_of}`) : ""}`}
											className="inline-flex h-7 items-center rounded-full border px-2.5 text-xs font-medium hover:border-brand hover:bg-brand-soft"
										>
											{i.name}
										</Link>
									</li>
								))}
							</ul>
						)}
					</div>
				</div>

				<div className="flex shrink-0 flex-col items-start gap-4 sm:items-end">
					{/* price, change and date, market cap: three fixed lines (28 + 2 + 16 + 16 px), the skeleton the same, and
					    narrower than the action row, so neither the height nor the column width moves when prices arrive */}
					{market.isPending && (
						<div className="flex h-[3.875rem] flex-col items-start sm:items-end" aria-hidden="true">
							<Skeleton className="my-0.5 h-6 w-32" />
							<Skeleton className="mt-1 h-3.5 w-40" />
							<Skeleton className="mt-0.5 h-3.5 w-36" />
						</div>
					)}
					{m?.last_close != null && (
						<div className="h-[3.875rem] whitespace-nowrap sm:text-right" role="group" aria-label={t("Latest stored share price", "Letzter gespeicherter Aktienkurs")}>
							<p className="font-mono text-lg font-semibold tracking-tight">{formatPrice(m.last_close, m.currency)}</p>
							<p className="mt-0.5 font-mono text-xs text-muted-foreground">
								{m.change_pct_1d != null && (
									<span className={cn("mr-2", m.change_pct_1d >= 0 ? "text-success" : "text-danger")}>
										{m.change_pct_1d >= 0 ? "+" : ""}{fixed(m.change_pct_1d * 100, 2)}%
									</span>
								)}
								{t("close", "Schluss")} {m.last_date}
								{/* same rule as the "out of date" badge at the price chart (app/prices/freshness.py); here the short form */}
								{m.stale && <span className="ml-1 text-warning">· {t("out of date", "veraltet")}</span>}
							</p>
							{mcap != null && <p className="font-mono text-xs text-muted-foreground">{t("mkt cap", "Marktkap.")} {compactMoney(mcap, m.currency)}</p>}
						</div>
					)}
					<div className="flex flex-wrap items-center gap-2">
						<FollowButton slug={c.slug} name={c.name} />
						{/* no account needed: new filings of this company as an Atom feed */}
						<Button variant="outline" size="icon" asChild>
							<a href={companyFeedUrl(c.id)} type="application/atom+xml" title={t("Subscribe to new filings in a feed reader", "Neue Veröffentlichungen im Feedreader abonnieren")}>
								<Rss aria-hidden="true" />
								<span className="sr-only">{t(`Feed of new filings by ${c.name} (Atom)`, `Feed der neuen Veröffentlichungen von ${c.name} (Atom)`)}</span>
							</a>
						</Button>
						<Button variant="outline" asChild>
							<Link to="/companies/$slug/api" params={{ slug: c.slug }} title={t("Use this company's data from code or an AI assistant", "Daten dieses Unternehmens per Code oder KI-Assistent nutzen")}>
								<Code2 aria-hidden="true" />
								API
							</Link>
						</Button>
					</div>
				</div>
			</div>
		</header>
	);
}

/** Section navigation (kept under its old name for the layout). */
export function CompanyTabs({ company: c }: { company: Company }) {
	const market = useQuery({ ...qp.market(c.id), retry: false });
	const m = market.data;
	return (
		<CompanySectionNav
			slug={c.slug}
			name={c.name}
			logoUrl={c.logo?.url}
			filingsCount={c.filings_count}
			priceLabel={m?.last_close != null ? formatPrice(m.last_close, m.currency) : null}
		/>
	);
}
