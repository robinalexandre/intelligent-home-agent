/**
 * The Accounts screen (docs/hub-api.md §28, `hub_accounts.py`): every personal account the
 * assistant reads (mail, calendars, contacts), added, paused and removed from the app.
 *
 * Secrets go one way: a password or a sign-in goes to the hub in one request body and never
 * comes back; nothing here keeps one. Answers are read leniently: an unknown field is skipped,
 * an unknown value falls back, and one odd account never hides the others.
 */

import { queryOptions } from '@tanstack/react-query';
import { newIdempotencyKey, type HubClient } from './client';

export type ServiceName = 'mail' | 'calendar' | 'contacts';
export const SERVICES: readonly ServiceName[] = ['mail', 'calendar', 'contacts'];
export type Access = 'read' | 'write';
export type AccountStatus = 'ok' | 'paused' | 'needs_sign_in' | 'error';
export type FlowStatus = 'waiting' | 'done' | 'expired' | 'declined' | 'failed';

export interface HostPort {
  host: string;
  port: number | null;
}

export interface ProviderOAuth {
  kind: 'pkce' | 'device_code' | string;
  /** The Apple app's own sign-in; the web app never uses it. */
  hasApp: boolean;
  /** `POST /accounts/oauth/google/web` works on this hub. */
  web: boolean;
}

export interface Provider {
  id: string;
  name: string;
  auth: ('password' | 'oauth')[];
  services: ServiceName[];
  /** With a password, when narrower than `services` (Google: mail only). */
  password_services: ServiceName[];
  /** With the provider's sign-in (Google: the calendar; Gmail stays on an app password). */
  oauth_services: ServiceName[];
  help_url: string | null;
  fields: ('imap' | 'smtp' | 'caldav_url' | 'carddav_url')[];
  imap: HostPort | null;
  smtp: HostPort | null;
  oauth: ProviderOAuth | null;
}

export interface Calendar {
  id: string;
  name: string;
  color: string | null;
  show: boolean;
  write: boolean;
  can_write: boolean;
  default: boolean;
}

export interface MailService {
  on: boolean;
  paused: boolean;
  access: Access;
  realtime: boolean;
  send: boolean;
  send_available: boolean;
  /** Why this mailbox can't send whatever its switch says (read-only, no SMTP...). */
  send_why: string | null;
}

export interface CalendarService {
  on: boolean;
  paused: boolean;
  access: Access;
  calendars: Calendar[];
}

export interface ContactsService {
  on: boolean;
  paused: boolean;
}

export interface Account {
  id: string;
  provider: string;
  label: string;
  address: string;
  auth: 'password' | 'oauth';
  source: 'app' | 'server';
  paused: boolean;
  status: AccountStatus;
  error: string | null;
  added_at: string | null;
  services: {
    mail: MailService | null;
    calendar: CalendarService | null;
    contacts: ContactsService | null;
  };
}

export interface Flow {
  id: string;
  provider: string;
  status: FlowStatus;
  expires_at: string | null;
  authorize_url: string | null;
  user_code: string | null;
  verification_uri: string | null;
  interval: number;
  account: Account | null;
  error: string | null;
}

export interface AccountsList {
  providers: Provider[];
  accounts: Account[];
}

/** What to use, chosen before the sign-in. */
export interface Choices {
  mail?: { on: boolean; access: Access };
  calendar?: { on: boolean; access: Access };
  contacts?: { on: boolean };
}

/** Every key optional: only what changes is sent. */
export interface Changes {
  mail?: Partial<Pick<MailService, 'on' | 'paused' | 'access' | 'realtime' | 'send'>>;
  calendar?: Partial<Pick<CalendarService, 'on' | 'paused' | 'access'>> & {
    calendars?: { id: string; show?: boolean; write?: boolean; default?: boolean }[];
  };
  contacts?: Partial<Pick<ContactsService, 'on' | 'paused'>>;
}

export interface AccountChange {
  label?: string;
  paused?: boolean;
  services?: Changes;
}

export interface PasswordSignIn {
  provider: string;
  address: string;
  password: string;
  username?: string;
  label?: string;
  imap?: { host: string; port?: number };
  smtp?: { host: string; port?: number };
  caldav_url?: string;
  carddav_url?: string;
  services: Choices;
}

// --- Lenient reading ----------------------------------------------------------------------

type Raw = Record<string, unknown>;

