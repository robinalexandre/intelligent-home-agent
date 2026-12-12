/**
 * `GET /dev` for the four lists, and the way the Dev actions run (the native `DevActions`,
 * DESIGN §4.4): a reversible write applies at once and is sent when its 5 s undo toast ends
 * (or the page is left), "Annuler" drops it; a host action runs right after its dialog; a
 * failure says so, with "Réessayer" when trying again can help.
 */

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback, useMemo } from 'react';
import { newIdempotencyKey, type HubResponse } from '../../api/client';
import { DEV_KEY, devQuery, type DevActivity } from '../../api/dev';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { useSession } from '../../auth/session';
import { commonCopy, errorMessage } from '../../shared/copy';
import { useToast } from '../../shared/toast';
import { devCopy } from './copy';
import { safeUrl } from './model';
import type { DevWrite } from './writes';

export function useDev() {
  const { session } = useSession();
  return useQuery({ ...devQuery(hub), enabled: session !== null });
}

/** How long a reversible write waits for "Annuler" (tests set it to 0). */
export const devWriteTiming = { undoMs: 5000 };

/** Writes waiting for their toast to end, sent at once when the page goes away. */
const waiting = new Set<() => void>();
let flushInstalled = false;

function installFlush(): void {
  if (flushInstalled || typeof window === 'undefined') return;
  flushInstalled = true;
  const flush = () => {
    for (const send of [...waiting]) send();
  };
  window.addEventListener('pagehide', flush);
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') flush();
  });
}

export function failureMessage(error: unknown): string {
  if (!isHubError(error)) return commonCopy.state.sendFailed;
  if (error.body?.code === 'head_moved') return devCopy.conversation.headMoved;
  switch (error.code) {
    case 'offline':
    case 'timeout':
      return commonCopy.state.unavailableOffline;
    case 'internal':
    case 'decoding':
    case 'unauthorized':
      return commonCopy.state.sendFailed;
    default:
      return errorMessage(error);
  }
}

export async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Falls back below.
  }
  const area = document.createElement('textarea');
  area.value = text;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.opacity = '0';
  document.body.append(area);
  area.select();
  let done = false;
  try {
    done = document.execCommand('copy');
  } catch {
    done = false;
  }
  area.remove();
  return done;
}

export function useDevActions() {
  const queryClient = useQueryClient();
  const toast = useToast();

  const update = useCallback(
    (change: (data: DevActivity) => DevActivity) =>
      queryClient.setQueryData<HubResponse<DevActivity>>(DEV_KEY, (old) => (old ? { ...old, data: change(old.data) } : old)),
    [queryClient],
  );

  const refreshAfterWrite = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: DEV_KEY });
    void queryClient.invalidateQueries({ queryKey: ['overview'] });
  }, [queryClient]);

  const failed = useCallback(
    (error: unknown, retry?: () => void) => {
      const refused = isHubError(error, 'host_refused');
      toast.show({
        text: failureMessage(error),
        ...(retry && !refused ? { action: { label: commonCopy.retry, onClick: retry } } : {}),
      });
    },
    [toast],
  );

  const send = useCallback(
    function sendWrite<T>(write: DevWrite<T>, key: string, options: { retry: boolean; silent: boolean }) {
      write.send(key).then(
        (answer) => {
          if (write.settle) update((data) => write.settle!(data, answer));
          refreshAfterWrite();
        },
        (error: unknown) => {
          void queryClient.invalidateQueries({ queryKey: DEV_KEY });
          if (options.silent) return;
          failed(
            error,
            options.retry
              ? () => {
                  update(write.apply);
                  sendWrite(write, key, options);
                }
              : undefined,
          );
        },
      );
    },
    [failed, queryClient, refreshAfterWrite, update],
  );

  return useMemo(() => {
    /** A write behind an undo toast: shown at once, sent when the toast ends. */
    function undoable<T>(message: string, write: DevWrite<T>, onUndo?: () => void): void {
      installFlush();
      void queryClient.cancelQueries({ queryKey: DEV_KEY });
      const before = queryClient.getQueryData<HubResponse<DevActivity>>(DEV_KEY);
      update(write.apply);
      const key = newIdempotencyKey();
      let settled = false;
      const fire = () => {
        if (settled) return;
        settled = true;
        window.clearTimeout(timer);
        waiting.delete(fire);
        send(write, key, { retry: true, silent: false });
      };
      const timer = window.setTimeout(fire, devWriteTiming.undoMs);
      waiting.add(fire);
      toast.show({
        text: message,
        action: {
          label: commonCopy.cancel,
          onClick: () => {
            if (settled) return;
            settled = true;
            window.clearTimeout(timer);
            waiting.delete(fire);
            if (before) queryClient.setQueryData(DEV_KEY, before);
            onUndo?.();
          },
        },
      });
    }

    /** A write that needs no toast (Lu); `silent` for the app's own automatic reads. */
    function quietly<T>(write: DevWrite<T>, silent = false): void {
      update(write.apply);
      send(write, newIdempotencyKey(), { retry: !silent, silent });
    }

    /** A host action after its dialog: no undo, a toast for the success, the error otherwise. */
    async function host<T>(success: string, call: () => Promise<T>, settle?: (data: DevActivity, answer: T) => DevActivity) {
      try {
        const answer = await call();
        if (settle) update((data) => settle(data, answer));
        toast.show({ text: success });
        refreshAfterWrite();
        return answer;
      } catch (error) {
        failed(error);
        return null;
      }
    }

    function open(url: string | null | undefined): void {
      const safe = safeUrl(url);
      if (safe) window.open(safe, '_blank', 'noopener,noreferrer');
    }

    async function copy(text: string, message: string): Promise<void> {
      const done = await copyText(text);
      toast.show({ text: done ? message : devCopy.toast.copyFailed });
    }

    return { undoable, quietly, host, failed, open, copy, update };
  }, [failed, queryClient, refreshAfterWrite, send, toast, update]);
}

export type DevActions = ReturnType<typeof useDevActions>;
