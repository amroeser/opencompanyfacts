/* Shared navigation for the settings pages: AI, Data sources & API keys, Digest. */
import { Link, useRouterState } from "@tanstack/react-router";
import { useT } from "#/lib/i18n";

const TABS = [
	{ to: "/settings/ai", label: { en: "AI", de: "KI" } },
	{ to: "/settings/data-sources", label: { en: "Data sources & API keys", de: "Datenquellen & API-Schlüssel" } },
	{ to: "/settings/digest", label: { en: "Digest", de: "Digest" } },
] as const;

export function SettingsNav() {
	const path = useRouterState({ select: (s) => s.location.pathname });
	const tt = useT();
	return (
		<nav aria-label={tt("Settings", "Einstellungen")} className="mt-4 border-b">
			<ul className="-mb-px flex flex-wrap gap-1">
				{TABS.map((t) => {
					const active = path === t.to;
					return (
						<li key={t.to}>
							<Link
								to={t.to}
								aria-current={active ? "page" : undefined}
								className={`inline-flex h-10 items-center border-b-2 px-3 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${
									active ? "border-brand text-foreground" : "border-transparent text-muted-foreground hover:text-foreground"
								}`}
							>
								{tt(t.label.en, t.label.de)}
							</Link>
						</li>
					);
				})}
			</ul>
		</nav>
	);
}
