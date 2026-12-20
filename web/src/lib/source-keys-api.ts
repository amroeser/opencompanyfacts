/* Settings › Data sources & API keys: admin API client (/v1/admin/source-keys). The browser never receives a saved value. */
import { API_URL } from "#/lib/api";
import { apiFetch } from "#/lib/i18n";

export interface SourceKey {
	name: string;
	label: string;
	env_var: string;
	help_url: string;
	signup_note: string;
	used_by: string[];
	required: boolean;
	licence_note: string;
	secret: boolean;
	choices: string[] | null;
	status: "set" | "env" | "missing";
	masked: string | null;
	stored_unreadable: boolean;
	updated_at: string | null;
	updated_by: string | null;
	last_test_at: string | null;
	last_test_ok: boolean | null;
	has_test: boolean;
}

export interface SourceKeyList {
	can_store: boolean;
	items: SourceKey[];
}

export interface SourceKeyTest {
	name: string;
	ok: boolean | null;
	message: string;
}

export class SourceKeyError extends Error {
	constructor(
		public status: number,
		message: string,
	) {
		super(message);
	}
}

async function call<T>(token: string, path: string, init?: RequestInit): Promise<T | null> {
	const res = await apiFetch(`${API_URL}${path}`, {
		...init,
		headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
	});
	if (!res.ok) {
		let msg = `${res.status} ${res.statusText}`;
		try {
			const j = await res.json();
			const d = j.detail ?? j;
			msg = typeof d === "string" ? d : (d?.message ?? d?.detail ?? d?.title ?? msg);
		} catch {
			/* not JSON */
		}
		throw new SourceKeyError(res.status, msg);
	}
	return res.status === 204 ? null : ((await res.json()) as T);
}

export const sourceKeys = {
	list: (token: string) => call<SourceKeyList>(token, "/v1/admin/source-keys") as Promise<SourceKeyList>,
	save: (token: string, name: string, value: string) =>
		call<SourceKey>(token, `/v1/admin/source-keys/${encodeURIComponent(name)}`, { method: "PUT", body: JSON.stringify({ value }) }) as Promise<SourceKey>,
	remove: (token: string, name: string) => call<null>(token, `/v1/admin/source-keys/${encodeURIComponent(name)}`, { method: "DELETE" }),
	test: (token: string, name: string) =>
		call<SourceKeyTest>(token, `/v1/admin/source-keys/${encodeURIComponent(name)}/test`, { method: "POST" }) as Promise<SourceKeyTest>,
};

/* The admin token is shared with Settings › AI and kept for the browser session only. */
export const ADMIN_TOKEN_SLOT = "opencompanyfacts.adminToken";
export function readAdminToken(): string {
	try {
		return sessionStorage.getItem(ADMIN_TOKEN_SLOT) ?? "";
	} catch {
		return "";
	}
}
export function writeAdminToken(v: string) {
	try {
		if (v) sessionStorage.setItem(ADMIN_TOKEN_SLOT, v);
		else sessionStorage.removeItem(ADMIN_TOKEN_SLOT);
	} catch {
		/* not remembered */
	}
}
