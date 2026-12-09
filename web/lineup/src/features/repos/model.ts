/** What Followed repositories derives from the hub's answers, and its failures in words. */

import { isHubError } from '../../api/errors';
import {
  DEFAULT_PORT,
  FOLLOW_KINDS,
  REPOS_LEVEL,
  onLocalNetwork,
  portOf,
  type Account,
  type Follow,
  type Provider,
  type Repo,
} from '../../api/repos';
import { aboutStore, apiLevel, offers } from '../../shared/assistant';
import { assistantErrorText } from '../settings/AssistantParts';
import { reposCopy as copy } from './copy';

/** The server has followed repositories and the dev activity is on (docs/compat.md, level 4). */
export function reposOffered(): boolean {
  return apiLevel() >= REPOS_LEVEL && offers('dev');
}

/** The same, drawn again when `/about` changes (a server updated to level 4 while open). */
export function useReposOffered(): boolean {
  aboutStore.use();
  return reposOffered();
}

/** The hub's own code of a failure (`exists`, `no_oauth_app`, `token_refused`), else the client's. */
export function codeOf(error: unknown): string {
  if (!isHubError(error)) return 'unknown';
  const raw = error.body?.code;
  return typeof raw === 'string' ? raw : error.code;
}

export function reposErrorText(error: unknown): string {
  switch (codeOf(error)) {
    case 'token_refused':
      return copy.repos.tokenRefused;
    case 'signed_out':
      return copy.repos.signedOut;
    case 'upstream':
    case 'host_refused':
      return copy.repos.upstream;
    case 'too_many':
      return copy.add.errors.tooMany;
    case 'exists':
      return copy.add.errors.exists;
    case 'no_oauth_app':
      return copy.add.errors.noOauthApp;
    default:
      return assistantErrorText(error, copy.off);
  }
}

/** "GitHub · github.com", "GitLab · git.example.com:8443", "Azure DevOps · acme". */
export function accountPlace(account: Account): string {
  const port = portOf(account);
  const host = port === DEFAULT_PORT ? account.host : `${account.host}:${port}`;
  return copy.account.where(account.label, account.org || host);
}

/** A host typed in by the user (GitHub Enterprise, a self-managed GitLab), not the provider's own. */
export function isCustomHost(provider: Provider | undefined, host: string): boolean {
  if (!provider || provider.needs_org || provider.kind === 'ado') return false;
  const chosen = host.trim().toLowerCase();
  return chosen !== '' && chosen !== provider.default_host.toLowerCase();
}

/** The local-network switch shows on a custom host, and always while it is on, so it can be turned off. */
export function offersLocalNetwork(account: Account, provider: Provider | undefined): boolean {
  return onLocalNetwork(account) || isCustomHost(provider, account.host);
}

/** Who the account reads as: its login, or how it is read. */
export function accountWho(account: Account): string {
  if (account.auth === 'computers') return copy.account.viaComputers;
  if (account.auth === 'server') return account.login ? copy.account.signedInAs(account.login) : copy.account.serverToken;
  if (account.login && account.has_token) return copy.account.signedInAs(account.login);
  return account.signing_in ? copy.account.signingIn : copy.account.notSignedIn;
}

/** Whether the server can sign in to this host with the device flow. */
export function deviceFlowFor(provider: Provider | undefined, host: string): boolean {
  if (!provider) return false;
  const chosen = host.trim().toLowerCase();
  if (!chosen || chosen === provider.default_host) return provider.device_flow;
  return provider.oauth_hosts.includes(chosen);
}

/** A sign-in the account needs before it can list or read anything. */
export function needsSignIn(account: Account): boolean {
  if (account.auth !== 'device' && account.auth !== 'token') return false;
  return !account.has_token || account.error === 'token_refused' || account.error === 'signed_out';
}

/** Every kind off: the repository is left out of an account that follows everything. */
export function leftOut(repo: Repo | null | undefined): boolean {
  return Boolean(repo) && FOLLOW_KINDS.every((kind) => !repo!.follow[kind]);
}

export const NOTHING: Follow = { prs: false, ci: false, issues: false, security: false, jobs: false };

/** The repository's `follow` with one kind changed, every kind this app knows sent as it is. */
export function followWith(repo: Repo, kind: (typeof FOLLOW_KINDS)[number], on: boolean): Follow {
  const next: Follow = {};
  for (const known of FOLLOW_KINDS) next[known] = Boolean(repo.follow[known]);
  next[kind] = on;
  return next;
}

/** Only an https link leaves the app. */
export function httpsUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    return new URL(url).protocol === 'https:' ? url : null;
  } catch {
    return null;
  }
}

export function hostOf(url: string): string {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}
