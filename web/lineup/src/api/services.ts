/**
 * What the app needs to use WhatsApp and the remote browser once the server runs them
 * (docs/hub-api.md §2.5): the QR code that links WhatsApp, and a one-time link to the
 * browser's page, and a login filled into that page from the user's passwords or the server's
 * vault (docs/hub-api.md, "Filling a login in the remote browser").
 */

import type { HubClient } from './client';

export interface WhatsAppLink {
  state: 'linked' | 'scan' | 'starting' | 'failed';
  qr: string | null;
  chat: boolean;
}

export function whatsappLink(client: HubClient): Promise<WhatsAppLink> {
  return client.request<WhatsAppLink>('/whatsapp/link');
}

export async function browserDoor(client: HubClient): Promise<string> {
  const answer = await client.request<{ link: string }>('/browser/door', { method: 'POST', body: {} });
  return answer.link;
}

export type VaultName = 'bitwarden' | 'onepassword';

/** The field focused in the remote browser's page, and the page's top-level address. */
export interface LoginField {
  field: 'username' | 'password' | null;
  origin: string | null;
  site: string | null;
  in_frame: boolean;
  /** The page asks a one-time code (absent from older servers: false). */
  code: boolean;
  vaults: VaultName[];
}

export interface Filled {
  status: 'filled';
  filled: ('username' | 'password' | 'code')[];
  vault?: VaultName;
  /** This server can take a code once the password is in (absent from older servers). */
  code_step?: boolean;
}

/**
 * `fromChat`: the chat's fill link, for the tab the assistant asked a login on. `expectCode`: the
 * caller waits for a code field, so the server never clicks the page's way in to look for one.
 */
export async function loginField(client: HubClient, fromChat = false, expectCode = false): Promise<LoginField> {
  const query = [fromChat ? 'from=chat' : '', expectCode ? 'expect=code' : ''].filter(Boolean).join('&');
  const answer = await client.request<Partial<LoginField>>(`/browser/login-field${query ? `?${query}` : ''}`);
  const known: VaultName[] = ['bitwarden', 'onepassword'];
  return {
    field: answer.field === 'username' || answer.field === 'password' ? answer.field : null,
    code: answer.code === true,
    origin: typeof answer.origin === 'string' ? answer.origin : null,
    site: typeof answer.site === 'string' ? answer.site : null,
    in_frame: answer.in_frame === true,
    vaults: Array.isArray(answer.vaults) ? answer.vaults.filter((v): v is VaultName => known.includes(v)) : [],
  };
}

/**
 * Sends the values once, with the origin the user was shown: the server types them only while
 * the page is still on that origin, never into another site's frame.
 */
/** From the chat, the fill goes to the tab the assistant asked the login on, and sends the form. */
const CHAT = { from: 'chat', submit: true } as const;

export function fillLogin(client: HubClient, origin: string, username?: string, password?: string, fromChat = false): Promise<Filled> {
  const body: Record<string, string | boolean> = { origin, ...(fromChat ? CHAT : {}) };
  if (username) body.username = username;
  if (password) body.password = password;
  // A login in two steps waits for its next screen on the hub.
  return client.request<Filled>('/browser/fill', { method: 'POST', body, timeoutMs: 45_000 });
}

/** A one-time code, typed into the page's code field on the origin the user was shown, then sent. */
export function fillCode(client: HubClient, origin: string, code: string, fromChat = false): Promise<Filled> {
  const body: Record<string, string | boolean> = { origin, code, submit: true };
  if (fromChat) body.from = 'chat';
  return client.request<Filled>('/browser/fill', { method: 'POST', body, timeoutMs: 45_000 });
}

/** The server's vault fills the page itself: no value passes through the app. */
export function vaultFill(client: HubClient, origin: string, fromChat = false): Promise<Filled> {
  return client.request<Filled>('/browser/vault-fill', { method: 'POST', body: { origin, ...(fromChat ? CHAT : {}) } });
}
