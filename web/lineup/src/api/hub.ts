/**
 * The app's one `HubClient`, bound to the stored device token. A `401` on an authenticated
 * call is reported to whoever registered with `onUnauthorized` (the session provider).
 */

import { currentStepUp } from '../auth/passkey';
import { tokenStore } from '../auth/tokenStore';
import { language } from '../shared/i18n';
import { HubClient } from './client';
import { STEP_UP_HEADER } from './location';
import type { HubError } from './errors';

type UnauthorizedListener = (error: HubError) => void;
const unauthorizedListeners = new Set<UnauthorizedListener>();

export const hub = new HubClient({
  getToken: () => tokenStore.token(),
  // A live passkey check also lets the chat say where the user is or was (§2.7). The app's
  // language, not the browser's: the hub's error messages come in it (§1).
  getHeaders: (): Record<string, string> => {
    const stepUp = currentStepUp();
    return { 'Accept-Language': language(), ...(stepUp ? { [STEP_UP_HEADER]: stepUp } : {}) };
  },
  onUnauthorized: (error) => {
    for (const listener of unauthorizedListeners) listener(error);
  },
});

export function onUnauthorized(listener: UnauthorizedListener): () => void {
  unauthorizedListeners.add(listener);
  return () => unauthorizedListeners.delete(listener);
}
