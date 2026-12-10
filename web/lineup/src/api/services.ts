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
  vaults: VaultName[];
}

export interface Filled {
  status: 'filled';
  filled: ('username' | 'password')[];
  vault?: VaultName;
}

/** `fromChat`: the chat's fill link, for the tab the assistant asked a login on. */
export async function loginField(client: HubClient, fromChat = false): Promise<LoginField> {
  const answer = await client.request<Partial<LoginField>>(fromChat ? '/browser/login-field?from=chat' : '/browser/login-field');
  const known: VaultName[] = ['bitwarden', 'onepassword'];
  return {
    field: answer.field === 'username' || answer.field === 'password' ? answer.field : null,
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

/** The server's vault fills the page itself: no value passes through the app. */
export function vaultFill(client: HubClient, origin: string, fromChat = false): Promise<Filled> {
  return client.request<Filled>('/browser/vault-fill', { method: 'POST', body: { origin, ...(fromChat ? CHAT : {}) } });
}
