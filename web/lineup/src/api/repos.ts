/**
 * The followed repositories (docs/hub-api.md §29, `hub_repos.py`): the accounts on GitHub,
 * GitLab and Azure DevOps the dev activity reads, and which of their repositories it follows,
 * for what. API level 4, with `dev` in `/about`; an older server, or the dev activity turned
 * off, answers `404`, which the app reads as "not on this server" and shows nothing.
 *
 * A token is sent once, in a write's body, and never comes back: an account says only
 * `has_token`. Nothing here keeps a token after the call.
 */

import { queryOptions } from '@tanstack/react-query';
import { newIdempotencyKey, type HubClient } from './client';

export const REPOS_LEVEL = 4;

/** What a repository may be followed for, in the order the app shows them. */
export const FOLLOW_KINDS = ['prs', 'ci', 'issues', 'security', 'jobs'] as const;
export type FollowKind = (typeof FOLLOW_KINDS)[number];
export type Follow = Partial<Record<FollowKind, boolean>>;

/** The providers this app knows; a newer server's other ones are left out. */
export const PROVIDER_KINDS = ['github', 'gitlab', 'ado'] as const;
export type ProviderKind = (typeof PROVIDER_KINDS)[number];

export type AccountAuth = 'device' | 'token' | 'computers' | 'server';

export interface Provider {
  kind: string;
  label: string;
  default_host: string;
  /** The server has an OAuth application for `default_host`. */
  device_flow: boolean;
  /** The hosts it has one for. */
  oauth_hosts: string[];
  /** Azure DevOps: an organization is required. */
  needs_org: boolean;
  /** May be followed through the computers' pr-watch. */
  via_computers: boolean;
  /** GitHub: the server's own token may be used. */
  server_token: boolean;
  follows: string[];
  read_scopes: string[];
  write_scopes: string[];
  token_url: string | null;
  token_read: string | null;
  token_write: string | null;
}

export interface Account {
  id: string;
  provider: string;
  host: string;
  org: string | null;
  label: string;
  auth: AccountAuth | (string & {});
  login: string | null;
  has_token: boolean;
  signing_in: boolean;
  write: boolean;
  /** Write is on but the sign-in lacks its scopes. */
  write_needs_sign_in: boolean;
  paused: boolean;
  everything: boolean;
  scopes: string[];
  /** Missing from an older server: read it with `portOf`. */
  port?: number;
  /** A self-managed host on the user's own network; missing means off (`onLocalNetwork`). */
  local_network?: boolean;
  followed: number;
  error: 'token_refused' | 'signed_out' | (string & {}) | null;
  added: string | null;
}

export interface Device {
  user_code: string;
  verification_uri: string;
  verification_uri_complete: string | null;
  interval: number;
  expires_in: number;
}

export interface Repo {
  id: string;
  account: string;
  provider: string;
  path: string;
  name: string;
  url: string;
  follow: Follow;
  /** True also while its account is paused. */
  paused: boolean;
  added: string | null;
}

export interface ProviderRepo {
  path: string;
  name: string;
  url: string;
  private: boolean;
  description: string | null;
  archived: boolean;
  pushed_at: string | null;
  followed: Repo | null;
}

export interface AccountsAnswer {
  providers: Provider[];
  later: string[];
  accounts: Account[];
}

export type PollState = 'pending' | 'done' | 'expired' | 'denied' | 'none';

export interface NewAccount {
  provider: string;
  host?: string;
  port?: number;
  local_network?: boolean;
  org?: string;
  auth?: AccountAuth;
  token?: string;
  write?: boolean;
  everything?: boolean;
}

export const accountsKey = ['dev-accounts'] as const;
export const followedKey = ['dev-followed'] as const;

export function accountsQuery(client: HubClient) {
  return queryOptions({
    queryKey: accountsKey,
    queryFn: () => client.request<AccountsAnswer>('/dev/accounts'),
    retry: false,
  });
}

export function followedQuery(client: HubClient) {
  return queryOptions({
    queryKey: followedKey,
    queryFn: () => client.request<{ repos: Repo[]; accounts: Account[] }>('/dev/repos'),
    retry: false,
  });
}

export function providerReposQuery(client: HubClient, account: string, q: string) {
  return queryOptions({
    queryKey: ['dev-provider-repos', account, q] as const,
    queryFn: () =>
      client.request<{ repos: ProviderRepo[]; account: Account }>(`/dev/accounts/${encodeURIComponent(account)}/repos`, {
        query: { q: q || undefined },
        etag: false,
      }),
    retry: false,
    staleTime: 30_000,
  });
}

/**
 * Adds an account; `device` in the answer when the sign-in started. A retry passes the same
 * `key`. The token is only in this call's body.
 */
export function addAccount(client: HubClient, body: NewAccount, key = newIdempotencyKey()) {
  return client.request<{ account: Account; device?: Device }>('/dev/accounts', { method: 'POST', body, idempotencyKey: key });
}

export function updateAccount(
  client: HubClient,
  id: string,
  body: AccountChange & { token?: string },
) {
  return client.request<{ account: Account }>(`/dev/accounts/${encodeURIComponent(id)}`, { method: 'PUT', body });
}

export type AccountChange = { paused?: boolean; write?: boolean; everything?: boolean; local_network?: boolean };

export const DEFAULT_PORT = 443;

export function portOf(account: Account): number {
  const port = account.port;
  return typeof port === 'number' && Number.isInteger(port) && port > 0 && port < 65536 ? port : DEFAULT_PORT;
}

export function onLocalNetwork(account: Account): boolean {
  return account.local_network === true;
}

export function removeAccount(client: HubClient, id: string) {
  return client.request<void>(`/dev/accounts/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

/** A new sign-in: to allow actions, or after the token was refused. */
export function startDevice(client: HubClient, id: string, write?: boolean) {
  return client.request<{ device: Device; account: Account }>(`/dev/accounts/${encodeURIComponent(id)}/device`, {
    method: 'POST',
    body: write === undefined ? {} : { write },
  });
}

/** One look at the sign-in; call it every `interval` seconds while `pending`. */
export function pollDevice(client: HubClient, id: string) {
  return client.request<{ state: PollState | (string & {}); account: Account }>(
    `/dev/accounts/${encodeURIComponent(id)}/device/poll`,
    { method: 'POST', body: {} },
  );
}

export function followRepo(
  client: HubClient,
  body: { account: string; path: string; url?: string; follow?: Follow; paused?: boolean },
) {
  return client.request<{ repo: Repo }>('/dev/repos', { method: 'PUT', body });
}

export function updateRepo(client: HubClient, id: string, body: { follow?: Follow; paused?: boolean }) {
  return client.request<{ repo: Repo }>(`/dev/repos/${encodeURIComponent(id)}`, { method: 'PUT', body });
}

export function unfollowRepo(client: HubClient, id: string) {
  return client.request<void>(`/dev/repos/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

export function isProviderKind(kind: string): kind is ProviderKind {
  return (PROVIDER_KINDS as readonly string[]).includes(kind);
}

/** The kinds a provider's repositories may be followed for, in the app's order. */
export function followsOf(provider: Provider | undefined): FollowKind[] {
  const offered = provider?.follows ?? ['prs', 'ci', 'issues'];
  return FOLLOW_KINDS.filter((kind) => offered.includes(kind));
}
