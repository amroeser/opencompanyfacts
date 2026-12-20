import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link } from "@tanstack/react-router";
import { UnsavedScope, useDirty } from "#/lib/unsaved-guard";
import { KeyRound, ShieldCheck, Terminal } from "lucide-react";
import { useEffect, useId, useState } from "react";

import { SettingsNav } from "#/components/of/settings-nav";
import { Page } from "#/components/of/shell";
import { Button } from "#/components/ui/button";
import { Card } from "#/components/ui/card";
import { Input } from "#/components/ui/input";
import { Label } from "#/components/ui/label";
import { type T, tr, useT, numLocale } from "#/lib/i18n";
import {
	type AdminAi,
	adminAi,
	byokModels,
	byokTest,
	claudeCodeStatus,
	type ModelOpt,
	qv,
	readByok,
	writeByok,
} from "#/lib/valuation-api";

export const Route = createFileRoute("/settings/ai")({
	head: () => ({
		meta: [
			{ title: tr("AI settings · Open Company Facts", "KI-Einstellungen · Open Company Facts") },
			{ name: "robots", content: "noindex" },
		],
	}),
	component: AiSettingsPage,
});

const TOKEN_SLOT = "opencompanyfacts.adminToken";
function readToken() {
	try {
		return sessionStorage.getItem(TOKEN_SLOT) ?? "";
	} catch {
		return "";
	}
}
function writeToken(v: string) {
	try {
		if (v) sessionStorage.setItem(TOKEN_SLOT, v);
		else sessionStorage.removeItem(TOKEN_SLOT);
	} catch {
		/* not remembered */
	}
}

/** Provider presets: what each needs and where it runs. */
const presets = (t: T): Record<
	string,
	{
		label: string;
		base?: string;
		needsBase?: boolean;
		keyLabel: string;
		keyOptional?: boolean;
		hint: string;
	}
> => ({
	anthropic: {
		label: "Anthropic API (Claude)",
		keyLabel: t("API key", "API-Schlüssel"),
		hint: t("Billed per token to the key's Anthropic account.", "Abrechnung pro Token über das Anthropic-Konto des Schlüssels."),
	},
	openai_compatible: {
		label: t("OpenAI-compatible (any base URL)", "OpenAI-kompatibel (beliebige Basis-URL)"),
		needsBase: true,
		keyLabel: t("API key", "API-Schlüssel"),
		keyOptional: true,
		hint: t("Any endpoint with /v1/chat/completions and /v1/models.", "Jeder Endpunkt mit /v1/chat/completions und /v1/models."),
	},
	ollama: {
		label: t("Ollama (local)", "Ollama (lokal)"),
		base: "http://localhost:11434/v1",
		needsBase: true,
		keyLabel: t("API key (usually none)", "API-Schlüssel (meist keiner)"),
		keyOptional: true,
		hint: t("Runs on your machine; nothing leaves it.", "Läuft auf Ihrem Rechner; nichts verlässt ihn."),
	},
	lmstudio: {
		label: t("LM Studio (local)", "LM Studio (lokal)"),
		base: "http://localhost:1234/v1",
		needsBase: true,
		keyLabel: t("API key (usually none)", "API-Schlüssel (meist keiner)"),
		keyOptional: true,
		hint: t("Start the LM Studio server first.", "Zuerst den LM-Studio-Server starten."),
	},
	claude_code: {
		label: t("Claude Code (subscription)", "Claude Code (Abo)"),
		keyLabel: t("Token from `claude setup-token`", "Token aus `claude setup-token`"),
		keyOptional: true,
		hint: t("Uses the official claude CLI with your Pro/Max subscription.", "Nutzt die offizielle claude-CLI mit Ihrem Pro/Max-Abo."),
	},
});
const sel =
	"h-9 w-full rounded-md border border-input bg-background px-2 text-sm";

type AiStatusData = NonNullable<ReturnType<typeof useAiStatus>["data"]>;
function useAiStatus() {
	return useQuery(qv.aiStatus());
}

/** One sentence on whether AI works here and through what: the instance setting, a key in this browser, or nothing yet.
 * The Claude Code card below only says whether that provider may be chosen, never that AI is on. */
