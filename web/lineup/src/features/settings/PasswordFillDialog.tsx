/**
 * "Fill from my passwords" (docs/browser.md, "Filling a login"): two plain fields inside a form,
 * so the browser's own password manager or an extension (1Password, Bitwarden…) can offer a
 * login, and the site the remote page is on, shown before anything is sent. The values go once
 * to the hub with the origin the user saw; the server types them only while the page is still
 * there. They live in this component's state only, are never logged nor stored, and are cleared
 * as soon as the request is sent, whatever it answers.
 */

import { useId, useState, type FormEvent } from 'react';
import { hub } from '../../api/hub';
import { isHubError } from '../../api/errors';
import { fillLogin, vaultFill, type Filled, type LoginField, type VaultName } from '../../api/services';
import { commonCopy } from '../../shared/copy';
import { Dialog, FieldProblem } from '../../design/Dialog';
import { featuresCopy as copy } from './copy';

const VAULT_NAMES: Record<VaultName, string> = { bitwarden: 'Bitwarden', onepassword: '1Password' };

export function fillErrorText(error: unknown): string {
  const code = isHubError(error) ? String(error.body?.code ?? error.code) : '';
  switch (code) {
    case 'origin_changed':
      return copy.fill.originChanged;
    case 'in_frame':
      return copy.fill.inFrame;
    case 'insecure':
      return copy.fill.insecure;
    case 'passkey_required':
    case 'no_passkey':
    case 'untrusted_pairing':
      return copy.fill.untrusted;
    case 'no_field':
      return copy.fill.tapField;
    case 'no_login':
      return copy.fill.noLogin;
    case 'several_logins':
      return copy.fill.severalLogins;
    default:
      return copy.fill.failed;
  }
}

export function PasswordFillDialog({
  field,
  fromChat = false,
  onClose,
  onFilled,
}: {
  /** What the server said when the dialog opened: its origin is the one sent, whatever comes later. */
  field: LoginField & { origin: string };
  /** Opened from the chat's fill link: the email and password steps, then the form sent. */
  fromChat?: boolean;
  onClose: () => void;
  onFilled: (answer: Filled, passwordSent: boolean) => void;
}) {
  // Captured once: a page that moves on is refused by the server, never followed here.
  const [origin] = useState(field.origin);
  const site = field.site ?? new URL(origin).hostname;
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const [working, setWorking] = useState(false);
  const formId = useId();
  const usernameId = useId();
  const passwordId = useId();

  const clear = () => {
    setUsername('');
    setPassword('');
  };

  const close = () => {
    clear();
    onClose();
  };

  const run = async (send: () => Promise<Filled>, passwordSent: boolean) => {
    setWorking(true);
    setProblem(null);
    try {
      onFilled(await send(), passwordSent);
    } catch (error) {
      setProblem(fillErrorText(error));
    } finally {
      setWorking(false);
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (working) return;
    if (!username && !password) {
      setProblem(copy.fill.empty);
      return;
    }
    const values = { username, password };
    clear();
    void run(
      () => fillLogin(hub, origin, values.username || undefined, values.password || undefined, fromChat),
      Boolean(values.password),
    );
  };

  return (
    <Dialog
      title={copy.fill.title}
      onClose={close}
      footer={
        <>
          <button type="button" className="button" onClick={close}>
            {commonCopy.cancel}
          </button>
          <button type="submit" form={formId} className="button button--primary" disabled={working}>
            {working ? copy.fill.sending : copy.fill.send}
          </button>
        </>
      }
    >
      <p className="t-headline password-fill__site" data-testid="fill-site">
        {copy.fill.signingIn(site)}
      </p>
      <p className="t-footnote t-secondary">{copy.fill.address(origin)}</p>
      <form id={formId} className="repos-form" onSubmit={submit} noValidate>
        <div className="field">
          <label className="field__label" htmlFor={usernameId}>
            {copy.fill.username}
          </label>
          <input
            id={usernameId}
            name="username"
            className="field__input"
            type="text"
            autoComplete="username"
            autoCapitalize="off"
            autoCorrect="off"
            spellCheck={false}
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            data-autofocus
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor={passwordId}>
            {copy.fill.password}
          </label>
          <input
            id={passwordId}
            name="password"
            className="field__input"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </div>
        <FieldProblem text={problem} />
      </form>
      <p className="t-footnote t-secondary">{copy.fill.footnote}</p>
      {fromChat ? <p className="t-footnote t-secondary">{copy.fill.chatFootnote}</p> : null}
      {field.vaults.map((vault) => (
        <button key={vault} type="button" className="button button--plain" disabled={working} onClick={() => void run(() => vaultFill(hub, origin, fromChat), true)}>
          {copy.fill.vault(VAULT_NAMES[vault])}
        </button>
      ))}
    </Dialog>
  );
}
