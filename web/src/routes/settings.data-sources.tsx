import { createFileRoute, Link } from "@tanstack/react-router";
import { ExternalLink, KeyRound, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useId, useState } from "react";

import { SettingsNav } from "#/components/of/settings-nav";
import { Page } from "#/components/of/shell";
import { Button } from "#/components/ui/button";
import { Card } from "#/components/ui/card";
import { Input } from "#/components/ui/input";
import { Label } from "#/components/ui/label";
import { tr, useT } from "#/lib/i18n";
import { readAdminToken, type SourceKey, SourceKeyError, type SourceKeyList, sourceKeys, writeAdminToken } from "#/lib/source-keys-api";

export const Route = createFileRoute("/settings/data-sources")({
	head: () => ({ meta: [{ title: tr("Data sources & API keys · Open Company Facts", "Datenquellen & API-Schlüssel · Open Company Facts") }, { name: "robots", content: "noindex" }] }),
	component: DataSourcesPage,
});

const sel = "h-9 w-full rounded-md border border-input bg-background px-2 text-sm";

function DataSourcesPage() {
	const tx = useT();
	const [token, setToken] = useState("");
	const [draft, setDraft] = useState("");
	const [data, setData] = useState<SourceKeyList | null>(null);
	const [error, setError] = useState("");
	const [loading, setLoading] = useState(false);

	const load = useCallback((t: string) => {
		setLoading(true);
		sourceKeys
			.list(t)
			.then((r) => {
				setData(r);
				setError("");
			})
			.catch((e: unknown) => {
				setData(null);
				if (e instanceof SourceKeyError && e.status === 401) {
					writeAdminToken("");
					setToken("");
					setError(tr("The admin token was not accepted.", "Das Admin-Token wurde nicht akzeptiert."));
				} else setError(tr(`Could not load the keys: ${(e as Error).message}`, `Die Schlüssel konnten nicht geladen werden: ${(e as Error).message}`));
			})
			.finally(() => setLoading(false));
	}, []);

	useEffect(() => {
		const t = readAdminToken();
		setToken(t);
		if (t) load(t);
	}, [load]);

	const groups = new Map<string, SourceKey[]>();
	for (const k of data?.items ?? []) {
		const g = k.used_by[0] ?? "other";
		groups.set(g, [...(groups.get(g) ?? []), k]);
	}

	return (
		<Page>
			<header>
				<h1 className="font-display text-headline font-semibold">{tx("Data sources & API keys", "Datenquellen & API-Schlüssel")}</h1>
				<p className="mt-2 max-w-[65ch] text-muted-foreground">
					{tx(
						"Keys, contacts and opt-in switches for external data sources. A value saved here is stored encrypted on this server and wins over the environment variable of the same name. Saved values are never shown again, exported or passed to AI tools. Keys for AI models are on",
						"Schlüssel, Kontakte und Opt-in-Schalter für externe Datenquellen. Ein hier gespeicherter Wert liegt verschlüsselt auf diesem Server und hat Vorrang vor der gleichnamigen Umgebungsvariablen. Gespeicherte Werte werden nie wieder angezeigt, exportiert oder an KI-Werkzeuge weitergegeben. Schlüssel für KI-Modelle stehen unter",
					)}{" "}
					<Link to="/settings/ai" className="text-link underline-offset-2 hover:underline">{tx("Settings › AI", "Einstellungen › KI")}</Link>.
				</p>
				<SettingsNav />
			</header>

			{!token ? (
				<Card className="mt-6 max-w-md space-y-3 p-4">
					<h2 className="flex items-center gap-2 text-base font-semibold">
						<ShieldCheck className="size-4" aria-hidden="true" />
						{tx("Administrators only", "Nur für Administratoren")}
					</h2>
					<form
						className="space-y-2"
						onSubmit={(e) => {
							e.preventDefault();
							const t = draft.trim();
							if (!t) return;
							writeAdminToken(t);
							setToken(t);
							setDraft("");
							load(t);
						}}
					>
						<Label htmlFor="ds-admin">{tx("Admin token", "Admin-Token")}</Label>
						<Input id="ds-admin" name="admin-token" type="password" autoComplete="current-password" spellCheck={false} value={draft} onChange={(e) => setDraft(e.target.value)} />
						<p className="text-xs text-muted-foreground">{tx("The admin token chosen when this instance was set up. Kept for this browser session only.", "Das bei der Einrichtung dieser Instanz gewählte Admin-Token. Wird nur für diese Browsersitzung behalten.")}</p>
						<Button type="submit">{tx("Unlock", "Entsperren")}</Button>
						<p className="text-sm text-danger" role="alert">
							{error}
						</p>
					</form>
				</Card>
			) : (
				<div className="mt-6 space-y-8">
					<div className="flex flex-wrap items-center justify-between gap-3">
						<p className="text-sm text-muted-foreground" aria-live="polite">
							{loading ? tx("Loading…", "Wird geladen …") : data ? tx(`${data.items.length} keys · ${data.items.filter((k) => k.status !== "missing").length} configured`, `${data.items.length} Schlüssel · ${data.items.filter((k) => k.status !== "missing").length} eingerichtet`) : ""}
						</p>
						<Button
							type="button"
							variant="ghost"
							onClick={() => {
								writeAdminToken("");
								setToken("");
								setData(null);
							}}
						>
							{tx("Lock", "Sperren")}
						</Button>
					</div>
					{error && (
						<p className="rounded-md border border-danger bg-danger-soft p-3 text-sm" role="alert">
							{error}
						</p>
					)}
					{data && !data.can_store && (
						<Card className="space-y-1 border-warning bg-warning-soft p-4" role="note">
							<h2 className="text-base font-semibold">{tx("Env-only mode", "Nur Umgebungsvariablen")}</h2>
							<p className="text-sm">
								{tx("This server cannot store keys because", "Dieser Server kann keine Schlüssel speichern, weil")} <code className="font-mono">OPENCOMPANYFACTS_SECRET_KEY</code>{" "}
								{tx(
									"is not set. Set each key as an environment variable (the name is shown on its card) or in",
									"nicht gesetzt ist. Jeden Schlüssel als Umgebungsvariable setzen (der Name steht auf seiner Karte) oder in",
								)}{" "}
								<code className="font-mono">.env</code>
								{tx(", or set the secret, for example with", ", oder das Geheimnis setzen, zum Beispiel mit")}{" "}
								<code className="font-mono">{"python -c \"import secrets; print(secrets.token_urlsafe(32))\""}</code>
								{tx(", and restart the API.", ", und die API neu starten.")}
							</p>
						</Card>
					)}
					{[...groups.entries()].map(([group, keys]) => (
						<section key={group} aria-labelledby={`g-${group.replace(/\W+/g, "-")}`} className="space-y-3">
							<h2 id={`g-${group.replace(/\W+/g, "-")}`} className="caps">
								{group === "other" ? tx("other", "Sonstige") : group}
							</h2>
							<div className="grid gap-4 lg:grid-cols-2">
								{keys.map((k) => (
									<KeyCard key={k.name} k={k} token={token} canStore={!!data?.can_store} onChange={() => load(token)} />
								))}
							</div>
						</section>
					))}
				</div>
			)}
		</Page>
	);
}