function availability(
	st: AiStatusData,
	ccUsable: boolean,
	own: { key: string; provider: string },
	t: T,
): string {
	const PRESETS = presets(t);
	if (st.enabled) {
		const via =
			st.provider === "claude_code"
				? t("Claude Code on the server", "Claude Code auf dem Server")
				: (PRESETS[st.provider]?.label ?? st.provider);
		return t(
			`AI is on for everyone: ${via}, model ${st.model || "default"}.`,
			`KI ist für alle eingeschaltet: ${via}, Modell ${st.model || "Standard"}.`,
		);
	}
	if (own.key)
		return t(
			`AI is off for the instance, but this browser has your own ${PRESETS[own.provider]?.label ?? own.provider} key: your AI requests use it.`,
			`KI ist für die Instanz ausgeschaltet, aber dieser Browser hat Ihren eigenen Schlüssel für ${PRESETS[own.provider]?.label ?? own.provider}: Ihre KI-Anfragen nutzen ihn.`,
		);
	return ccUsable
		? t(
				"AI is off: no provider is set for this instance. Add your own key below, or save a Claude Code token to use your subscription.",
				"KI ist ausgeschaltet: Für diese Instanz ist kein Anbieter eingerichtet. Unten einen eigenen Schlüssel hinterlegen oder ein Claude-Code-Token speichern, um Ihr Abo zu nutzen.",
			)
		: t(
				"AI is off: no provider is set for this instance. Add your own key below to use the AI features.",
				"KI ist ausgeschaltet: Für diese Instanz ist kein Anbieter eingerichtet. Unten einen eigenen Schlüssel hinterlegen, um die KI-Funktionen zu nutzen.",
			);
}

function AiSettingsPage() {
	const t = useT();
	const status = useAiStatus();
	const cc = useQuery({
		queryKey: ["ai", "claude-code"],
		queryFn: claudeCodeStatus,
		staleTime: 60_000,
	});
	// re-read after every save in this page (they invalidate ["ai"])
	const own = useQuery({
		queryKey: ["ai", "byok-local"],
		queryFn: () => readByok(),
		staleTime: 0,
	});
	// one "unsaved changes" question for the three forms on this page
	return (
		<UnsavedScope>
		<Page>
			<header>
				<h1 className="font-display text-headline font-semibold">{t("AI", "KI")}</h1>
				<p className="mt-2 max-w-[65ch] text-muted-foreground">
					{t(
						"AI features are optional: the automated research report, drafting and reviewing sections with sources, explaining a number and answering questions about filings. Everything else works without them. Keys for data sources are on",
						"KI-Funktionen sind optional: der automatische Research-Bericht, das Entwerfen und Prüfen von Abschnitten mit Quellen, das Erklären einer Zahl und Antworten auf Fragen zu Berichten. Alles andere funktioniert ohne sie. Schlüssel für Datenquellen stehen unter",
					)}{" "}
					<Link
						to="/settings/data-sources"
						className="text-link underline-offset-2 hover:underline"
					>
						{t("Settings › Data sources & API keys", "Einstellungen › Datenquellen & API-Schlüssel")}
					</Link>
					.
				</p>
				<SettingsNav />
			</header>
			<Card className="mt-6 space-y-2 p-4">
				<h2 className="text-base font-semibold">{t("Status", "Status")}</h2>
				{status.data ? (
					<>
						<p className="text-sm">
							{availability(
								status.data,
								!!(cc.data?.allowed && cc.data.found),
								own.data ?? { key: "", provider: "" },
								t,
							)}{" "}
							{status.data.monthly_token_budget
								? t(
										`Tokens this month: ${status.data.usage_this_month.toLocaleString(numLocale())} of ${status.data.monthly_token_budget.toLocaleString(numLocale())}.`,
										`Tokens in diesem Monat: ${status.data.usage_this_month.toLocaleString(numLocale())} von ${status.data.monthly_token_budget.toLocaleString(numLocale())}.`,
									)
								: ""}
						</p>
						<p className="text-sm text-muted-foreground">
							{status.data.data_notice}
						</p>
					</>
				) : status.isError ? (
					<p className="text-sm" role="alert">
						{t(
							"The AI status could not be loaded. Reload the page; if it stays, the server may be restarting.",
							"Der KI-Status konnte nicht geladen werden. Seite neu laden; bleibt der Fehler, startet der Server womöglich gerade neu.",
						)}
					</p>
				) : (
					<p className="text-sm text-muted-foreground">{t("Loading…", "Wird geladen…")}</p>
				)}
			</Card>
			<Card className="mt-6 space-y-2 p-4">
				<h2 className="flex items-center gap-2 text-base font-semibold">
					<Terminal className="size-4" aria-hidden="true" />
					{t("Claude Code (subscription)", "Claude Code (Abo)")}
				</h2>
				{cc.data ? (
					<>
						<p className="text-sm">
							{cc.data.found
								? t(
										`CLI found on the server: ${cc.data.version ?? "version unknown"}.`,
										`CLI auf dem Server gefunden: ${cc.data.version ?? "Version unbekannt"}.`,
									)
								: t("CLI not found on the server. Install: ", "CLI auf dem Server nicht gefunden. Installation: ")}
							{!cc.data.found && (
								<code className="font-mono">{cc.data.install_hint}</code>
							)}{" "}
							{!cc.data.allowed
								? t(
										"Not available on this instance: the administrator has not allowed Claude Code.",
										"In dieser Instanz nicht verfügbar: Der Administrator hat Claude Code nicht freigegeben.",
									)
								: status.data?.enabled && status.data.provider === "claude_code"
									? t("In use for this instance.", "In dieser Instanz in Gebrauch.")
									: t(
											"Allowed here as a provider, but not in use yet: save your token below, or an administrator selects it in the instance settings.",
											"Hier als Anbieter erlaubt, aber noch nicht in Gebrauch: Token unten speichern oder ein Administrator wählt ihn in den Instanzeinstellungen.",
										)}
						</p>
						<p className="text-sm text-muted-foreground">
							{t(
								"Local login: the CLI uses the account logged in on the server. Headless or Docker: run",
								"Lokale Anmeldung: Die CLI nutzt das auf dem Server angemeldete Konto. Headless oder Docker:",
							)}{" "}
							<code className="font-mono">claude setup-token</code>{" "}
							{t(
								"on your own machine and paste the token. It is stored encrypted and handed only to the CLI process.",
								"auf dem eigenen Rechner ausführen und das Token einfügen. Es wird verschlüsselt gespeichert und nur an den CLI-Prozess übergeben.",
							)}{" "}
							{cc.data.notice}
						</p>
						{cc.data.allowed && cc.data.found && <ClaudeCodeToken />}
					</>
				) : (
					<p className="text-sm text-muted-foreground">{t("Checking…", "Wird geprüft…")}</p>
				)}
			</Card>
			{/* each card as tall as its own content, not stretched to its neighbour */}
			<div className="mt-6 grid items-start gap-6 lg:grid-cols-2">
				<PersonalKey
					allowed={status.data?.allow_byok ?? true}
					ccAllowed={!!cc.data?.allowed}
				/>
				<AdminSettings ccAllowed={!!cc.data?.allowed} />
			</div>
		</Page>
		</UnsavedScope>
	);
}

