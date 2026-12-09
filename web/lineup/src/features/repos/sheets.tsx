/**
 * The sheets of Followed repositories: adding an account, the device sign-in with its code,
 * and replacing a token. A token lives in its field only until it is sent: the field is
 * emptied the moment the form is submitted, whatever the answer.
 */

import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import {
  addAccount,
  isProviderKind,
  pollDevice,
  startDevice,
  updateAccount,
  type Account,
  type AccountAuth,
  type Device,
  type NewAccount,
  type Provider,
} from '../../api/repos';
import { Dialog, FieldProblem } from '../../design/Dialog';
import { commonCopy } from '../../shared/copy';
import { useToast } from '../../shared/toast';
import { reposCopy as copy } from './copy';
import { codeOf, deviceFlowFor, hostOf, httpsUrl, isCustomHost, reposErrorText } from './model';

type Problem = { text: string; field?: 'host' | 'port' | 'localNetwork' | 'org' | 'token' } | null;

/** The server's own words when it gave some: for these refusals they name what to change. */
function detailOr(error: unknown, fallback: string): string {
  return (isHubError(error) && error.detail.trim()) || fallback;
}

function problemOf(error: unknown): Problem {
  const code = codeOf(error);
  if (code === 'host_not_allowed') {
    return isHubError(error) && error.field === 'local_network'
      ? { text: detailOr(error, copy.add.errors.localNetworkNotAllowed), field: 'localNetwork' }
      : { text: detailOr(error, copy.add.errors.hostNotAllowed), field: 'host' };
  }
  if (isHubError(error, 'invalid')) {
    if (error.field === 'port') return { text: detailOr(error, copy.add.errors.port), field: 'port' };
    if (error.field === 'token') return { text: copy.add.errors.token, field: 'token' };
    if (error.field === 'host') return { text: copy.add.errors.host, field: 'host' };
    if (error.field === 'org') return { text: copy.add.errors.org, field: 'org' };
  }
  if (code === 'upstream') return { text: copy.add.errors.upstream };
  return { text: reposErrorText(error) };
}

/** `null` for an empty field (443), `undefined` for one that is not a port. */
function parsePort(raw: string): number | null | undefined {
  const typed = raw.trim();
  if (!typed) return null;
  if (!/^\d+$/.test(typed)) return undefined;
  const port = Number(typed);
  return port >= 1 && port <= 65535 ? port : undefined;
}

function methodsFor(provider: Provider | undefined, host: string): AccountAuth[] {
  if (!provider) return [];
  const defaultHost = !host.trim() || host.trim().toLowerCase() === provider.default_host;
  return [
    ...(deviceFlowFor(provider, host) ? (['device'] as const) : []),
    'token' as const,
    ...(provider.via_computers ? (['computers'] as const) : []),
    ...(provider.server_token && defaultHost ? (['server'] as const) : []),
  ];
}

function TokenField({
  value,
  onChange,
  provider,
  showCreate,
  problem,
}: {
  value: string;
  onChange: (value: string) => void;
  provider: Provider | undefined;
  showCreate: boolean;
  problem: Problem;
}) {
  const id = useId();
  const helpId = useId();
  const create = showCreate ? httpsUrl(provider?.token_url) : null;
  return (
    <div className="field">
      <label className="field__label" htmlFor={id}>
        {copy.add.tokenLabel}
      </label>
      <input
        id={id}
        className="field__input t-mono"
        type="password"
        name="token"
        value={value}
        autoComplete="off"
        autoCapitalize="off"
        spellCheck={false}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={problem?.field === 'token'}
        aria-describedby={helpId}
      />
      <span className="field__help" id={helpId}>
        {provider?.token_read ? `${copy.add.tokenNeeds(provider.token_read)} ` : null}
        {copy.add.tokenNote}{' '}
        {create ? (
          <a href={create} target="_blank" rel="noreferrer noopener" className="repos-link">
            {copy.add.tokenCreate}
          </a>
        ) : null}
      </span>
      {problem?.field === 'token' ? <FieldProblem text={problem.text} /> : null}
    </div>
  );
}