function StatusBadge({ k }: { k: SourceKey }) {
	const t = useT();
	const [cls, text] =
		k.status === "set"
			? ["bg-success-soft text-success", t("Saved here", "Hier gespeichert")]
			: k.status === "env"
				? ["bg-info-soft text-foreground", t("From environment", "Aus der Umgebung")]
				: k.required
					? ["bg-danger-soft text-danger", t("Missing, required", "Fehlt, erforderlich")]
					: ["bg-muted text-muted-foreground", t("Not set", "Nicht gesetzt")];
	return <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${cls}`}>{text}</span>;
}

function KeyCard({ k, token, canStore, onChange }: { k: SourceKey; token: string; canStore: boolean; onChange: () => void }) {
	const t = useT();
	const id = useId();
	const [value, setValue] = useState(k.choices ? (k.masked ?? "") : "");
	const [msg, setMsg] = useState<{ ok: boolean | null; text: string } | null>(null);
	const [busy, setBusy] = useState(false);
	const run = async (fn: () => Promise<void>) => {
		setBusy(true);
		try {
			await fn();
		} catch (e) {
			setMsg({ ok: false, text: (e as Error).message });
		} finally {
			setBusy(false);
		}
	};
	return (
		<Card role="group" aria-labelledby={`${id}-h`} className="flex flex-col gap-3 p-4">
			<div className="flex flex-wrap items-start justify-between gap-2">
				<div>
					<h3 id={`${id}-h`} className="flex items-center gap-2 font-semibold">
						<KeyRound className="size-4 text-muted-foreground" aria-hidden="true" />
						{k.label}
					</h3>
					<p className="mt-0.5 font-mono text-xs text-muted-foreground">{k.env_var}</p>
				</div>
				<StatusBadge k={k} />
			</div>
			<p className="text-sm text-muted-foreground">{k.signup_note}</p>
			{k.masked && (
				<p className="text-sm">
					{t("Current value", "Aktueller Wert")}: <span className="font-mono">{k.masked}</span>
				</p>
			)}
			{k.stored_unreadable && (
				<p className="text-sm text-warning" role="note">
					{t("A saved value exists but cannot be read with the current secret. Save it again or remove it.", "Ein gespeicherter Wert ist vorhanden, lässt sich mit dem aktuellen Geheimnis aber nicht lesen. Erneut speichern oder entfernen.")}
				</p>
			)}
			<form
				className="space-y-2"
				onSubmit={(e) => {
					e.preventDefault();
					run(async () => {
						await sourceKeys.save(token, k.name, value);
						if (!k.choices) setValue("");
						setMsg({ ok: true, text: t("Saved.", "Gespeichert.") });
						onChange();
					});
				}}
			>
				<Label htmlFor={id}>{k.status === "missing" ? t("Value", "Wert") : t("New value", "Neuer Wert")}</Label>
				{k.choices ? (
					<select id={id} className={sel} value={value} onChange={(e) => setValue(e.target.value)} disabled={!canStore || busy}>
						{k.choices.map((c) => (
							<option key={c} value={c}>
								{c === "" ? t("Off", "Aus") : c}
							</option>
						))}
					</select>
				) : (
					<Input
						id={id}
						name={id}
						type={k.secret ? "password" : "text"}
						autoComplete="off"
						spellCheck={false}
						value={value}
						onChange={(e) => setValue(e.target.value)}
						disabled={!canStore || busy}
						placeholder={canStore ? undefined : t(`Set ${k.env_var} on the server…`, `${k.env_var} auf dem Server setzen …`)}
					/>
				)}
				<div className="flex flex-wrap gap-2">
					<Button type="submit" size="sm" disabled={!canStore || busy || (!k.choices && !value.trim())}>
						{t("Save", "Speichern")}
					</Button>
					{k.has_test && (
						<Button
							type="button"
							size="sm"
							variant="outline"
							disabled={busy || k.status === "missing"}
							onClick={() =>
								run(async () => {
									const r = await sourceKeys.test(token, k.name);
									setMsg({ ok: r.ok, text: r.message });
									onChange();
								})
							}
						>
							{t("Test", "Testen")}
						</Button>
					)}
					{k.status === "set" && (
						<Button
							type="button"
							size="sm"
							variant="ghost"
							disabled={busy}
							onClick={() =>
								run(async () => {
									await sourceKeys.remove(token, k.name);
									setMsg({ ok: true, text: t("Removed. The environment value applies again, if one is set.", "Entfernt. Der Wert aus der Umgebung gilt wieder, sofern einer gesetzt ist.") });
									onChange();
								})
							}
						>
							{t("Remove", "Entfernen")}
						</Button>
					)}
				</div>
				<p aria-live="polite" className={`min-h-5 text-sm ${msg?.ok === false ? "text-danger" : msg?.ok ? "text-success" : "text-muted-foreground"}`}>
					{msg?.text ?? (k.last_test_at ? `${k.last_test_ok ? t("Last test passed", "Letzter Test bestanden") : t("Last test failed", "Letzter Test fehlgeschlagen")} (${k.last_test_at.slice(0, 16).replace("T", " ")} UTC).` : "")}
				</p>
			</form>
			<div className="mt-auto space-y-1 border-t pt-3 text-xs text-muted-foreground">
				<p>{k.licence_note}</p>
				<p>
					{t("Used by", "Genutzt von")}: {k.used_by.join(", ")} ·{" "}
					<a href={k.help_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-link underline-offset-2 hover:underline">
						{t("How to get it", "Anleitung zum Erhalt")}
						<ExternalLink className="size-3" aria-hidden="true" />
						<span className="sr-only">{t("(opens in a new tab)", "(öffnet in einem neuen Tab)")}</span>
					</a>
				</p>
			</div>
		</Card>
	);
}
