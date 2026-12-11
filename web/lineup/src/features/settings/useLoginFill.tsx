/**
 * Starting a fill (docs/browser.md, "Logins from your phone's passwords"): asks the hub which
 * login field the remote page has, then opens the dialog on that page's site, or says why it
 * cannot. Réglages › Fonctionnalités starts it for the page the user sees; the chat's fill link
 * (`hub://fill`) for the tab the assistant asked the login on (`fromChat`).
 */

import { useState, type ReactNode } from 'react';
import { hub } from '../../api/hub';
import { isHubError } from '../../api/errors';
import { unlockWithPasskey } from '../../auth/passkey';
import { loginField, type Filled, type LoginField } from '../../api/services';
import { useToast } from '../../shared/toast';
import { PasswordFillDialog } from './PasswordFillDialog';
import { featuresCopy as copy } from './copy';

export function useLoginFill({
  fromChat = false,
  onFilled,
  onWaitingCode,
}: {
  fromChat?: boolean;
  /** The user cancelled on the code step: the site is waiting for a code. */
  onWaitingCode?: (site: string) => void;
  /** What the hub answered, the site, and whether a password was sent with it. */
  onFilled?: (answer: Filled, site: string, passwordSent: boolean) => void;
} = {}): { start: () => Promise<void>; hidden: boolean; dialog: ReactNode } {
  const toast = useToast();
  const [hidden, setHidden] = useState(false);
  const [field, setField] = useState<(LoginField & { origin: string }) | null>(null);

  const start = async (unlocked = false): Promise<void> => {
    try {
      const found = await loginField(hub, fromChat);
      if (found.in_frame) toast.show({ text: copy.fill.inFrame });
      else if ((found.field || found.code) && found.origin) setField({ ...found, origin: found.origin });
      else toast.show({ text: copy.fill.tapField });
    } catch (error) {
      if (isHubError(error, 'not_found')) {
        setHidden(true);
        if (fromChat) toast.show({ text: copy.browserFailed });
      } else if (isHubError(error, 'passkey_required') && !unlocked) {
        // Logins, like past positions, need this browser's passkey check of the last minutes.
        try {
          await unlockWithPasskey(hub);
        } catch {
          toast.show({ text: copy.fill.untrusted });
          return;
        }
        await start(true);
      } else if (
        isHubError(error, 'passkey_required') ||
        isHubError(error, 'no_passkey') ||
        isHubError(error, 'untrusted_pairing')
      ) {
        toast.show({ text: copy.fill.untrusted });
      } else toast.show({ text: copy.browserFailed });
    }
  };

  const dialog = field ? (
    <PasswordFillDialog
      field={field}
      fromChat={fromChat}
      onClose={() => setField(null)}
      onWaitingCode={onWaitingCode}
      onFilled={(answer, passwordSent) => {
        const site = field.site ?? new URL(field.origin).hostname;
        setField(null);
        toast.show({ text: copy.fill.filled });
        onFilled?.(answer, site, passwordSent);
      }}
    />
  ) : null;

  return { start: () => start(), hidden, dialog };
}