/** the token from `claude setup-token`, right where the provider is explained: kept in this browser like a personal key */
function ClaudeCodeToken() {
	const t = useT();
	const [token, setToken] = useState("");
	useDirty(!!token.trim());
	const [saved, setSaved] = useState(false);
	const [other, setOther] = useState("");
	const [msg, setMsg] = useState("");
	const qc = useQueryClient();
	useEffect(() => {
		const r = readByok();
		setSaved(r.provider === "claude_code" && !!r.key);
		setOther(r.key && r.provider !== "claude_code" ? r.provider : "");
	}, []);
	return (
		<form
			className="space-y-2 border-t pt-3"
			onSubmit={(e) => {
				e.preventDefault();
				if (!token.trim()) return;
				writeByok({
					key: token.replace(/\s+/g, ""),
					provider: "claude_code",
					model: "",
					base_url: "",
				});
				setToken("");
				setSaved(true);
				setOther("");
				setMsg(
					t(
						"Saved in this browser. AI reports now run with your subscription.",
						"In diesem Browser gespeichert. KI-Berichte laufen jetzt über Ihr Abo.",
					),
				);
				qc.invalidateQueries({ queryKey: ["ai"] });
			}}
		>
			<Label htmlFor="cc-token">{t("Token", "Token")}</Label>
			<div className="flex flex-wrap gap-2">
				<Input
					id="cc-token"
					name="claude-code-token"
					type="password"
					autoComplete="off"
					spellCheck={false}
					className="max-w-md"
					value={token}
					onChange={(e) => setToken(e.target.value)}
					placeholder={
						saved
							? t("Saved. Paste a new one to replace it…", "Gespeichert. Zum Ersetzen ein neues einfügen…")
							: t("Paste the token…", "Token einfügen…")
					}
					aria-describedby="cc-token-h"
				/>
				<Button type="submit" disabled={!token.trim()}>
					{t("Save token", "Token speichern")}
				</Button>
				{
					<Button
						type="button"
						variant="outline"
						onClick={async () => {
							if (!saved) {
								setMsg(
									t(
										"No Claude Code token is saved in this browser yet: paste it and click Save token first.",
										"In diesem Browser ist noch kein Claude-Code-Token gespeichert: zuerst einfügen und auf „Token speichern“ klicken.",
									),
								);
								return;
							}
							setMsg(t("Testing…", "Wird getestet…"));
							try {
								const r = await byokTest();
								setMsg(
									r.ok
										? t(`Works (${r.model}).`, `Funktioniert (${r.model}).`)
										: t(
												`Failed: ${r.message}. Run claude setup-token again and paste the new token.`,
												`Fehlgeschlagen: ${r.message}. claude setup-token erneut ausführen und das neue Token einfügen.`,
											),
								);
							} catch (e) {
								setMsg(
									t(
										`Failed: ${(e as Error).message}. Check the token and try again.`,
										`Fehlgeschlagen: ${(e as Error).message}. Token prüfen und erneut versuchen.`,
									),
								);
							}
						}}
					>
						{t("Test", "Testen")}
					</Button>
				}
			</div>
			<p className="text-sm">
				{saved
					? t("A Claude Code token is saved in this browser.", "In diesem Browser ist ein Claude-Code-Token gespeichert.")
					: other
						? t(
								`This browser holds a key for another provider (${other}); AI requests go there. Save the Claude Code token here to use your subscription.`,
								`Dieser Browser hat einen Schlüssel für einen anderen Anbieter (${other}); KI-Anfragen gehen dorthin. Das Claude-Code-Token hier speichern, um Ihr Abo zu nutzen.`,
							)
						: t("No token saved in this browser yet.", "In diesem Browser ist noch kein Token gespeichert.")}
			</p>
			<p id="cc-token-h" className="text-xs text-muted-foreground">
				{t(
					"The token starts with sk-ant-oat. Kept only in this browser and sent with each AI request; the server never stores it in the clear. Administrators can store it for the whole instance below instead.",
					"Das Token beginnt mit sk-ant-oat. Es bleibt nur in diesem Browser und wird mit jeder KI-Anfrage gesendet; der Server speichert es nie im Klartext. Administratoren können es stattdessen unten für die ganze Instanz hinterlegen.",
				)}
			</p>
			<p className="text-sm" aria-live="polite">
				{msg}
			</p>
		</form>
	);
}