export function AddAccountSheet({
  providers,
  initialProvider,
  onClose,
  onAdded,
}: {
  providers: Provider[];
  /** From a `hub://repos/add?provider=` link; one this app does not know is ignored. */
  initialProvider?: string | null;
  onClose: () => void;
  onAdded: (account: Account, device: Device | undefined) => void;
}) {
  const known = providers.filter((provider) => isProviderKind(provider.kind));
  const [kind, setKind] = useState(
    known.find((p) => p.kind === initialProvider)?.kind ?? known[0]?.kind ?? 'github',
  );
  const provider = known.find((p) => p.kind === kind);
  const [host, setHost] = useState('');
  const [port, setPort] = useState('');
  const [localNetwork, setLocalNetwork] = useState(false);
  const [org, setOrg] = useState('');
  const custom = isCustomHost(provider, host);
  const methods = methodsFor(provider, host);
  const [chosen, setChosen] = useState<AccountAuth | null>(null);
  const method = chosen && methods.includes(chosen) ? chosen : (methods[0] ?? 'token');
  const [token, setToken] = useState('');
  const [everything, setEverything] = useState(false);
  const [problem, setProblem] = useState<Problem>(null);
  const [working, setWorking] = useState(false);
  const ids = {
    host: useId(),
    hostHelp: useId(),
    port: useId(),
    portHelp: useId(),
    localNetwork: useId(),
    org: useId(),
    orgHelp: useId(),
    everything: useId(),
  };
  const groupName = useId();

  const pick = (next: string) => {
    setKind(next);
    setHost('');
    setPort('');
    setLocalNetwork(false);
    setOrg('');
    setChosen(null);
    setProblem(null);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!provider || working) return;
    setProblem(null);
    if (provider.needs_org && !org.trim()) {
      setProblem({ text: copy.add.errors.org, field: 'org' });
      return;
    }
    const chosenPort = custom ? parsePort(port) : null;
    if (chosenPort === undefined) {
      setProblem({ text: copy.add.errors.port, field: 'port' });
      return;
    }
    const sent = token.trim();
    setToken('');
    if (method === 'token' && !sent) {
      setProblem({ text: copy.add.errors.tokenMissing, field: 'token' });
      return;
    }
    const body: NewAccount = { provider: provider.kind, auth: method, everything };
    if (!provider.needs_org && host.trim()) body.host = host.trim();
    if (chosenPort !== null) body.port = chosenPort;
    if (custom && localNetwork) body.local_network = true;
    if (provider.needs_org) body.org = org.trim();
    if (method === 'token') body.token = sent;
    setWorking(true);
    try {
      const answer = await addAccount(hub, body);
      onAdded(answer.account, answer.device);
    } catch (error) {
      setWorking(false);
      if (codeOf(error) === 'no_oauth_app') setChosen('token');
      setProblem(problemOf(error));
    }
  };

  const showsHost = provider && !provider.needs_org && provider.kind !== 'ado';
  const methodLabel = (auth: AccountAuth) =>
    auth === 'device'
      ? copy.add.device(provider?.label ?? '')
      : auth === 'token'
        ? copy.add.token
        : auth === 'computers'
          ? copy.add.computers
          : copy.add.server;
  const methodHelp = (auth: AccountAuth) =>
    auth === 'device' ? copy.add.deviceHelp : auth === 'token' ? copy.add.tokenHelp : auth === 'computers' ? copy.add.computersHelp : copy.add.serverHelp;

  return (
    <Dialog
      title={copy.add.title}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="button" onClick={onClose}>
            {commonCopy.cancel}
          </button>
          <button type="submit" form="repos-add" className="button button--primary" disabled={working || !provider}>
            {working ? copy.add.working : copy.add.submit}
          </button>
        </>
      }
    >
      <form id="repos-add" className="repos-form" onSubmit={submit} noValidate>
        <div className="field">
          <span className="field__label" id={`${groupName}-platform`}>
            {copy.add.platform}
          </span>
          <div className="segmented repos-platforms" role="radiogroup" aria-labelledby={`${groupName}-platform`}>
            {known.map((p) => (
              <button
                key={p.kind}
                type="button"
                role="radio"
                aria-checked={p.kind === kind}
                className={`segmented__item${p.kind === kind ? ' is-checked' : ''}`}
                onClick={() => pick(p.kind)}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>
        {showsHost ? (
          <div className="field">
            <label className="field__label" htmlFor={ids.host}>
              {copy.add.host}
            </label>
            <input
              id={ids.host}
              className="field__input"
              value={host}
              placeholder={provider.default_host}
              inputMode="url"
              autoCapitalize="off"
              spellCheck={false}
              onChange={(event) => setHost(event.target.value)}
              aria-invalid={problem?.field === 'host'}
              aria-describedby={ids.hostHelp}
            />
            <span className="field__help" id={ids.hostHelp}>
              {copy.add.hostHelp(provider.default_host)}
            </span>
            {problem?.field === 'host' ? <FieldProblem text={problem.text} /> : null}
          </div>
        ) : null}
        {showsHost && custom ? (
          <>
            <div className="field">
              <label className="field__label" htmlFor={ids.port}>
                {copy.add.port}
              </label>
              <input
                id={ids.port}
                className="field__input repos-port"
                type="number"
                min={1}
                max={65535}
                inputMode="numeric"
                value={port}
                placeholder="443"
                onChange={(event) => setPort(event.target.value)}
                aria-invalid={problem?.field === 'port'}
                aria-describedby={ids.portHelp}
              />
              <span className="field__help" id={ids.portHelp}>
                {copy.add.portHelp}
              </span>
              {problem?.field === 'port' ? <FieldProblem text={problem.text} /> : null}
            </div>
            <div className="field">
              <label className="repos-method" htmlFor={ids.localNetwork}>
                <input
                  id={ids.localNetwork}
                  type="checkbox"
                  checked={localNetwork}
                  onChange={(event) => setLocalNetwork(event.target.checked)}
                  aria-invalid={problem?.field === 'localNetwork'}
                />
                <span className="repos-method__text">
                  <span>{copy.add.localNetwork}</span>
                  <span className="t-footnote t-secondary">{copy.add.localNetworkHelp}</span>
                </span>
              </label>
              {problem?.field === 'localNetwork' ? <FieldProblem text={problem.text} /> : null}
            </div>
          </>
        ) : null}
        {provider?.needs_org ? (
          <div className="field">
            <label className="field__label" htmlFor={ids.org}>
              {copy.add.org}
            </label>
            <input
              id={ids.org}
              className="field__input"
              value={org}
              autoCapitalize="off"
              spellCheck={false}
              onChange={(event) => setOrg(event.target.value)}
              aria-invalid={problem?.field === 'org'}
              aria-describedby={ids.orgHelp}
            />
            <span className="field__help" id={ids.orgHelp}>
              {copy.add.orgHelp}
            </span>
            {problem?.field === 'org' ? <FieldProblem text={problem.text} /> : null}
          </div>
        ) : null}
        <fieldset className="field repos-methods">
          <legend className="field__label">{copy.add.method}</legend>
          {methods.map((auth) => (
            <label key={auth} className="repos-method">
              <input type="radio" name={groupName} value={auth} checked={method === auth} onChange={() => setChosen(auth)} />
              <span className="repos-method__text">
                <span>{methodLabel(auth)}</span>
                <span className="t-footnote t-secondary">{methodHelp(auth)}</span>
              </span>
            </label>
          ))}
        </fieldset>
        {method === 'token' ? (
          <TokenField value={token} onChange={setToken} provider={provider} showCreate={!host.trim()} problem={problem} />
        ) : null}
        <label className="repos-method" htmlFor={ids.everything}>
          <input id={ids.everything} type="checkbox" role="switch" checked={everything} onChange={(event) => setEverything(event.target.checked)} />
          <span className="repos-method__text">
            <span>{copy.add.everything}</span>
            <span className="t-footnote t-secondary">{copy.add.everythingHelp}</span>
          </span>
        </label>
        {problem && !problem.field ? <FieldProblem text={problem.text} /> : null}
      </form>
    </Dialog>
  );
}

type Phase = 'waiting' | 'expired' | 'denied' | 'none';

/**
 * The device sign-in: the code to type on the provider's page, and a look at the sign-in every
 * `interval` seconds until it is done, refused or expired. Closing the sheet stops asking.
 */
export function DeviceSheet({
  account,
  device: first,
  write,
  onClose,
  onDone,
}: {
  account: Account;
  device: Device;
  /** The sign-in asks the write scopes too (allowing actions). */
  write?: boolean;
  onClose: () => void;
  onDone: (account: Account) => void;
}) {
  const toast = useToast();
  const [device, setDevice] = useState(first);
  const [phase, setPhase] = useState<Phase>('waiting');
  const [restarting, setRestarting] = useState(false);
  const statusId = useId();
  const done = useRef(onDone);
  done.current = onDone;

  useEffect(() => {
    if (phase !== 'waiting') return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const deadline = Date.now() + Math.max(device.expires_in, 1) * 1000;
    const every = Math.max(device.interval, 1) * 1000;
    const look = async () => {
      if (stopped) return;
      if (Date.now() >= deadline) {
        setPhase('expired');
        return;
      }
      try {
        const answer = await pollDevice(hub, account.id);
        if (stopped) return;
        if (answer.state === 'done') {
          done.current(answer.account);
          return;
        }
        const state = answer.state;
        if (state === 'expired' || state === 'denied' || state === 'none') {
          setPhase(state as Phase);
          return;
        }
      } catch (error) {
        if (stopped) return;
        if (isHubError(error, 'not_found')) {
          setPhase('none');
          return;
        }
      }
      timer = setTimeout(() => void look(), every);
    };
    timer = setTimeout(() => void look(), every);
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
    };
  }, [phase, device, account.id]);

  const again = async () => {
    setRestarting(true);
    try {
      const answer = await startDevice(hub, account.id, write);
      setDevice(answer.device);
      setPhase('waiting');
    } catch (error) {
      toast.show({ text: reposErrorText(error) });
    } finally {
      setRestarting(false);
    }
  };

  const copyCode = async () => {
    try {
      await navigator.clipboard.writeText(device.user_code);
      toast.show({ text: copy.device.copied });
    } catch {
      // Nothing to copy into: the code stays on screen to type by hand.
    }
  };

  const page = httpsUrl(device.verification_uri_complete) ?? httpsUrl(device.verification_uri);
  const message = phase === 'expired' ? copy.device.expired : phase === 'denied' ? copy.device.denied : phase === 'none' ? copy.device.none : null;

  return (
    <Dialog
      title={copy.device.title(account.label)}
      onClose={onClose}
      describedBy={statusId}
      footer={
        <>
          <button type="button" className="button" onClick={onClose}>
            {copy.device.later}
          </button>
          {phase !== 'waiting' ? (
            <button type="button" className="button button--primary" onClick={() => void again()} disabled={restarting}>
              {copy.device.again}
            </button>
          ) : null}
        </>
      }
    >
      <div className="repos-device">
        <p className="t-subheadline">{copy.device.step}</p>
        <div className="repos-device__code">
          <span className="visually-hidden">{copy.device.codeLabel}</span>
          <code className="repos-code t-mono" data-testid="device-code">
            {device.user_code}
          </code>
          <button type="button" className="button" onClick={() => void copyCode()}>
            {copy.device.copy}
          </button>
        </div>
        {page ? (
          <a className="button button--primary repos-device__open" href={page} target="_blank" rel="noreferrer noopener">
            {copy.device.open(hostOf(httpsUrl(device.verification_uri) ?? page))}
          </a>
        ) : null}
        <p className={`t-footnote ${message ? 'repos-device__problem' : 't-secondary'}`} id={statusId} role="status">
          {message ?? copy.device.waiting}
        </p>
      </div>
    </Dialog>
  );
}

