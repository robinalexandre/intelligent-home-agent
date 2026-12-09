/**
 * The lines a computer runs to answer a request for self-running handoffs (docs/hub-api.md §6.2),
 * built here from a fixed template, never taken from the server: a server that could send a
 * shell line could make the user paste anything on their computer. Only the request's id and the
 * hub's fingerprint go in, each checked against a strict pattern and single-quoted; anything off
 * and there is no line at all.
 */

const RUNNER = 'bash ~/.claude/skills/handoff/handoff.sh';
/** The name the hub signs as; fixed here too, never read from the answer. */
export const SIGNER = 'lineup';
const ID = /^[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-z0-9._-]{1,100}$/;
const FINGERPRINT = /^SHA256:[A-Za-z0-9+/]{43}=*$/;

export interface TrustCommands {
  approve: string;
  refuse: string;
}

export function validRequestId(id: unknown): id is string {
  return typeof id === 'string' && ID.test(id);
}

export function validFingerprint(fingerprint: unknown): fingerprint is string {
  return typeof fingerprint === 'string' && FINGERPRINT.test(fingerprint);
}

/** The approve and refuse lines, or null when the id or the fingerprint is not one we trust. */
export function trustCommands(id: unknown, fingerprint: unknown): TrustCommands | null {
  if (!validRequestId(id) || !validFingerprint(fingerprint)) return null;
  return {
    approve: `${RUNNER} trust ${SIGNER} '${fingerprint}' && ${RUNNER} sign '${id}' && ${RUNNER} done '${id}'`,
    refuse: `${RUNNER} cancel '${id}'`,
  };
}
