/**
 * First run (DESIGN §9.1, adapted to a browser): the code from the assistant in the chat or from
 * another device's Réglages › Appareils, the name of this device, then `POST /devices/pair`.
 * A `hub://pair` link, or its web twin `/lineup/pair?host=…&code=…`, fills the code in; the
 * person still confirms, as on the native apps, and the code leaves the address bar at once.
 * Paired, the browser is offered its passkey (`PasskeyEnrollment`, §2.7): the one moment it
 * can make the lock of « Mes positions ».
 */

import { useEffect, useId, useState, type FormEvent } from 'react';
import { Navigate, useLocation, useNavigate, useSearchParams } from 'react-router';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { getPasskeyStatus } from '../../api/passkeys';
import { paths } from '../../app/links';
import { passkeysSupported } from '../../auth/passkey';
import { useSession } from '../../auth/session';
import { Banner } from '../../design/components';
import { commonCopy } from '../../shared/copy';
import { PasskeyEnrollment } from '../passkeys/PasskeyEnrollment';
import { offerFollowedRepos } from '../repos/entry';
import { pairingCopy as copy } from './copy';
import { defaultMachine, detectPlatform, parsePairingInput } from './pairingInput';
import './pairing.css';

const MACHINES = ['windows', 'mac'] as const;

function reasonText(reason: string): string | null {
  switch (reason) {
    case 'revoked':
      return copy.revoked;
    case 'signed_out':
      return copy.signedOut;
    case 'signed_out_offline':
      return copy.signedOutOffline;
    default:
      return null;
  }
}

export function PairingScreen() {
  const { session, reason, pair } = useSession();
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const from = (location.state as { from?: unknown } | null)?.from;
  const next = typeof from === 'string' && from.startsWith('/') && !from.startsWith('/pair') ? from : paths.today();
  const platform = detectPlatform(navigator);
  const [input, setInput] = useState(() => params.get('code') ?? '');
  const [linkHost] = useState(() => params.get('host'));
  const [name, setName] = useState<string>(copy.defaultName);
  const [machine, setMachine] = useState<string>(defaultMachine(platform) ?? '');
  const [error, setError] = useState<{ text: string; field?: 'code' | 'name' } | null>(null);
  const [working, setWorking] = useState(false);
  const [passkeyStep, setPasskeyStep] = useState(false);
  const ids = { code: useId(), name: useId(), machine: useId(), error: useId() };

  useEffect(() => {
    if (params.has('code') || params.has('host')) navigate(paths.pair(), { replace: true, state: location.state });
  }, [params, navigate, location.state]);

  if (passkeyStep) {
    return (
      <main className="pairing">
        <div className="pairing__card">
          <PasskeyEnrollment onDone={() => navigate(next, { replace: true })} />
        </div>
      </main>
    );
  }
  if (session && !working) return <Navigate to={next} replace />;

  const host = window.location.host;
  const notice = reasonText(reason);

  /** Right after pairing, the one moment this browser may make its passkey (§2.7). */
  const offersPasskey = async (): Promise<boolean> => {
    if (!passkeysSupported()) return false;
    try {
      const status = await getPasskeyStatus(hub);
      return status.available && status.enroll_until !== null;
    } catch {
      return false;
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    const parsed = parsePairingInput(input);
    if ('error' in parsed) {
      setError({ text: copy.errorInvalidCode, field: 'code' });
      return;
    }
    const otherHost = parsed.host ?? linkHost;
    if (otherHost && otherHost.toLowerCase() !== host.toLowerCase()) {
      setError({ text: copy.errorOtherHost(otherHost), field: 'code' });
      return;
    }
    const trimmed = name.trim();
    if (!trimmed) {
      setError({ text: copy.errorNameRequired, field: 'name' });
      return;
    }
    setWorking(true);
    try {
      await pair({
        code: parsed.code,
        name: trimmed,
        platform,
        machine: machine || null,
        app_version: `web ${__APP_VERSION__}`,
        client: 'web',
      });
      offerFollowedRepos();
      if (await offersPasskey()) setPasskeyStep(true);
      else navigate(next, { replace: true });
    } catch (caught) {
      setWorking(false);
      if (isHubError(caught, 'not_found')) setError({ text: copy.errorExpired, field: 'code' });
      else if (isHubError(caught, 'rate_limited')) setError({ text: commonCopy.error.rateLimited });
      else if (isHubError(caught, 'invalid'))
        setError({ text: caught.detail, field: caught.field === 'name' ? 'name' : 'code' });
      else setError({ text: copy.errorUnreachable });
    }
  };

  return (
    <main className="pairing">
      <div className="pairing__card">
        <img className="pairing__icon" src={`${import.meta.env.BASE_URL}icons/icon-192.png`} alt="" width={72} height={72} />
        <h1 className="t-large-title">{copy.title}</h1>
        <p className="pairing__tagline t-secondary">{copy.tagline}</p>
        {notice ? (
          <Banner tone={reason === 'revoked' ? 'red' : 'neutral'} icon={reason === 'revoked' ? 'warning' : undefined}>
            {notice}
          </Banner>
        ) : null}
        <p className="pairing__help">{copy.help}</p>
        <form className="pairing__form" onSubmit={submit} noValidate>
          <div className="field">
            <label className="field__label" htmlFor={ids.code}>
              {copy.codeLabel}
            </label>
            <input
              id={ids.code}
              className="field__input pairing__code"
              value={input}
              onChange={(event) => setInput(event.target.value)}
              placeholder={copy.codePlaceholder}
              autoComplete="one-time-code"
              autoCapitalize="characters"
              spellCheck={false}
              autoFocus
              aria-invalid={error?.field === 'code'}
              aria-describedby={error?.field === 'code' ? ids.error : undefined}
            />
          </div>
          <div className="field">
            <label className="field__label" htmlFor={ids.name}>
              {copy.nameLabel}
            </label>
            <input
              id={ids.name}
              className="field__input"
              value={name}
              maxLength={60}
              onChange={(event) => setName(event.target.value)}
              aria-invalid={error?.field === 'name'}
              aria-describedby={error?.field === 'name' ? `${ids.error} ${ids.name}-help` : `${ids.name}-help`}
            />
            <span className="field__help" id={`${ids.name}-help`}>
              {copy.nameHelp}
            </span>
          </div>
          <div className="field">
            <label className="field__label" htmlFor={ids.machine}>
              {copy.machineLabel}
            </label>
            <select
              aria-describedby={`${ids.machine}-help`}
              id={ids.machine}
              className="field__input"
              value={machine}
              onChange={(event) => setMachine(event.target.value)}
            >
              {MACHINES.map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
              <option value="">{copy.machineNone}</option>
            </select>
            <span className="field__help" id={`${ids.machine}-help`}>
              {copy.machineHelp}
            </span>
          </div>
          {error ? (
            <p className="field__error" id={ids.error} role="alert">
              {error.text}
            </p>
          ) : null}
          <p className="pairing__warning">
            {copy.warning}
            <br />
            <span className="t-mono">{copy.server(host)}</span>
          </p>
          <button type="submit" className="button button--primary pairing__submit" disabled={working}>
            {working ? copy.working : copy.action}
          </button>
          <p className="field__help">{copy.storage}</p>
        </form>
      </div>
    </main>
  );
}