export function TokenSheet({
  account,
  provider,
  onClose,
  onSaved,
}: {
  account: Account;
  provider: Provider | undefined;
  onClose: () => void;
  onSaved: (account: Account) => void;
}) {
  const [token, setToken] = useState('');
  const [problem, setProblem] = useState<Problem>(null);
  const [working, setWorking] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (working) return;
    const sent = token.trim();
    setToken('');
    setProblem(null);
    if (!sent) {
      setProblem({ text: copy.add.errors.tokenMissing, field: 'token' });
      return;
    }
    setWorking(true);
    try {
      const answer = await updateAccount(hub, account.id, { token: sent });
      onSaved(answer.account);
    } catch (error) {
      setWorking(false);
      setProblem(problemOf(error));
    }
  };

  return (
    <Dialog
      title={copy.tokenSheet.title(account.label)}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="button" onClick={onClose}>
            {commonCopy.cancel}
          </button>
          <button type="submit" form="repos-token" className="button button--primary" disabled={working}>
            {working ? copy.tokenSheet.saving : copy.tokenSheet.save}
          </button>
        </>
      }
    >
      <form id="repos-token" className="repos-form" onSubmit={submit} noValidate>
        <TokenField
          value={token}
          onChange={setToken}
          provider={provider}
          showCreate={account.host === provider?.default_host}
          problem={problem}
        />
        {problem && !problem.field ? <FieldProblem text={problem.text} /> : null}
      </form>
    </Dialog>
  );
}