const isObject = (value: unknown): value is Raw => typeof value === 'object' && value !== null && !Array.isArray(value);
const text = (value: unknown, fallback = ''): string => (typeof value === 'string' ? value : fallback);
const textOrNull = (value: unknown): string | null => (typeof value === 'string' && value !== '' ? value : null);
const flag = (value: unknown, fallback = false): boolean => (typeof value === 'boolean' ? value : fallback);
const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
const oneOf = <T extends string>(value: unknown, choices: readonly T[], fallback: T): T =>
  typeof value === 'string' && (choices as readonly string[]).includes(value) ? (value as T) : fallback;
const services = (value: unknown): ServiceName[] => list(value).filter((v): v is ServiceName => SERVICES.includes(v as ServiceName));

function hostPort(value: unknown): HostPort | null {
  if (!isObject(value) || typeof value.host !== 'string' || !value.host) return null;
  return { host: value.host, port: typeof value.port === 'number' ? value.port : null };
}

export function readProvider(value: unknown): Provider | null {
  if (!isObject(value) || typeof value.id !== 'string' || !value.id) return null;
  const oauth = isObject(value.oauth)
    ? { kind: text(value.oauth.kind, 'pkce'), hasApp: isObject(value.oauth.app), web: flag(value.oauth.web) }
    : null;
  const offered = services(value.services);
  const withPassword = services(value.password_services);
  // A hub that does not say gives the sign-in everything but Gmail's mail.
  const signedIn = Array.isArray(value.oauth_services)
    ? services(value.oauth_services)
    : offered.filter((s) => value.id !== 'google' || s !== 'mail');
  return {
    id: value.id,
    name: text(value.name, value.id),
    auth: list(value.auth).filter((a): a is 'password' | 'oauth' => a === 'password' || a === 'oauth'),
    services: offered,
    password_services: withPassword.length > 0 ? withPassword : offered,
    oauth_services: signedIn,
    help_url: safeUrl(value.help_url),
    fields: list(value.fields).filter((f): f is Provider['fields'][number] =>
      ['imap', 'smtp', 'caldav_url', 'carddav_url'].includes(f as string),
    ),
    imap: hostPort(value.imap),
    smtp: hostPort(value.smtp),
    oauth,
  };
}

function readCalendar(value: unknown): Calendar | null {
  if (!isObject(value) || typeof value.id !== 'string') return null;
  return {
    id: value.id,
    name: text(value.name, value.id),
    color: typeof value.color === 'string' && /^#[0-9a-f]{3,8}$/i.test(value.color) ? value.color : null,
    show: flag(value.show, true),
    write: flag(value.write),
    can_write: flag(value.can_write),
    default: flag(value.default),
  };
}

function readMail(value: unknown): MailService | null {
  if (!isObject(value)) return null;
  return {
    on: flag(value.on),
    paused: flag(value.paused),
    access: oneOf(value.access, ['read', 'write'] as const, 'read'),
    realtime: flag(value.realtime, true),
    send: flag(value.send),
    send_available: flag(value.send_available),
    send_why: typeof value.send_why === 'string' && value.send_why ? value.send_why : null,
  };
}

function readCalendarService(value: unknown): CalendarService | null {
  if (!isObject(value)) return null;
  return {
    on: flag(value.on),
    paused: flag(value.paused),
    access: oneOf(value.access, ['read', 'write'] as const, 'read'),
    calendars: list(value.calendars)
      .map(readCalendar)
      .filter((c): c is Calendar => c !== null),
  };
}

function readContacts(value: unknown): ContactsService | null {
  if (!isObject(value)) return null;
  return { on: flag(value.on), paused: flag(value.paused) };
}

export function readAccount(value: unknown): Account | null {
  if (!isObject(value) || typeof value.id !== 'string' || !value.id) return null;
  const raw = isObject(value.services) ? value.services : {};
  return {
    id: value.id,
    provider: text(value.provider, 'other'),
    label: text(value.label),
    address: text(value.address),
    auth: oneOf(value.auth, ['password', 'oauth'] as const, 'password'),
    source: oneOf(value.source, ['app', 'server'] as const, 'app'),
    paused: flag(value.paused),
    status: oneOf(value.status, ['ok', 'paused', 'needs_sign_in', 'error'] as const, 'ok'),
    error: textOrNull(value.error),
    added_at: textOrNull(value.added_at),
    services: { mail: readMail(raw.mail), calendar: readCalendarService(raw.calendar), contacts: readContacts(raw.contacts) },
  };
}

