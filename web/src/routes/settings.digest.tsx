import { useQuery } from "@tanstack/react-query";
import { createFileRoute, Link } from "@tanstack/react-router";
import { BellRing, Eye, Pause, Play, RefreshCw, Send, Trash2 } from "lucide-react";
import { useCallback, useEffect, useId, useState } from "react";
import { toast } from "sonner";

import { SettingsNav } from "#/components/of/settings-nav";
import { Page } from "#/components/of/shell";
import { Button } from "#/components/ui/button";
import { Card } from "#/components/ui/card";
import { Checkbox } from "#/components/ui/checkbox";
import { Input } from "#/components/ui/input";
import { Label } from "#/components/ui/label";
import {
	type Digest,
	type DigestCadence,
	type DigestChannel,
	type DigestItem,
	type DigestOptions,
	type DigestSettings,
	digests,
	forgetDigest,
	type Held,
	heldDigests,
	holdDigest,
} from "#/lib/digest";
import { tr, useLang, useT } from "#/lib/i18n";
import { qIdx } from "#/lib/indices-api";
import { listSaved, readKey, type SavedSearch } from "#/lib/saved-searches";
import { useWatchlist } from "#/lib/watchlist";

export const Route = createFileRoute("/settings/digest")({
	head: () => ({ meta: [{ title: tr("Digest · Open Company Facts", "Digest · Open Company Facts") }, { name: "robots", content: "noindex" }] }),
	component: DigestPage,
});

const sel = "h-9 w-full rounded-md border border-input bg-background px-2 text-sm";
const HOURS = Array.from({ length: 24 }, (_, h) => h);
const WEEKDAYS: [string, string][] = [["Monday", "Montag"], ["Tuesday", "Dienstag"], ["Wednesday", "Mittwoch"], ["Thursday", "Donnerstag"], ["Friday", "Freitag"], ["Saturday", "Samstag"], ["Sunday", "Sonntag"]];
const CHANNELS: { key: DigestChannel; en: string; de: string; hintEn: string; hintDe: string; placeholder: string }[] = [
	{ key: "email", en: "E-mail", de: "E-Mail", hintEn: "We send a confirmation link first; nothing else before you click it.", hintDe: "Zuerst kommt ein Bestätigungslink; vor dem Klick senden wir nichts anderes.", placeholder: "name@example.org" },
	{ key: "slack", en: "Slack", de: "Slack", hintEn: "An incoming-webhook URL of your Slack app (https://hooks.slack.com/services/…). We post a 6-digit code there first; enter it here.", hintDe: "Die Incoming-Webhook-URL Ihrer Slack-App (https://hooks.slack.com/services/…). Zuerst posten wir dort einen 6-stelligen Code; geben Sie ihn hier ein.", placeholder: "https://hooks.slack.com/services/…" },
	{ key: "discord", en: "Discord", de: "Discord", hintEn: "Channel settings › Integrations › Webhooks › Copy webhook URL. We post a 6-digit code there first; enter it here.", hintDe: "Kanaleinstellungen › Integrationen › Webhooks › Webhook-URL kopieren. Zuerst posten wir dort einen 6-stelligen Code; geben Sie ihn hier ein.", placeholder: "https://discord.com/api/webhooks/…" },
	{ key: "telegram", en: "Telegram", de: "Telegram", hintEn: "Write to the bot of this site first, then enter your chat id (or @channel with the bot as admin). The bot sends a 6-digit code; enter it here.", hintDe: "Schreiben Sie zuerst dem Bot dieser Website, dann tragen Sie Ihre Chat-ID ein (oder @Kanal mit dem Bot als Admin). Der Bot sendet einen 6-stelligen Code; geben Sie ihn hier ein.", placeholder: "123456789" },
];

function browserZone(): string {
	try {
		return Intl.DateTimeFormat().resolvedOptions().timeZone || "Europe/Berlin";
	} catch {
		return "Europe/Berlin";
	}
}

