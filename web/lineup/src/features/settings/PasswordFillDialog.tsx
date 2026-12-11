/**
 * "Fill from my passwords" (docs/browser.md, "Filling a login"): two plain fields inside a form,
 * so the browser's own password manager or an extension (1Password, Bitwarden…) can offer a
 * login, and the site the remote page is on, shown before anything is sent. The values go once
 * to the hub with the origin the user saw; the server types them only while the page is still
 * there. They live in this component's state only, are never logged nor stored, and are cleared
 * as soon as the request is sent, whatever it answers.
 */

import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { hub } from '../../api/hub';
import { isHubError } from '../../api/errors';
import { fillCode, fillLogin, loginField, vaultFill, type Filled, type LoginField, type VaultName } from '../../api/services';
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

/** How long the dialog looks for a code field after a fill, and after a code was sent. */
export const codeTiming = { pollMs: 1000, polls: 8, afterSendMs: 3000 };

const pause = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

type Step = 'login' | 'checking' | 'code';
interface Target {
  site: string;
  origin: string;
}

const targetOf = (found: { site: string | null; origin: string }): Target => ({
  origin: found.origin,
  site: found.site ?? new URL(found.origin).hostname,
});

export function PasswordFillDialog({
  field,
  fromChat = false,
  onClose,
  onFilled,
  onWaitingCode,
}: {
  /** What the server said when the dialog opened: its origin is the one sent, whatever comes later. */
  field: LoginField & { origin: string };
  /** Opened from the chat's fill link: the email and password steps, then the form sent. */
  fromChat?: boolean;
  onClose: () => void;
  onFilled: (answer: Filled, passwordSent: boolean) => void;
  /** Cancelled on the code step, from the chat: the site is waiting for a code. */
  onWaitingCode?: (site: string) => void;
}) {
  // Captured once: a page that moves on is refused by the server, never followed here.
  const [origin] = useState(field.origin);
  const site = field.site ?? new URL(origin).hostname;
  const [step, setStep] = useState<Step>(field.code ? 'code' : 'login');
  // The page the code is for: the one the last answer showed, not the one the sheet opened on.
  const [target, setTarget] = useState<Target>(() => targetOf(field));
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const [working, setWorking] = useState(false);
  const alive = useRef(true);
  /** The fill being checked for a code step: cancelling the check does not undo it. */
  const checked = useRef<{ answer: Filled; passwordSent: boolean } | null>(null);
  const formId = useId();
  const usernameId = useId();
  const passwordId = useId();
  const codeId = useId();

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const clear = () => {
    setUsername('');
    setPassword('');
    setCode('');
  };

  const close = () => {
    alive.current = false;
    clear();
    if (step === 'checking' && checked.current) {
      onFilled(checked.current.answer, checked.current.passwordSent);
      return;
    }
    if (step === 'code' && fromChat) onWaitingCode?.(target.site);
    onClose();
  };

  const codeShowing = async (): Promise<LoginField | null> => {
    try {
      const found = await loginField(hub, fromChat, true);
      return found.code && found.origin ? found : null;
    } catch {
      return null;
    }
  };

  /** After the password went in from the chat: the site may ask a code on the next screen. */
  const watchForCode = async (answer: Filled, passwordSent: boolean) => {
    checked.current = { answer, passwordSent };
    setStep('checking');
    for (let i = 0; i < codeTiming.polls; i += 1) {
      await pause(codeTiming.pollMs);
      if (!alive.current) return;
      const found = await codeShowing();
      if (!alive.current) return;
      if (found?.origin) {
        setTarget(targetOf({ site: found.site, origin: found.origin }));
        setStep('code');
        return;
      }
    }
    onFilled(answer, passwordSent);
  };

  const run = async (send: () => Promise<Filled>, passwordSent: boolean) => {
    setWorking(true);
    setProblem(null);
    try {
      const answer = await send();
      if (fromChat && answer.filled.includes('password') && answer.code_step === true) {
        setWorking(false);
        await watchForCode(answer, passwordSent);
      } else onFilled(answer, passwordSent);
    } catch (error) {
      setProblem(fillErrorText(error));
    } finally {
      setWorking(false);
    }
  };

  const sendCode = (event: FormEvent) => {
    event.preventDefault();
    if (working) return;
    if (!code.trim()) {
      setProblem(copy.fill.empty);
      return;
    }
    const value = code;
    setCode('');
    void (async () => {
      setWorking(true);
      setProblem(null);
      try {
        const answer = await fillCode(hub, target.origin, value, fromChat);
        await pause(codeTiming.afterSendMs);
        if (!alive.current) return;
        if (await codeShowing()) setProblem(copy.fill.codeStill);
        else onFilled(answer, false);
      } catch (error) {
        setProblem(isHubError(error) && String(error.body?.code ?? error.code) === 'no_field' ? copy.fill.codeMissing : fillErrorText(error));
      } finally {
        setWorking(false);
      }
    })();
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

  if (step === 'checking') {
    return (
      <Dialog
        title={copy.fill.title}
        onClose={close}
        footer={
          <button type="button" className="button" onClick={close}>
            {commonCopy.cancel}
          </button>
        }
      >
        <p className="t-footnote t-secondary" role="status" data-testid="fill-checking">
          {copy.fill.checking}
        </p>
      </Dialog>
    );
  }

  if (step === 'code') {
    return (
      <Dialog
        title={copy.fill.codeTitle}
        onClose={close}
        footer={
          <>
            <button type="button" className="button" onClick={close}>
              {commonCopy.cancel}
            </button>
            <button type="submit" form={formId} className="button button--primary" disabled={working}>
              {working ? copy.fill.sending : copy.fill.codeSend}
            </button>
          </>
        }
      >
        <p className="t-headline password-fill__site" data-testid="fill-site">
          {copy.fill.signingIn(target.site)}
        </p>
        <p className="t-footnote t-secondary">{copy.fill.address(target.origin)}</p>
        <form id={formId} className="repos-form" onSubmit={sendCode} noValidate>
          <div className="field">
            <label className="field__label" htmlFor={codeId}>
              {copy.fill.codeLabel}
            </label>
            <input
              id={codeId}
              name="code"
              className="field__input"
              type="text"
              autoComplete="one-time-code"
              inputMode="numeric"
              autoCapitalize="off"
              autoCorrect="off"
              spellCheck={false}
              value={code}
              onChange={(event) => setCode(event.target.value)}
              data-autofocus
            />
          </div>
          <FieldProblem text={problem} />
        </form>
        <p className="t-footnote t-secondary">{copy.fill.codeHelp}</p>
      </Dialog>
    );
  }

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
