/**
 * The Hub's error envelope (docs/hub-api.md §1.1) as one typed error class, plus the
 * failures that never reach the server (offline, timeout, unreadable answer).
 */

export type HubErrorCode =
  | 'bad_request'
  | 'unauthorized'
  | 'forbidden'
  | 'not_found'
  | 'runs_by_itself'
  | 'needs_repo'
  | 'name_taken'
  | 'host_unreachable'
  | 'not_github'
  | 'host_refused'
  | 'gap'
  | 'changed_elsewhere'
  | 'too_large'
  | 'invalid'
  | 'too_long'
  | 'rate_limited'
  | 'internal'
  | 'upstream'
  | 'disabled'
  | 'jobs_off'
  | 'no_meals'
  | 'proposal_changed'
  | 'busy'
  | 'answered'
  // Passkeys and the position history (§2.7).
  | 'passkey_required'
  | 'no_passkey'
  | 'untrusted_pairing'
  | 'enrollment_closed'
  | 'challenge_expired'
  | 'needs_domain'
  | 'needs_https'
  // Accounts (§28).
  | 'sign_in_failed'
  | 'exists'
  | 'not_available'
  | 'reauthorize'
  // Client side: the request never got an answer, or not one the client can read.
  | 'offline'
  | 'timeout'
  | 'decoding'
  | 'unknown';

const SERVER_CODES: ReadonlySet<string> = new Set<HubErrorCode>([
  'bad_request',
  'unauthorized',
  'forbidden',
  'not_found',
  'runs_by_itself',
  'needs_repo',
  'name_taken',
  'host_unreachable',
  'not_github',
  'host_refused',
  'gap',
  'changed_elsewhere',
  'too_large',
  'invalid',
  'too_long',
  'rate_limited',
  'internal',
  'upstream',
  'disabled',
  'jobs_off',
  'no_meals',
  'proposal_changed',
  'busy',
  'answered',
  'passkey_required',
  'no_passkey',
  'untrusted_pairing',
  'enrollment_closed',
  'challenge_expired',
  'needs_domain',
  'needs_https',
  'sign_in_failed',
  'exists',
  'not_available',
  'reauthorize',
]);

/** The code a status implies when the body is not the envelope (a proxy's HTML page). */
export function codeForStatus(status: number): HubErrorCode {
  switch (status) {
    case 400:
    case 405:
      return 'bad_request';
    case 401:
      return 'unauthorized';
    case 403:
      return 'forbidden';
    case 404:
      return 'not_found';
    case 412:
      return 'changed_elsewhere';
    case 413:
      return 'too_large';
    case 422:
      return 'invalid';
    case 429:
      return 'rate_limited';
    case 502:
    case 504:
      return 'upstream';
    case 503:
      return 'disabled';
    default:
      return status >= 500 ? 'internal' : 'unknown';
  }
}

export function asCode(value: unknown, status: number): HubErrorCode {
  return typeof value === 'string' && SERVER_CODES.has(value) ? (value as HubErrorCode) : codeForStatus(status);
}

export class HubError extends Error {
  readonly code: HubErrorCode;
  /** The HTTP status, 0 when the request got no answer. */
  readonly status: number;
  /** The server's English `detail`, for developers (the UI maps `code` to French copy). */
  readonly detail: string;
  /** The field a 422 names. */
  readonly field: string | undefined;
  /** Seconds to wait, from `Retry-After` (429). */
  readonly retryAfter: number | undefined;
  /** The whole envelope: a 412 carries `current`, the item as it is now. */
  readonly body: Record<string, unknown> | undefined;

  constructor(init: {
    code: HubErrorCode;
    status: number;
    detail: string;
    field?: string | undefined;
    retryAfter?: number | undefined;
    body?: Record<string, unknown> | undefined;
    cause?: unknown;
  }) {
    super(`${init.code}: ${init.detail}`, init.cause === undefined ? undefined : { cause: init.cause });
    this.name = 'HubError';
    this.code = init.code;
    this.status = init.status;
    this.detail = init.detail;
    this.field = init.field;
    this.retryAfter = init.retryAfter;
    this.body = init.body;
  }

  /** The item as it is on the server, carried by a 412 `changed_elsewhere`. */
  current<T>(): T | undefined {
    return this.body?.current as T | undefined;
  }
}

export function isHubError(error: unknown, code?: HubErrorCode): error is HubError {
  return error instanceof HubError && (code === undefined || error.code === code);
}