/** Digest settings: a summary of what is new for the companies on the watchlist, indices and saved searches. */
function DigestPage() {
	const t = useT();
	const [lang] = useLang();
	const id = useId();
	const { items: watch } = useWatchlist();
	const indices = useQuery(qIdx.list());
	const [options, setOptions] = useState<DigestOptions | null>(null);
	const [held, setHeld] = useState<Held[]>([]);
	const [subs, setSubs] = useState<Record<string, Digest | null>>({});
	const [saved, setSaved] = useState<SavedSearch[]>([]);
	const [apiKey, setApiKey] = useState("");
	const [error, setError] = useState("");
	const [preview, setPreview] = useState<{ title: string; html: string } | null>(null);
	const [busy, setBusy] = useState(false);
	const [newToken, setNewToken] = useState<string | null>(null);
	const [codes, setCodes] = useState<Record<string, string>>({});
	const [off, setOff] = useState(false);

	// the form
	const [useWatch, setUseWatch] = useState(true);
	const [idx, setIdx] = useState<string[]>([]);
	const [searches, setSearches] = useState<string[]>([]);
	const [channel, setChannel] = useState<DigestChannel>("slack");
	const [target, setTarget] = useState("");
	const [cadence, setCadence] = useState<DigestCadence>("daily");
	const [hour, setHour] = useState(7);
	const [weekday, setWeekday] = useState(0);
	const [zone, setZone] = useState("Europe/Berlin");
	const [dlang, setDlang] = useState<"en" | "de">("en");
	const [sections, setSections] = useState<string[]>([]);
	const [minImportance, setMinImportance] = useState(60);
	const [label, setLabel] = useState("");

	const refresh = useCallback(() => {
		const h = heldDigests();
		setHeld(h);
		for (const x of h) {
			digests
				.get(x)
				.then((d) => setSubs((s) => ({ ...s, [x.id]: d })))
				.catch(() => setSubs((s) => ({ ...s, [x.id]: null })));
		}
		if (readKey()) {
			digests
				.mine()
				.then((list) => {
					const known = new Set(h.map((x) => x.id));
					const extra = list.filter((d) => !known.has(d.id));
					setHeld((cur) => [...cur, ...extra.map((d) => ({ id: d.id, token: "", label: d.label ?? "", created: d.created_at.slice(0, 10) }))]);
					setSubs((s) => ({ ...s, ...Object.fromEntries(list.map((d) => [d.id, d])) }));
				})
				.catch(() => undefined);
		}
	}, []);

	useEffect(() => {
		setZone(browserZone());
		setDlang(lang === "de" ? "de" : "en");
		const k = readKey();
		setApiKey(k);
		if (k) listSaved(k).then(setSaved).catch(() => setSaved([]));
		digests
			.options()
			.then((o) => {
				setOptions(o);
				setOff(o.enabled === false);
				setSections(o.sections.map((s) => s.key));
				const first = CHANNELS.find((c) => o.channels[c.key]);
				if (first) setChannel(first.key);
			})
			.catch((e: Error) => setError(e.message));
		refresh();
	}, [lang, refresh]);

	const items = (): DigestItem[] => [
		...(useWatch ? watch.map((w) => ({ kind: "company" as const, ref: w.slug })) : []),
		...idx.map((code) => ({ kind: "index" as const, ref: code })),
		...searches.map((sid) => ({ kind: "saved_search" as const, ref: sid })),
	];
	const settings = (): DigestSettings => ({
		cadence, lang: dlang, send_hour: hour, weekday, timezone: zone, min_importance: minImportance, label: label || null, items: items(),
		sections: options && sections.length === options.sections.length ? [] : sections,
	});
	const nothingFollowed = items().length === 0;

	const showPreview = async (title: string, load: () => Promise<string>) => {
		setBusy(true);
		try {
			setPreview({ title, html: await load() });
		} catch (e) {
			toast.error(t(`Preview failed: ${(e as Error).message}`, `Vorschau fehlgeschlagen: ${(e as Error).message}`));
		} finally {
			setBusy(false);
		}
	};

	const subscribe = async () => {
		setBusy(true);
		setError("");
		try {
			const d = await digests.create({ ...settings(), channel, target });
			holdDigest({ id: d.id, token: d.manage_token, label: d.label ?? "", created: d.created_at.slice(0, 10) });
			setNewToken(d.manage_token);
			setTarget("");
			toast.success(d.status !== "pending" ? t("Digest set up.", "Digest eingerichtet.") : d.channel === "email" ? t("Almost done: confirm the link we sent to your inbox.", "Fast fertig: Bestätigen Sie den Link, den wir Ihnen gesendet haben.") : t("Almost done: enter the code we posted to the chat.", "Fast fertig: Geben Sie den Code ein, den wir in den Chat gesendet haben."));
			refresh();
		} catch (e) {
			setError((e as Error).message);
		} finally {
			setBusy(false);
		}
	};

	const act = async (what: () => Promise<unknown>, done: string) => {
		try {
			await what();
			toast.success(done);
			refresh();
		} catch (e) {
			toast.error((e as Error).message);
		}
	};

	const remove = async (h: Held) => {
		try {
			await digests.remove(h);
		} catch {
			/* already gone on the server: forget it here as well */
		}
		forgetDigest(h.id);
		setSubs((s) => {
			const { [h.id]: _gone, ...rest } = s;
			return rest;
		});
		refresh();
		toast(t("Digest deleted.", "Digest gelöscht."));
	};

	const statusText = (d: Digest) =>
		({
			pending: d.channel === "email" ? t("waiting for your confirmation (see your inbox)", "wartet auf Ihre Bestätigung (siehe Posteingang)") : t("waiting for the code posted to the chat", "wartet auf den Code, der in den Chat gesendet wurde"),
			active: d.next_due_at ? t(`next digest ${new Date(d.next_due_at).toLocaleString("en")}`, `nächster Digest ${new Date(d.next_due_at).toLocaleString("de-DE")}`) : t("active", "aktiv"),
			paused: t("paused", "pausiert"),
			unsubscribed: t("unsubscribed", "abbestellt"),
		})[d.status];

	const chan = CHANNELS.find((c) => c.key === channel);
	return (
		<Page crumbs={[{ label: t("Home", "Start"), to: "/" }, { label: t("Settings", "Einstellungen") }, { label: t("Digest", "Digest") }]}>
			<h1 className="font-display text-headline font-semibold">{t("Digest", "Digest")}</h1>
			<p className="mt-2 max-w-[70ch] text-muted-foreground">
				{t(
					"A summary of what is new for the companies you follow: new reports, restatements, insider deals, holdings, guidance, regulation, consensus revisions, important news and price moves without news. Written by fixed rules from the data, no AI. Only what is new since the last digest.",
					"Eine Zusammenfassung dessen, was es zu Ihren Unternehmen Neues gibt: neue Berichte, Restatements, Eigengeschäfte, Beteiligungen, Prognosen, Regulierung, Konsensrevisionen, wichtige Nachrichten und Kursbewegungen ohne Nachricht. Nach festen Regeln aus den Daten erstellt, ohne KI. Nur was seit dem letzten Digest neu ist.",
				)}
			</p>
			<SettingsNav />

			{held.length > 0 && (
				<section className="mt-6" aria-labelledby={`${id}-mine`}>
					<h2 id={`${id}-mine`} className="text-lg font-semibold">{t("Your digests", "Ihre Digests")}</h2>
					<ul className="mt-3 divide-y rounded-lg border">
						{held.map((h) => {
							const d = subs[h.id];
							return (
								<li key={h.id} className="flex flex-wrap items-start justify-between gap-3 p-4">
									<div className="min-w-0">
										<p className="font-medium">{d?.label || h.label || t("Digest", "Digest")}</p>
										{d ? (
											<p className="mt-1 text-sm text-muted-foreground">
												{d.channel} · {d.target} · {({ daily: t("daily", "täglich"), twice_daily: t("twice a day", "zweimal täglich"), weekly: t("weekly", "wöchentlich") })[d.cadence]} · {d.items.length} {t("items followed", "gefolgte Einträge")} · {statusText(d)}
											</p>
										) : d === null ? (
											<p className="mt-1 text-sm text-muted-foreground">{t("No longer on the server.", "Nicht mehr auf dem Server.")}</p>
										) : (
											<p className="mt-1 text-sm text-muted-foreground">{t("Loading…", "Wird geladen…")}</p>
										)}
										{d?.last_error && <p className="mt-1 text-sm text-danger">{t("Last error: ", "Letzter Fehler: ")}{d.last_error}</p>}
									</div>
									<div className="flex flex-wrap gap-2">
										{d && (
											<>
												<Button variant="outline" size="sm" disabled={busy} onClick={() => showPreview(d.label || t("Next digest", "Nächster Digest"), () => digests.preview(h))}>
													<Eye aria-hidden="true" />{t("Preview", "Vorschau")}
												</Button>
												{d.status === "active" && (
													<Button variant="outline" size="sm" onClick={() => act(() => digests.test(h), t("Test message sent.", "Testnachricht gesendet."))}>
														<Send aria-hidden="true" />{t("Test", "Testen")}
													</Button>
												)}
												{d.status === "pending" && d.channel !== "email" && h.token && (
													<form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); act(() => digests.verify(h, (codes[h.id] ?? "").trim()), t("Digest confirmed.", "Digest bestätigt.")); }}>
														<Label htmlFor={`${id}-code-${h.id}`} className="sr-only">{t("Confirmation code", "Bestätigungscode")}</Label>
														<Input id={`${id}-code-${h.id}`} className="h-8 w-28" inputMode="numeric" autoComplete="one-time-code" maxLength={6} placeholder="123456"
															value={codes[h.id] ?? ""} onChange={(e) => setCodes((c) => ({ ...c, [h.id]: e.target.value.replace(/\D/g, "") }))} />
														<Button type="submit" size="sm" disabled={(codes[h.id] ?? "").length !== 6}>{t("Confirm", "Bestätigen")}</Button>
													</form>
												)}
												{d.status === "pending" && (
													<Button variant="outline" size="sm" onClick={() => act(() => digests.confirmAgain(h), d.channel === "email" ? t("Confirmation mail sent again.", "Bestätigungsmail erneut gesendet.") : t("New code sent to the chat.", "Neuer Code in den Chat gesendet."))}>
														<BellRing aria-hidden="true" />{t("Resend confirmation", "Bestätigung erneut senden")}
													</Button>
												)}
												{(d.status === "active" || d.status === "paused") && (
													<Button variant="outline" size="sm" onClick={() => act(() => digests.update(h, { paused: d.status === "active" }), d.status === "active" ? t("Paused.", "Pausiert.") : t("Resumed.", "Fortgesetzt."))}>
														{d.status === "active" ? <Pause aria-hidden="true" /> : <Play aria-hidden="true" />}
														{d.status === "active" ? t("Pause", "Pausieren") : t("Resume", "Fortsetzen")}
													</Button>
												)}
												{watch.length > 0 && d.status !== "unsubscribed" && (
													<Button variant="outline" size="sm" title={t("Follow exactly the companies on the watchlist, plus the indices and saved searches of this digest", "Genau den Unternehmen der Beobachtungsliste folgen, dazu den Indizes und gespeicherten Suchen dieses Digests")}
														onClick={() => act(() => digests.update(h, { items: [...watch.map((w) => ({ kind: "company" as const, ref: w.slug })), ...d.items.filter((i) => i.kind !== "company").map((i) => ({ kind: i.kind, ref: i.ref }))] }), t("Companies updated from the watchlist.", "Unternehmen aus der Beobachtungsliste übernommen."))}>
														<RefreshCw aria-hidden="true" />{t("Use watchlist", "Beobachtungsliste übernehmen")}
													</Button>
												)}
											</>
										)}
										<Button variant="ghost" size="sm" aria-label={t("Delete this digest", "Diesen Digest löschen")} onClick={() => remove(h)}>
											<Trash2 aria-hidden="true" />{t("Delete", "Löschen")}
										</Button>
									</div>
								</li>
							);
						})}
					</ul>
				</section>
			)}

			{newToken && (
				<p role="status" className="mt-4 max-w-[70ch] rounded-md border p-3 text-sm">
					{t("This browser keeps the key to change or delete the digest. To manage it from elsewhere, copy it now (shown once): ", "Dieser Browser bewahrt den Schlüssel zum Ändern oder Löschen des Digests auf. Um ihn anderswo zu verwalten, kopieren Sie ihn jetzt (wird nur einmal gezeigt): ")}
					<code className="font-mono break-all">{newToken}</code>
				</p>
			)}

			<Card className="mt-6 p-5">
				<h2 className="text-lg font-semibold">{t("New digest", "Neuer Digest")}</h2>
				<fieldset className="mt-4 space-y-2">
					<legend className="text-sm font-medium">{t("What to follow", "Was Sie verfolgen")}</legend>
					<div className="flex items-center gap-2">
						<Checkbox id={`${id}-watch`} checked={useWatch} onCheckedChange={(v) => setUseWatch(v === true)} />
						<Label htmlFor={`${id}-watch`}>{t(`Companies on my watchlist (${watch.length})`, `Unternehmen meiner Beobachtungsliste (${watch.length})`)}</Label>
					</div>
					{watch.length === 0 && (
						<p className="text-sm text-muted-foreground">
							{t("The watchlist is empty. ", "Die Beobachtungsliste ist leer. ")}
							<Link to="/companies" className="text-link hover:underline">{t("Follow companies", "Unternehmen merken")}</Link>
						</p>
					)}
					{(indices.data ?? []).length > 0 && (
						<div className="flex flex-wrap gap-x-4 gap-y-2 pt-1">
							{(indices.data ?? []).map((ix) => (
								<div key={ix.code} className="flex items-center gap-2">
									<Checkbox id={`${id}-ix-${ix.code}`} checked={idx.includes(ix.code)} onCheckedChange={(v) => setIdx((xs) => (v === true ? [...xs, ix.code] : xs.filter((x) => x !== ix.code)))} />
									<Label htmlFor={`${id}-ix-${ix.code}`}>{ix.name} ({ix.members})</Label>
								</div>
							))}
						</div>
					)}
					{apiKey ? (
						saved.length > 0 && (
							<div className="space-y-1 pt-1">
								<p className="text-sm text-muted-foreground">{t("Saved searches (re-run for every digest):", "Gespeicherte Suchen (für jeden Digest neu ausgeführt):")}</p>
								{saved.map((s) => (
									<div key={s.id} className="flex items-center gap-2">
										<Checkbox id={`${id}-ss-${s.id}`} checked={searches.includes(s.id)} onCheckedChange={(v) => setSearches((xs) => (v === true ? [...xs, s.id] : xs.filter((x) => x !== s.id)))} />
										<Label htmlFor={`${id}-ss-${s.id}`}>{s.name} <span className="text-muted-foreground">({s.kind})</span></Label>
									</div>
								))}
							</div>
						)
					) : (
						<p className="text-sm text-muted-foreground">
							{t("To follow saved searches, add your API key on the ", "Um gespeicherten Suchen zu folgen, hinterlegen Sie Ihren API-Schlüssel auf der ")}
							<Link to="/account" className="text-link hover:underline">{t("account page", "Kontoseite")}</Link>.
						</p>
					)}
				</fieldset>

				<div className="mt-5 grid gap-4 sm:grid-cols-2">
					<div>
						<Label htmlFor={`${id}-channel`}>{t("Channel", "Kanal")}</Label>
						<select id={`${id}-channel`} className={`${sel} mt-1`} value={channel} onChange={(e) => setChannel(e.target.value as DigestChannel)}>
							{CHANNELS.map((c) => (
								<option key={c.key} value={c.key} disabled={options ? !options.channels[c.key] : false}>
									{t(c.en, c.de)}{options && !options.channels[c.key] ? t(" (not set up on this server)", " (auf diesem Server nicht eingerichtet)") : ""}
								</option>
							))}
						</select>
					</div>
					<div>
						<Label htmlFor={`${id}-target`}>{channel === "email" ? t("E-mail address", "E-Mail-Adresse") : channel === "telegram" ? t("Chat id", "Chat-ID") : t("Webhook URL", "Webhook-URL")}</Label>
						<Input id={`${id}-target`} className="mt-1" value={target} onChange={(e) => setTarget(e.target.value)} placeholder={chan?.placeholder} autoComplete={channel === "email" ? "email" : "off"} />
						{chan && <p className="mt-1 text-xs text-muted-foreground">{t(chan.hintEn, chan.hintDe)}</p>}
					</div>
					<div>
						<Label htmlFor={`${id}-cadence`}>{t("How often", "Wie oft")}</Label>
						<select id={`${id}-cadence`} className={`${sel} mt-1`} value={cadence} onChange={(e) => setCadence(e.target.value as DigestCadence)}>
							<option value="daily">{t("Daily", "Täglich")}</option>
							<option value="twice_daily">{t("Twice a day", "Zweimal täglich")}</option>
							<option value="weekly">{t("Weekly", "Wöchentlich")}</option>
						</select>
					</div>
					<div className="grid grid-cols-2 gap-2">
						<div>
							<Label htmlFor={`${id}-hour`}>{t("At", "Um")}</Label>
							<select id={`${id}-hour`} className={`${sel} mt-1`} value={hour} onChange={(e) => setHour(Number(e.target.value))}>
								{HOURS.map((h) => (
									<option key={h} value={h}>{String(h).padStart(2, "0")}:00{cadence === "twice_daily" ? ` + ${String((h + 12) % 24).padStart(2, "0")}:00` : ""}</option>
								))}
							</select>
						</div>
						{cadence === "weekly" && (
							<div>
								<Label htmlFor={`${id}-weekday`}>{t("On", "Am")}</Label>
								<select id={`${id}-weekday`} className={`${sel} mt-1`} value={weekday} onChange={(e) => setWeekday(Number(e.target.value))}>
									{WEEKDAYS.map(([en, de], i) => <option key={en} value={i}>{t(en, de)}</option>)}
								</select>
							</div>
						)}
					</div>
					<div>
						<Label htmlFor={`${id}-zone`}>{t("Time zone", "Zeitzone")}</Label>
						<Input id={`${id}-zone`} className="mt-1" value={zone} onChange={(e) => setZone(e.target.value)} />
					</div>
					<div>
						<Label htmlFor={`${id}-lang`}>{t("Language of the digest", "Sprache des Digests")}</Label>
						<select id={`${id}-lang`} className={`${sel} mt-1`} value={dlang} onChange={(e) => setDlang(e.target.value === "de" ? "de" : "en")}>
							<option value="en">English</option>
							<option value="de">Deutsch</option>
						</select>
					</div>
					<div>
						<Label htmlFor={`${id}-label`}>{t("Name (optional)", "Name (optional)")}</Label>
						<Input id={`${id}-label`} className="mt-1" value={label} maxLength={80} onChange={(e) => setLabel(e.target.value)} />
					</div>
					<div>
						<Label htmlFor={`${id}-imp`}>{t("News from importance (0–100)", "Nachrichten ab Bedeutung (0–100)")}</Label>
						<Input id={`${id}-imp`} className="mt-1" type="number" min={0} max={100} value={minImportance} onChange={(e) => setMinImportance(Math.max(0, Math.min(100, Number(e.target.value) || 0)))} />
					</div>
				</div>

				{options && (
					<fieldset className="mt-5">
						<legend className="text-sm font-medium">{t("Sections", "Rubriken")}</legend>
						<div className="mt-2 flex flex-wrap gap-x-4 gap-y-2">
							{options.sections.map((s) => (
								<div key={s.key} className="flex items-center gap-2">
									<Checkbox id={`${id}-sec-${s.key}`} checked={sections.includes(s.key)} onCheckedChange={(v) => setSections((xs) => (v === true ? [...xs, s.key] : xs.filter((x) => x !== s.key)))} />
									<Label htmlFor={`${id}-sec-${s.key}`}>{s.label}</Label>
								</div>
							))}
						</div>
					</fieldset>
				)}

				{off && <p role="alert" className="mt-4 text-sm text-danger">{t("The digest is switched off on this server.", "Der Digest ist auf diesem Server abgeschaltet.")}</p>}
				{error && <p role="alert" className="mt-4 text-sm text-danger">{error}</p>}
				<div className="mt-5 flex flex-wrap gap-2">
					<Button variant="outline" disabled={busy || nothingFollowed || sections.length === 0}
						onClick={() => showPreview(t("Preview (last period, nothing sent)", "Vorschau (letzter Zeitraum, nichts gesendet)"), () => digests.previewUnsaved({ ...settings(), channel }))}>
						<Eye aria-hidden="true" />{t("Preview", "Vorschau")}
					</Button>
					<Button disabled={busy || nothingFollowed || !target.trim() || sections.length === 0} onClick={subscribe}>
						<BellRing aria-hidden="true" />{t("Subscribe", "Abonnieren")}
					</Button>
					{nothingFollowed && <p className="self-center text-sm text-muted-foreground">{t("Choose at least one company, index or saved search.", "Wählen Sie mindestens ein Unternehmen, einen Index oder eine gespeicherte Suche.")}</p>}
				</div>
			</Card>

			{preview && (
				<section className="mt-6" aria-labelledby={`${id}-preview`}>
					<div className="flex items-center justify-between gap-2">
						<h2 id={`${id}-preview`} className="text-lg font-semibold">{preview.title}</h2>
						<Button variant="ghost" size="sm" onClick={() => setPreview(null)}>{t("Close", "Schließen")}</Button>
					</div>
					<iframe title={preview.title} sandbox="" srcDoc={preview.html} className="mt-2 h-[70vh] w-full rounded-lg border bg-white" />
				</section>
			)}
		</Page>
	);
}
