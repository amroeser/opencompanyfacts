/** Fundamentals digest subscriptions (backend: app/routers/digests.py). A subscription made here belongs to this browser:
 *  its manage token is kept in localStorage (slot 'of.digests.v1') and sent in the X-Digest-Token header, never in a URL.
 *  With an API key in this tab (account page) the subscription also belongs to the key's owner, who can follow saved searches. */
import { API_URL } from "#/lib/api";
import { apiFetch } from "#/lib/i18n";
import { readKey } from "#/lib/saved-searches";

export type DigestChannel = "email" | "slack" | "discord" | "telegram";
export type DigestCadence = "daily" | "twice_daily" | "weekly";
export interface DigestItem { kind: "company" | "index" | "saved_search"; ref: string; label?: string | null }
export interface DigestSettings {
	cadence: DigestCadence; lang: "en" | "de"; send_hour: number; weekday: number; timezone: string
	sections: string[]; min_importance: number; label?: string | null; items: DigestItem[]
}
export interface Digest extends DigestSettings {
	id: string; channel: DigestChannel; target: string; status: "pending" | "active" | "paused" | "unsubscribed"
	next_due_at: string | null; last_sent_at: string | null; last_error: string | null; confirmed_at: string | null; created_at: string
}
export interface DigestOptions {
	enabled?: boolean; channels: Record<DigestChannel, boolean>; cadences: { key: DigestCadence; label: string }[]
	sections: { key: string; label: string }[]; max_items: number; max_companies: number; max_bytes: number
}
export interface Held { id: string; token: string; label: string; created: string }

const SLOT = "of.digests.v1";

export function heldDigests(): Held[] {
	try {
		const raw = localStorage.getItem(SLOT);
		return raw ? (JSON.parse(raw) as Held[]) : [];
	} catch {
		return [];
	}
}

function saveHeld(list: Held[]): boolean {
	try {
		localStorage.setItem(SLOT, JSON.stringify(list));
		return true;
	} catch {
		return false;
	}
}

export const holdDigest = (h: Held) => saveHeld([...heldDigests().filter((x) => x.id !== h.id), h]);
export const forgetDigest = (id: string) => saveHeld(heldDigests().filter((x) => x.id !== id));

export class DigestError extends Error {
	constructor(public status: number, message: string) { super(message); }
}

async function call<T>(path: string, init: RequestInit = {}, token?: string): Promise<T> {
	const headers: Record<string, string> = { "Content-Type": "application/json" };
	const key = readKey();
	if (key) headers["X-API-Key"] = key;
	if (token) headers["X-Digest-Token"] = token;
	const res = await apiFetch(`${API_URL}${path}`, { ...init, headers: { ...headers, ...((init.headers as Record<string, string>) ?? {}) } });
	if (!res.ok) {
		let detail = `${res.status}`;
		try {
			const j = await res.json();
			if (typeof j.detail === "string") detail = j.detail;
			else if (Array.isArray(j.detail)) detail = j.detail.map((d: { msg?: string }) => d.msg ?? "").join("; ");
		} catch {
			/* not json */
		}
		throw new DigestError(res.status, detail);
	}
	if (res.status === 204) return undefined as T;
	const type = res.headers.get("content-type") ?? "";
	return (type.includes("json") ? await res.json() : await res.text()) as T;
}

export const digests = {
	options: () => call<DigestOptions>("/v1/digests/options"),
	create: (body: DigestSettings & { channel: DigestChannel; target: string }) =>
		call<Digest & { manage_token: string }>("/v1/digests", { method: "POST", body: JSON.stringify(body) }),
	get: (h: Held) => call<Digest>(`/v1/digests/${h.id}`, {}, h.token),
	mine: () => call<Digest[]>("/v1/me/digests"),
	update: (h: Held, body: Partial<DigestSettings> & { paused?: boolean }) =>
		call<Digest>(`/v1/digests/${h.id}`, { method: "POST", body: JSON.stringify(body) }, h.token),
	remove: (h: Held) => call<void>(`/v1/digests/${h.id}`, { method: "DELETE" }, h.token),
	test: (h: Held) => call<{ sent: boolean }>(`/v1/digests/${h.id}/test`, { method: "POST" }, h.token),
	confirmAgain: (h: Held) => call<{ sent: boolean }>(`/v1/digests/${h.id}/confirm-again`, { method: "POST" }, h.token),
	/** Slack, Discord, Telegram: the 6-digit code the server posted to the chat */
	verify: (h: Held, code: string) => call<Digest>(`/v1/digests/${h.id}/verify`, { method: "POST", body: JSON.stringify({ code }) }, h.token),
	/** HTML of the next digest as it would be sent now; nothing is sent or marked */
	preview: (h: Held) => call<string>(`/v1/digests/${h.id}/preview?format=html`, {}, h.token),
	/** HTML of a digest with these settings (one period back), without saving anything */
	previewUnsaved: (body: DigestSettings & { channel: DigestChannel }) =>
		call<string>("/v1/digests/preview?format=html", { method: "POST", body: JSON.stringify(body) }),
};