function ModelPicker({
	id,
	value,
	onChange,
	options,
}: {
	id: string;
	value: string;
	onChange: (v: string) => void;
	options: ModelOpt[];
}) {
	const t = useT();
	const list = useId();
	return (
		<div className="space-y-1">
			<Label htmlFor={id}>{t("Model", "Modell")}</Label>
			{options.length > 0 ? (
				<select
					id={id}
					name={id}
					className={sel}
					value={value}
					onChange={(e) => onChange(e.target.value)}
				>
					{!options.some((o) => o.id === value) && (
						<option value={value}>{value || t("Choose…", "Auswählen…")}</option>
					)}
					{options.map((o) => (
						<option key={o.id} value={o.id}>
							{o.label}
						</option>
					))}
				</select>
			) : (
				<>
					<Input
						id={id}
						name={id}
						autoComplete="off"
						spellCheck={false}
						value={value}
						onChange={(e) => onChange(e.target.value)}
						list={list}
						placeholder={t("Load models or type a model ID…", "Modelle laden oder Modell-ID eingeben…")}
					/>
					<datalist id={list} />
				</>
			)}
		</div>
	);
}

function PersonalKey({
	allowed,
	ccAllowed,
}: {
	allowed: boolean;
	ccAllowed: boolean;
}) {
	const t = useT();
	const PRESETS = presets(t);
	const [b, setB] = useState({
		key: "",
		provider: "anthropic",
		model: "",
		base_url: "",
	});
	const [saved, setSaved] = useState("");
	const [models, setModels] = useState<ModelOpt[]>([]);
	const [msg, setMsg] = useState("");
	const [base, setBase] = useState({ provider: "anthropic", model: "", base_url: "" });
	const qc = useQueryClient();
	useEffect(() => {
		const r = readByok();
		setB({ ...r, key: "" });
		setBase({ provider: r.provider, model: r.model, base_url: r.base_url });
		setSaved(r.key);
	}, []);
	useDirty(
		!!b.key.trim() ||
			b.provider !== base.provider ||
			b.model !== base.model ||
			b.base_url !== base.base_url,
	);
	const p = PRESETS[b.provider];
	const providers = Object.keys(PRESETS).filter(
		(k) => k !== "claude_code" || ccAllowed,
	);
	return (
		<Card className="space-y-3 p-4">
			<h2 className="flex items-center gap-2 text-base font-semibold">
				<KeyRound className="size-4" aria-hidden="true" />
				{t("Your own provider", "Eigener Anbieter")}
			</h2>
			<p className="text-sm text-muted-foreground">
				{t(
					"Kept only in this browser and sent with each AI request. The server never stores or logs it.",
					"Bleibt nur in diesem Browser und wird mit jeder KI-Anfrage gesendet. Der Server speichert oder protokolliert ihn nie.",
				)}
			</p>
			{!allowed ? (
				<p className="text-sm text-warning">
					{t("This instance does not accept personal keys.", "Diese Instanz akzeptiert keine persönlichen Schlüssel.")}
				</p>
			) : (
				<form
					className="space-y-3"
					onSubmit={(e) => {
						e.preventDefault();
						const key = b.key.trim() || saved;
						writeByok(key ? { ...b, key } : null);
						setSaved(key);
						setBase({ provider: b.provider, model: b.model, base_url: b.base_url });
						setB({ ...b, key: "" });
						setMsg(key ? t("Saved in this browser.", "In diesem Browser gespeichert.") : t("Removed.", "Entfernt."));
						qc.invalidateQueries({ queryKey: ["ai"] });
					}}
				>
					<div className="space-y-1">
						<Label htmlFor="b-prov">{t("Provider", "Anbieter")}</Label>
						<select
							id="b-prov"
							name="provider"
							className={sel}
							value={b.provider}
							onChange={(e) => {
								setB({
									...b,
									provider: e.target.value,
									base_url: PRESETS[e.target.value].base ?? "",
									model: "",
								});
								setModels([]);
							}}
						>
							{providers.map((k) => (
								<option key={k} value={k}>
									{PRESETS[k].label}
								</option>
							))}
						</select>
						<p className="text-xs text-muted-foreground">{p.hint}</p>
					</div>
					{p.needsBase && (
						<div className="space-y-1">
							<Label htmlFor="b-base">{t("Base URL", "Basis-URL")}</Label>
							<Input
								id="b-base"
								name="base-url"
								type="url"
								inputMode="url"
								autoComplete="url"
								spellCheck={false}
								value={b.base_url}
								onChange={(e) => setB({ ...b, base_url: e.target.value })}
								placeholder="https://…/v1"
							/>
						</div>
					)}
					<div className="space-y-1">
						<Label htmlFor="b-key">{p.keyLabel}</Label>
						<Input
							id="b-key"
							name="api-key"
							type="password"
							autoComplete="off"
							spellCheck={false}
							value={b.key}
							onChange={(e) => setB({ ...b, key: e.target.value })}
							placeholder={
								saved
									? t(`Saved: ••••••••${saved.slice(-4)}`, `Gespeichert: ••••••••${saved.slice(-4)}`)
									: p.keyOptional
										? t("Optional…", "Optional…")
										: t("Paste your key…", "Schlüssel einfügen…")
							}
						/>
					</div>
					<ModelPicker
						id="b-model"
						value={b.model}
						onChange={(v) => setB({ ...b, model: v })}
						options={models}
					/>
					<div className="flex flex-wrap gap-2">
						<Button
							type="button"
							variant="outline"
							onClick={async () => {
								setMsg(t("Loading models…", "Modelle werden geladen…"));
								try {
									const r = await byokModels(
										b.provider,
										b.base_url,
										b.key.trim() || saved,
									);
									setModels(r.models);
									if (!b.model && r.models[0])
										setB((x) => ({ ...x, model: r.models[0].id }));
									setMsg(t(`${r.models.length} models loaded.`, `${r.models.length} Modelle geladen.`));
								} catch (e) {
									setMsg(
										t(
											`Could not load models: ${(e as Error).message}. Check the key and base URL, or type a model ID.`,
											`Modelle konnten nicht geladen werden: ${(e as Error).message}. Schlüssel und Basis-URL prüfen oder eine Modell-ID eingeben.`,
										),
									);
								}
							}}
						>
							{t("Load models", "Modelle laden")}
						</Button>
						<Button type="submit">{t("Save in browser", "Im Browser speichern")}</Button>
						{saved && (
							<>
								<Button
									type="button"
									variant="outline"
									onClick={async () => {
										setMsg(t("Testing…", "Wird getestet…"));
										try {
											const r = await byokTest();
											setMsg(
												r.ok
													? t(`Works (${r.model}).`, `Funktioniert (${r.model}).`)
													: t(
															`Failed: ${r.message}. Check the key and model, then save again.`,
															`Fehlgeschlagen: ${r.message}. Schlüssel und Modell prüfen, dann erneut speichern.`,
														),
											);
										} catch (e) {
											setMsg(
												t(
													`Failed: ${(e as Error).message}. Check the key and model, then save again.`,
													`Fehlgeschlagen: ${(e as Error).message}. Schlüssel und Modell prüfen, dann erneut speichern.`,
												),
											);
										}
									}}
								>
									{t("Test", "Testen")}
								</Button>
								<Button
									type="button"
									variant="ghost"
									onClick={() => {
										writeByok(null);
										setSaved("");
										setMsg(t("Removed.", "Entfernt."));
										qc.invalidateQueries({ queryKey: ["ai"] });
									}}
								>
									{t("Remove", "Entfernen")}
								</Button>
							</>
						)}
					</div>
					<p className="text-sm" aria-live="polite">
						{msg}
					</p>
				</form>
			)}
		</Card>
	);
}

