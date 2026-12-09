/**
 * A connector signed in from the app (docs/hub-api.md §2.10): the server runs the service's
 * browser sign-in (OAuth 2.1 with PKCE) and keeps the tokens; the web app only opens the login
 * page and hands back, in a POST body, what the browser came back with.
 */

import { BASE_PATH } from '../app/links';
import { language } from '../shared/i18n';
import type { HubClient } from './client';
import type { FeatureSheet, FeatureState } from './features';

/** The web app's page the service sends the browser back to. */
export const CALLBACK_PATH = '/connectors/callback';

/** Told by the callback tab to the tab that started the sign-in (same origin only). */
export const SIGN_IN_CHANNEL = 'lineup-connectors';

export function callbackUri(origin: string = window.location.origin): string {
  return `${origin}${BASE_PATH}${CALLBACK_PATH}`;
}

export interface SignInStart {
  name: string;
  url: string;
  label?: string;
  scope?: string;
  client_id?: string;
  writes?: 'off' | 'confirm';
}

export interface StartedSignIn {
  id: string;
  authorize_url: string;
  redirect_uri: string;
  expires_at: string;
}

export interface FinishedSignIn {
  status: 'connected' | 'declined';
  name: string;
  account: string | null;
}

/** A connector's sign-in as a sheet item shows it; never a token. */
export interface SignedIn {
  account: string | null;
  at: string | null;
  revocable: boolean;
}

export async function startConnectorSignIn(client: HubClient, start: SignInStart): Promise<StartedSignIn> {
  const body: Record<string, string> = { name: start.name, url: start.url, redirect_uri: callbackUri() };
  for (const key of ['label', 'scope', 'client_id', 'writes'] as const) {
    const value = start[key]?.trim();
    if (value) body[key] = value;
  }
  const answer = await client.request<{ sign_in: StartedSignIn }>('/features/connectors/sign-in', {
    method: 'POST',
    query: { lang: language() },
    body,
  });
  return answer.sign_in;
}

export async function completeConnectorSignIn(
  client: HubClient,
  answer: { state: string; code?: string | null; error?: string | null },
): Promise<{ sign_in: FinishedSignIn; feature: FeatureState; settings: FeatureSheet }> {
  const body: Record<string, string> = { state: answer.state };
  if (answer.code) body.code = answer.code;
  if (answer.error) body.error = answer.error;
  return client.request('/features/connectors/sign-in/complete', { method: 'POST', query: { lang: language() }, body });
}

export async function disconnectConnector(
  client: HubClient,
  name: string,
): Promise<{ revoked: boolean; feature: FeatureState; settings: FeatureSheet }> {
  return client.request(`/features/connectors/sign-in/${encodeURIComponent(name)}`, {
    method: 'DELETE',
    query: { lang: language() },
  });
}

export function signedInOf(item: Record<string, unknown> | undefined): SignedIn | null {
  const found = item?.signed_in;
  if (!found || typeof found !== 'object') return null;
  const value = found as Partial<SignedIn>;
  return {
    account: typeof value.account === 'string' && value.account ? value.account : null,
    at: typeof value.at === 'string' && value.at ? value.at : null,
    revocable: value.revocable === true,
  };
}
