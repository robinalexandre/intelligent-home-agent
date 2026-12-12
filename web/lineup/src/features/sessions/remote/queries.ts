/**
 * The remote reads, polled while they are shown (no push yet, docs/hub-api.md §8.4), and the
 * one step a trusted write may need: a passkey check in this browser, then the same call again.
 */

import { useQuery } from '@tanstack/react-query';
import { isHubError } from '../../../api/errors';
import { hub } from '../../../api/hub';
import { getRemote, getRights, listCommands, listPrompts, type RemoteStatus } from '../../../api/sessionsRemote';
import { passkeysSupported, unlockWithPasskey } from '../../../auth/passkey';
import { offers } from '../../../shared/assistant';
import { isActive } from './model';

export const REMOTE_KEY = ['sessions', 'remote'] as const;
const STATUS_KEY = [...REMOTE_KEY, 'status'] as const;
export const PROMPTS_KEY = [...REMOTE_KEY, 'prompts'] as const;
export const COMMANDS_KEY = [...REMOTE_KEY, 'commands'] as const;

const ACTIVE_POLL_MS = 4_000;
const IDLE_POLL_MS = 30_000;

/** Whether this hub says it has the feature; a 404 on its routes hides it too. */
export function remoteOffered(): boolean {
  return offers('sessions') && offers('sessions_remote');
}

/** Every computer's switches, or null on a hub without the feature. */
export function useRemoteStatus(poll = false) {
  const offered = remoteOffered();
  return useQuery({
    queryKey: STATUS_KEY,
    enabled: offered,
    staleTime: 15_000,
    refetchInterval: poll ? IDLE_POLL_MS : false,
    queryFn: async ({ signal }): Promise<RemoteStatus | null> => {
      try {
        return await getRemote(hub, signal);
      } catch (error) {
        if (isHubError(error, 'not_found')) return null;
        throw error;
      }
    },
  });
}

export function useSessionCommands(sessionId: string, enabled: boolean) {
  return useQuery({
    queryKey: [...COMMANDS_KEY, sessionId],
    enabled,
    queryFn: ({ signal }) => listCommands(hub, { session_id: sessionId, limit: 20 }, signal),
    refetchInterval: (query) => ((query.state.data ?? []).some(isActive) ? ACTIVE_POLL_MS : IDLE_POLL_MS),
  });
}

export function useSessionPrompts(sessionId: string, enabled: boolean, running: boolean) {
  return useQuery({
    queryKey: [...PROMPTS_KEY, sessionId],
    enabled,
    queryFn: ({ signal }) => listPrompts(hub, { state: 'pending', session_id: sessionId }, signal),
    refetchInterval: running ? ACTIVE_POLL_MS : IDLE_POLL_MS,
  });
}

/** Every pending prompt, for the badge on Sessions. */
export function usePendingPrompts() {
  const status = useRemoteStatus();
  return useQuery({
    queryKey: [...PROMPTS_KEY, 'all'],
    enabled: remoteOffered() && Boolean(status.data),
    queryFn: ({ signal }) => listPrompts(hub, { state: 'pending' }, signal),
    refetchInterval: IDLE_POLL_MS,
    staleTime: 10_000,
  });
}

export function useRights(sessionId: string) {
  return useQuery({
    queryKey: [...REMOTE_KEY, 'rights', sessionId],
    queryFn: ({ signal }) => getRights(hub, sessionId, signal),
    staleTime: 30_000,
  });
}

/**
 * Runs a write that needs a trusted app; a browser asked for its passkey check (`403
 * passkey_required`) does it, then runs the write once more with the step-up token.
 */
export async function trusted<T>(run: () => Promise<T>): Promise<T> {
  try {
    return await run();
  } catch (error) {
    if (!isHubError(error, 'passkey_required') || !passkeysSupported()) throw error;
    await unlockWithPasskey(hub);
    return run();
  }
}