function AdminSettings({ ccAllowed }: { ccAllowed: boolean }) {
	const t = useT();
	const PRESETS = presets(t);
	const [token, setToken] = useState("");
	const [draftToken, setDraftToken] = useState("");
	const [s, setS] = useState<AdminAi | null>(null);
	const [form, setForm] = useState<Record<string, unknown>>({});
	const [apiKey, setApiKey] = useState("");
	const [models, setModels] = useState<ModelOpt[]>([]);
	const [msg, setMsg] = useState("");
	const [clean, setClean] = useState("");
	const qc = useQueryClient();
	useEffect(() => setToken(readToken()), []);
	useDirty(!!s && (!!apiKey || JSON.stringify(form) !== clean));
	useEffect(() => {
		if (!token) return;
		adminAi
			.get(token)
			.then((r) => {
				setS(r);
				const loaded = {
					provider: r.provider,
					model: r.model,
					cheap_model: r.cheap_model,
					base_url: r.base_url,
					features: r.features,
					monthly_token_budget: r.monthly_token_budget,
					allow_byok: r.allow_byok,
				};
				setForm(loaded);
				setClean(JSON.stringify(loaded));
				setMsg("");
			})
			.catch((e) => {
				setMsg(
					t(
						`Could not unlock: ${(e as Error).message}. Check the admin token and try again.`,
						`Entsperren fehlgeschlagen: ${(e as Error).message}. Admin-Token prüfen und erneut versuchen.`,
					),
				);
				setS(null);
			});
	}, [token]);
	const f = (k: string) => (form[k] as string | undefined) ?? "";
	const preset = PRESETS[f("provider")];
	return (
		<Card className="space-y-3 p-4">
			<h2 className="flex items-center gap-2 text-base font-semibold">
				<ShieldCheck className="size-4" aria-hidden="true" />
				{t("Instance settings (administrators)", "Instanzeinstellungen (Administratoren)")}
			</h2>
			{!s ? (
				<form
					className="space-y-2"
					onSubmit={(e) => {
						e.preventDefault();
						writeToken(draftToken.trim());
						setToken(draftToken.trim());
					}}
				>
					<Label htmlFor="adm">{t("Administrator password", "Administratorpasswort")}</Label>
					<Input
						id="adm"
						name="admin-token"
						type="password"
						autoComplete="current-password"
						spellCheck={false}
						value={draftToken}
						onChange={(e) => setDraftToken(e.target.value)}
						aria-describedby="adm-h"
					/>
					<p id="adm-h" className="text-xs text-muted-foreground">
						{t(
							"The admin token chosen when this instance was set up. It is kept for this browser session only.",
							"Das beim Einrichten dieser Instanz gewählte Admin-Token. Es bleibt nur für diese Browsersitzung gespeichert.",
						)}
					</p>
					<Button type="submit">{t("Unlock", "Entsperren")}</Button>
					<p className="text-sm text-danger" role="alert">
						{msg}
					</p>
				</form>
			) : (
				<form
					className="space-y-3"
					onSubmit={async (e) => {
						e.preventDefault();
						try {
							const r = await adminAi.save(token, {
								...form,
								monthly_token_budget:
									form.monthly_token_budget === ""
										? null
										: form.monthly_token_budget,
								...(apiKey ? { api_key: apiKey } : {}),
							});
							setS(r);
							setApiKey("");
							setClean(JSON.stringify(form));
							setMsg(t("Saved.", "Gespeichert."));
							qc.invalidateQueries({ queryKey: ["ai"] });
						} catch (err) {
							setMsg(
								t(
									`Not saved: ${(err as Error).message}. Check the fields above and save again.`,
									`Nicht gespeichert: ${(err as Error).message}. Felder oben prüfen und erneut speichern.`,
								),
							);
						}
					}}
				>
					<div className="space-y-1">
						<Label htmlFor="a-prov">{t("Provider", "Anbieter")}</Label>
						<select
							id="a-prov"
							name="provider"
							className={sel}
							value={f("provider")}
							onChange={(e) => {
								setForm({
									...form,
									provider: e.target.value,
									base_url: PRESETS[e.target.value]?.base ?? "",
									model: "",
									cheap_model: "",
								});
								setModels([]);
							}}
						>
							<option value="off">{t("Off", "Aus")}</option>
							{Object.keys(PRESETS)
								.filter((k) => k !== "claude_code" || ccAllowed)
								.map((k) => (
									<option key={k} value={k}>
										{PRESETS[k].label}
									</option>
								))}
						</select>
						{preset && (
							<p className="text-xs text-muted-foreground">{preset.hint}</p>
						)}
					</div>
					{preset?.needsBase && (
						<div className="space-y-1">
							<Label htmlFor="a-base">{t("Base URL", "Basis-URL")}</Label>
							<Input
								id="a-base"
								name="base-url"
								type="url"
								inputMode="url"
								autoComplete="url"
								spellCheck={false}
								value={f("base_url")}
								onChange={(e) => setForm({ ...form, base_url: e.target.value })}
								placeholder="https://…/v1"
							/>
						</div>
					)}
					{f("provider") !== "off" && (
						<div className="space-y-1">
							<Label htmlFor="a-key">{preset?.keyLabel ?? t("API key", "API-Schlüssel")}</Label>
							<Input
								id="a-key"
								name="api-key"
								type="password"
								autoComplete="off"
								spellCheck={false}
								value={apiKey}
								onChange={(e) => setApiKey(e.target.value)}
								placeholder={
									s.key_masked
										? t(`Current: ${s.key_masked} (${s.key_source})`, `Aktuell: ${s.key_masked} (${s.key_source})`)
										: f("provider") === "claude_code"
											? t("Empty: the CLI's own login is used", "Leer: Die eigene Anmeldung der CLI wird genutzt")
											: t("None", "Keiner")
								}
								aria-describedby="a-key-h"
							/>
							<p id="a-key-h" className="text-xs text-muted-foreground">
								{s.can_store_keys
									? t("Stored encrypted. Leave empty to keep the current value.", "Verschlüsselt gespeichert. Leer lassen, um den aktuellen Wert zu behalten.")
									: t(
											"This instance has no encryption secret, so keys cannot be stored here. Set the key as an environment variable on the server instead.",
											"Diese Instanz hat kein Verschlüsselungsgeheimnis, daher können hier keine Schlüssel gespeichert werden. Den Schlüssel stattdessen als Umgebungsvariable auf dem Server setzen.",
										)}
							</p>
						</div>
					)}
					<div className="grid gap-3 sm:grid-cols-2">
						<ModelPicker
							id="a-model"
							value={f("model")}
							onChange={(v) => setForm({ ...form, model: v })}
							options={models}
						/>
						<div className="space-y-1">
							<Label htmlFor="a-cheap">{t("Cheaper model (short tasks)", "Günstigeres Modell (kurze Aufgaben)")}</Label>
							<Input
								id="a-cheap"
								name="cheap-model"
								autoComplete="off"
								spellCheck={false}
								value={f("cheap_model")}
								onChange={(e) =>
									setForm({ ...form, cheap_model: e.target.value })
								}
							/>
						</div>
					</div>
					<fieldset className="space-y-1">
						<legend className="text-sm font-medium">{t("Features", "Funktionen")}</legend>
						{Object.entries(s.feature_labels).map(([k, label]) => (
							<label
								key={k}
								className="flex min-h-6 items-center gap-2 text-sm"
							>
								<input
									type="checkbox"
									checked={
										!!(form.features as Record<string, boolean> | undefined)?.[
											k
										]
									}
									onChange={(e) =>
										setForm({
											...form,
											features: {
												...(form.features as Record<string, boolean>),
												[k]: e.target.checked,
											},
										})
									}
								/>
								{label}
							</label>
						))}
					</fieldset>
					<div className="grid gap-3 sm:grid-cols-2">
						<div className="space-y-1">
							<Label htmlFor="a-bud">{t("Monthly token budget", "Monatliches Token-Budget")}</Label>
							<Input
								id="a-bud"
								name="monthly-token-budget"
								inputMode="numeric"
								autoComplete="off"
								value={
									(
										form.monthly_token_budget as number | null | undefined
									)?.toString() ?? ""
								}
								onChange={(e) =>
									setForm({
										...form,
										monthly_token_budget:
											e.target.value === "" ? "" : Number(e.target.value),
									})
								}
								placeholder={t("No limit", "Kein Limit")}
							/>
						</div>
						<label className="flex min-h-6 items-center gap-2 self-end text-sm">
							<input
								type="checkbox"
								checked={!!form.allow_byok}
								onChange={(e) =>
									setForm({ ...form, allow_byok: e.target.checked })
								}
							/>
							{t("Allow personal keys", "Persönliche Schlüssel erlauben")}
						</label>
					</div>
					<p className="text-xs text-muted-foreground">
						{t(
							`Used this month: ${s.usage_this_month.toLocaleString(numLocale())} tokens (instance key only).`,
							`In diesem Monat verbraucht: ${s.usage_this_month.toLocaleString(numLocale())} Tokens (nur Instanzschlüssel).`,
						)}
					</p>
					<div className="flex flex-wrap gap-2">
						<Button
							type="button"
							variant="outline"
							disabled={f("provider") === "off"}
							onClick={async () => {
								setMsg(t("Loading models…", "Modelle werden geladen…"));
								try {
									const r = await adminAi.models(token, {
										provider: f("provider"),
										base_url: f("base_url") || undefined,
										api_key: apiKey || undefined,
									});
									setModels(r.models);
									setMsg(t(`${r.models.length} models loaded.`, `${r.models.length} Modelle geladen.`));
								} catch (e) {
									setMsg(
										t(
											`Could not load models: ${(e as Error).message}. Check the key and base URL, or type a model ID.`,
											`Modelle konnten nicht geladen werden: ${(e as Error).message}. Schlüssel und Basis-URL prüfen oder eine Modell-ID eingeben.`,
										),
									);
								}
							}}
						>
							{t("Load models", "Modelle laden")}
						</Button>
						<Button type="submit">{t("Save", "Speichern")}</Button>
						<Button
							type="button"
							variant="outline"
							onClick={async () => {
								setMsg(t("Testing…", "Wird getestet…"));
								try {
									const r = await adminAi.test(token);
									setMsg(
										r.ok
											? t(`Works (${r.model}): ${r.reply}`, `Funktioniert (${r.model}): ${r.reply}`)
											: t(
													`Failed: ${r.message}. Save the provider, key and model first, then test again.`,
													`Fehlgeschlagen: ${r.message}. Zuerst Anbieter, Schlüssel und Modell speichern, dann erneut testen.`,
												),
									);
								} catch (e) {
									setMsg(
										t(
											`Failed: ${(e as Error).message}. Save the provider, key and model first, then test again.`,
											`Fehlgeschlagen: ${(e as Error).message}. Zuerst Anbieter, Schlüssel und Modell speichern, dann erneut testen.`,
										),
									);
								}
							}}
						>
							{t("Test connection", "Verbindung testen")}
						</Button>
						<Button
							type="button"
							variant="ghost"
							onClick={() => {
								writeToken("");
								setToken("");
								setS(null);
							}}
						>
							{t("Lock", "Sperren")}
						</Button>
					</div>
					<p className="text-sm" aria-live="polite">
						{msg}
					</p>
				</form>
			)}
		</Card>
	);
}