export function readFlow(value: unknown): Flow | null {
  if (!isObject(value) || typeof value.id !== 'string' || !value.id) return null;
  const interval = typeof value.interval === 'number' && value.interval > 0 ? value.interval : 5;
  return {
    id: value.id,
    provider: text(value.provider),
    // An unknown state reads as still waiting: the next read may know it.
    status: oneOf(value.status, ['waiting', 'done', 'expired', 'declined', 'failed'] as const, 'waiting'),
    expires_at: textOrNull(value.expires_at),
    authorize_url: safeUrl(value.authorize_url),
    user_code: textOrNull(value.user_code),
    verification_uri: safeUrl(value.verification_uri),
    interval: Math.min(Math.max(interval, 1), 60),
    account: readAccount(value.account),
    error: textOrNull(value.error),
  };
}

/** Only an `https:` address is followed or linked: anything else reads as none. */
export function safeUrl(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  try {
    return new URL(value).protocol === 'https:' ? value : null;
  } catch {
    return null;
  }
}

export function readAccounts(value: unknown): AccountsList {
  const raw = isObject(value) ? value : {};
  return {
    providers: list(raw.providers)
      .map(readProvider)
      .filter((p): p is Provider => p !== null),
    accounts: list(raw.accounts)
      .map(readAccount)
      .filter((a): a is Account => a !== null),
  };
}

function oneAccount(value: unknown): Account {
  const account = readAccount(isObject(value) ? value.account : null);
  if (!account) throw new Error('The hub answered no account.');
  return account;
}

function oneFlow(value: unknown): Flow {
  const flow = readFlow(isObject(value) ? value.flow : null);
  if (!flow) throw new Error('The hub answered no sign-in.');
  return flow;
}

// --- Routes -------------------------------------------------------------------------------

const accountPath = (id: string) => `/accounts/${encodeURIComponent(id)}`;
const flowPath = (id: string) => `/accounts/flows/${encodeURIComponent(id)}`;

export function accountsQuery(client: HubClient) {
  return queryOptions({
    queryKey: ['accounts'] as const,
    queryFn: async () => readAccounts(await client.request<unknown>('/accounts')),
  });
}

/** The hub checks the login first; the password is never sent back. */
export async function addAccount(client: HubClient, body: PasswordSignIn, key = newIdempotencyKey()): Promise<Account> {
  return oneAccount(await client.request<unknown>('/accounts', { method: 'POST', body, idempotencyKey: key }));
}

/** The web app's Google sign-in: the hub keeps the PKCE verifier and answers where to go. */
export async function startGoogleWeb(client: HubClient, choices: Choices): Promise<Flow> {
  return oneFlow(await client.request<unknown>('/accounts/oauth/google/web', { method: 'POST', body: { services: choices } }));
}

/** Microsoft's device code: the user types `user_code` at `verification_uri`. */
export async function startMicrosoft(client: HubClient, choices: Choices): Promise<Flow> {
  return oneFlow(await client.request<unknown>('/accounts/oauth/microsoft', { method: 'POST', body: { services: choices } }));
}

export async function getFlow(client: HubClient, id: string): Promise<Flow> {
  return oneFlow(await client.request<unknown>(flowPath(id), { etag: false }));
}

export function cancelFlow(client: HubClient, id: string) {
  return client.request<void>(flowPath(id), { method: 'DELETE' });
}

export async function changeAccount(client: HubClient, id: string, change: AccountChange): Promise<Account> {
  return oneAccount(await client.request<unknown>(accountPath(id), { method: 'PATCH', body: change }));
}

export async function refreshCalendars(client: HubClient, id: string): Promise<Account> {
  return oneAccount(await client.request<unknown>(`${accountPath(id)}/calendars/refresh`, { method: 'POST', body: {} }));
}

/** Its services stop at once; for Google the hub also revokes the sign-in. */
export function removeAccount(client: HubClient, id: string) {
  return client.request<void>(accountPath(id), { method: 'DELETE' });
}

export type SignInWay = 'password' | 'google' | 'microsoft';

/** Every way this web app can sign in at a provider, OAuth first; none: not here. */
/** Google's sign-in works on this hub, but only from the Apple app (no web client of its own). */
export function signInOnAppsOnly(provider: Provider): boolean {
  return provider.auth.includes('oauth') && provider.oauth?.kind === 'pkce' && !provider.oauth.web;
}

export function webSignIns(provider: Provider): SignInWay[] {
  const ways: SignInWay[] = [];
  if (provider.auth.includes('oauth')) {
    if (provider.oauth?.kind === 'device_code') ways.push('microsoft');
    else if (provider.oauth?.web) ways.push('google');
  }
  if (provider.auth.includes('password')) ways.push('password');
  return ways;
}

/** Leaving for the provider's sign-in page; a seam the tests replace. */
export const browser = {
  go(url: string): void {
    window.location.assign(url);
  },
};
