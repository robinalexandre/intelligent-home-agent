/**
 * The sheet that adds an account (docs/hub-api.md §28): a provider, what to use from it, then
 * the sign-in. A password goes to the hub in one request and is forgotten here at once, sent
 * or refused; Google's sign-in leaves for Google's page and comes back through the hub; with
 * Microsoft the user types a code on Microsoft's page while this sheet reads the sign-in.
 */

import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import {
  addAccount,
  browser,
  cancelFlow,
  getFlow,
  startGoogleWeb,
  startMicrosoft,
  signInOnAppsOnly,
  webSignIns,
  type Access,
  type Account,
  type Choices,
  type Flow,
  type PasswordSignIn,
  type Provider,
  type ServiceName,
  type SignInWay,
} from '../../api/accounts';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { newIdempotencyKey } from '../../api/client';
import { Dialog, FieldProblem } from '../../design/Dialog';
import { commonCopy } from '../../shared/copy';
import { locale } from '../../shared/i18n';
import { useToast } from '../../shared/toast';
import { FormSection } from '../settings/AssistantParts';
import { accountsCopy as copy } from './copy';
import { accountsErrorText } from './errors';

type Step = 'provider' | 'services' | 'password' | 'code';
type Ticks = Record<ServiceName, { on: boolean; access: Access }>;

const DEFAULT_PORTS = { imap: 993, smtp: 587 } as const;

export function AddAccountDialog({
  providers,
  onClose,
  onAdded,
}: {
  providers: Provider[];
  onClose: () => void;
  onAdded: (account: Account) => void;
}) {
  const offered = providers.filter((provider) => webSignIns(provider).length > 0);
  const [step, setStep] = useState<Step>('provider');
  const [provider, setProvider] = useState<Provider | null>(null);
  const [way, setWay] = useState<SignInWay>('password');
  const [ticks, setTicks] = useState<Ticks>({
    mail: { on: true, access: 'read' },
    calendar: { on: true, access: 'read' },
    contacts: { on: true, access: 'read' },
  });
  const [flow, setFlow] = useState<Flow | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const available = (p: Provider, w: SignInWay): ServiceName[] => (w === 'password' ? p.password_services : p.oauth_services);

  const choices = (): Choices => {
    if (!provider) return {};
    const out: Choices = {};
    for (const service of available(provider, way)) {
      if (service === 'contacts') out.contacts = { on: ticks.contacts.on };
      else out[service] = { on: ticks[service].on, access: ticks[service].access };
    }
    return out;
  };
  const anyTicked = provider ? available(provider, way).some((service) => ticks[service].on) : false;

  const pick = (chosen: Provider) => {
    setProvider(chosen);
    setWay(webSignIns(chosen)[0] ?? 'password');
    setProblem(null);
    setStep('services');
  };

  const next = async () => {
    if (!provider || !anyTicked) return;
    setProblem(null);
    if (way === 'password') {
      setStep('password');
      return;
    }
    setBusy(true);
    try {
      if (way === 'google') {
        const started = await startGoogleWeb(hub, choices());
        if (!started.authorize_url) throw new Error('No sign-in page.');
        browser.go(started.authorize_url);
        return;
      }
      setFlow(await startMicrosoft(hub, choices()));
      setStep('code');
    } catch (error) {
      setProblem(accountsErrorText(error));
    } finally {
      setBusy(false);
    }
  };

  const leave = () => {
    if (flow && step === 'code') void cancelFlow(hub, flow.id).catch(() => undefined);
    onClose();
  };

  const footer = (main: ReactNode, back?: () => void) => (
    <>
      {back ? (
        <button type="button" className="button" onClick={back}>
          {copy.sheet.back}
        </button>
      ) : (
        <button type="button" className="button" onClick={leave}>
          {commonCopy.cancel}
        </button>
      )}
      {main}
    </>
  );

  if (step === 'provider') {
    return (
      <Dialog title={copy.sheet.providerTitle} onClose={leave} footer={footer(null)}>
        <div className="dialog-form">
          <FormSection footer={offered.length ? copy.sheet.providerFooter : copy.sheet.noProvider}>
            {offered.map((entry) => (
              <button key={entry.id} type="button" className="form-row accounts__provider" onClick={() => pick(entry)}>
                <span className="t-headline">{entry.name}</span>
                <span className="t-subheadline t-secondary">{entry.services.map((s) => copy.serviceShort[s]).join(' · ')}</span>
              </button>
            ))}
          </FormSection>
        </div>
      </Dialog>
    );
  }

  if (!provider) return null;

  if (step === 'services') {
    const ways = webSignIns(provider);
    const services = available(provider, way);
    return (
      <Dialog
        title={copy.sheet.servicesTitle(provider.name)}
        onClose={leave}
        footer={footer(
          <button type="button" className="button button--primary" onClick={() => void next()} disabled={busy || !anyTicked}>
            {busy ? copy.sheet.connecting : way === 'password' ? copy.sheet.next : copy.sheet.ways[way]}
          </button>,
          () => setStep('provider'),
        )}
      >
        <div className="dialog-form">
          {signInOnAppsOnly(provider) ? <p className="t-footnote t-secondary accounts__note">{copy.sheet.googleOnApps}</p> : null}
          {ways.length > 1 ? (
            <FormSection title={copy.sheet.way} footer={way === 'password' && provider.password_services.length < provider.services.length ? copy.sheet.passwordOnlyMail : undefined}>
              {ways.map((entry) => (
                <label key={entry} className="form-row form-toggle">
                  <span>{copy.sheet.ways[entry]}</span>
                  <input type="radio" name="accounts-way" checked={way === entry} onChange={() => setWay(entry)} />
                </label>
              ))}
            </FormSection>
          ) : null}
          <FormSection footer={way === 'google' ? copy.sheet.googleFooter : copy.sheet.servicesFooter}>
            {services.map((service) => (
              <div key={service} className="form-row form-toggle">
                <label>
                  <input
                    type="checkbox"
                    checked={ticks[service].on}
                    onChange={(event) => setTicks({ ...ticks, [service]: { ...ticks[service], on: event.target.checked } })}
                  />
                  <span>{copy.service[service]}</span>
                </label>
                {service !== 'contacts' && ticks[service].on ? (
                  <select
                    className="assistant__select"
                    aria-label={`${copy.accessLabel} · ${copy.service[service]}`}
                    value={ticks[service].access}
                    onChange={(event) => setTicks({ ...ticks, [service]: { ...ticks[service], access: event.target.value as Access } })}
                  >
                    <option value="read">{copy.access.read}</option>
                    <option value="write">{copy.access.write}</option>
                  </select>
                ) : null}
              </div>
            ))}
          </FormSection>
          {!anyTicked ? <FieldProblem text={copy.sheet.servicesNone} /> : null}
          {problem ? <FieldProblem text={problem} /> : null}
        </div>
      </Dialog>
    );
  }

  if (step === 'code' && flow) {
    return (
      <Dialog
        title={copy.sheet.msTitle}
        onClose={leave}
        footer={
          <button type="button" className="button" onClick={leave}>
            {commonCopy.cancel}
          </button>
        }
      >
        <FlowView initial={flow} onDone={onAdded} />
      </Dialog>
    );
  }

  return (
    <PasswordForm
      provider={provider}
      choices={choices()}
      onBack={() => setStep('services')}
      onClose={leave}
      onAdded={onAdded}
    />
  );
}

function PasswordForm({
  provider,
  choices,
  onBack,
  onClose,
  onAdded,
}: {
  provider: Provider;
  choices: Choices;
  onBack: () => void;
  onClose: () => void;
  onAdded: (account: Account) => void;
}) {
  const formId = useId();
  const asks = (field: Provider['fields'][number]) => provider.fields.includes(field);
  const [address, setAddress] = useState('');
  const [password, setPassword] = useState('');
  const [username, setUsername] = useState('');
  const [label, setLabel] = useState('');
  const [imapHost, setImapHost] = useState(provider.imap?.host ?? '');
  const [imapPort, setImapPort] = useState(String(provider.imap?.port ?? DEFAULT_PORTS.imap));
  const [smtpHost, setSmtpHost] = useState(provider.smtp?.host ?? '');
  const [smtpPort, setSmtpPort] = useState(String(provider.smtp?.port ?? DEFAULT_PORTS.smtp));
  const [caldav, setCaldav] = useState('');
  const [carddav, setCarddav] = useState('');
  const [busy, setBusy] = useState(false);
  const [problems, setProblems] = useState<Partial<Record<'address' | 'password' | 'imap' | 'caldav' | 'carddav' | 'form', string>>>({});
  // One key per sign-in attempt that the user did not change: a retry after a lost answer is not
  // a second account.
  const key = useRef(newIdempotencyKey());

  const check = () => {
    const found: typeof problems = {};
    if (!address.trim()) found.address = copy.sheet.needAddress;
    if (!password) found.password = copy.sheet.needPassword;
    if (asks('imap') && choices.mail?.on && !imapHost.trim()) found.imap = copy.sheet.needHost;
    if (asks('caldav_url') && choices.calendar?.on && !caldav.trim()) found.caldav = copy.sheet.needCaldav;
    if (asks('carddav_url') && choices.contacts?.on && !carddav.trim()) found.carddav = copy.sheet.needCarddav;
    return found;
  };

  const submit = async () => {
    const found = check();
    setProblems(found);
    if (Object.keys(found).length > 0) return;
    const body: PasswordSignIn = { provider: provider.id, address: address.trim(), password, services: choices };
    if (username.trim()) body.username = username.trim();
    if (label.trim()) body.label = label.trim();
    if (asks('imap') && imapHost.trim()) body.imap = { host: imapHost.trim(), ...port(imapPort) };
    if (asks('smtp') && smtpHost.trim()) body.smtp = { host: smtpHost.trim(), ...port(smtpPort) };
    if (asks('caldav_url') && caldav.trim()) body.caldav_url = caldav.trim();
    if (asks('carddav_url') && carddav.trim()) body.carddav_url = carddav.trim();
    // The password leaves this sheet now: sent once, never kept, whatever the answer.
    setPassword('');
    setBusy(true);
    try {
      const account = await addAccount(hub, body, key.current);
      onAdded(account);
    } catch (error) {
      key.current = newIdempotencyKey();
      const text = accountsErrorText(error);
      setProblems(isHubError(error, 'sign_in_failed') ? { password: text } : { form: text });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      title={copy.sheet.signInTitle(provider.name)}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="button" onClick={onBack}>
            {copy.sheet.back}
          </button>
          <button type="submit" form={formId} className="button button--primary" disabled={busy}>
            {busy ? copy.sheet.connecting : copy.sheet.connect}
          </button>
        </>
      }
    >
      <form
        id={formId}
        className="dialog-form"
        autoComplete="off"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <FormSection footer={copy.sheet.passwordFooter}>
          <Field label={copy.sheet.address} value={address} onChange={setAddress} type="email" autoFocus />
          <FieldProblem text={problems.address} />
          <Field label={copy.sheet.password} value={password} onChange={setPassword} type="password" autoComplete="new-password" />
          <FieldProblem text={problems.password} />
          <Field label={copy.sheet.username} value={username} onChange={setUsername} />
          <Field label={copy.sheet.label} value={label} onChange={setLabel} placeholder={copy.sheet.labelPlaceholder} />
        </FormSection>
        {provider.help_url ? (
          <a className="button button--plain accounts__help" href={provider.help_url} target="_blank" rel="noreferrer noopener">
            {copy.sheet.help}
          </a>
        ) : null}
        {asks('imap') || asks('smtp') || asks('caldav_url') || asks('carddav_url') ? (
          <FormSection title={copy.sheet.servers}>
            {asks('imap') ? <HostField label={copy.sheet.imapHost} host={imapHost} port={imapPort} onHost={setImapHost} onPort={setImapPort} /> : null}
            <FieldProblem text={problems.imap} />
            {asks('smtp') ? <HostField label={copy.sheet.smtpHost} host={smtpHost} port={smtpPort} onHost={setSmtpHost} onPort={setSmtpPort} /> : null}
            {asks('caldav_url') && choices.calendar?.on ? <Field label={copy.sheet.caldav} value={caldav} onChange={setCaldav} type="url" placeholder="https://" /> : null}
            <FieldProblem text={problems.caldav} />
            {asks('carddav_url') && choices.contacts?.on ? <Field label={copy.sheet.carddav} value={carddav} onChange={setCarddav} type="url" placeholder="https://" /> : null}
            <FieldProblem text={problems.carddav} />
          </FormSection>
        ) : provider.imap ? (
          <p className="t-footnote t-secondary">{copy.sheet.preset(provider.imap.host)}</p>
        ) : null}
        <FieldProblem text={problems.form} />
      </form>
    </Dialog>
  );
}

function port(value: string): { port?: number } {
  const n = Number(value);
  return Number.isInteger(n) && n > 0 && n < 65536 ? { port: n } : {};
}

function Field({
  label,
  value,
  onChange,
  type = 'text',
  placeholder,
  autoComplete = 'off',
  autoFocus = false,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: 'text' | 'email' | 'password' | 'url';
  placeholder?: string;
  autoComplete?: string;
  autoFocus?: boolean;
}) {
  const id = useId();
  return (
    <div className="form-field">
      <label className="t-footnote t-secondary" htmlFor={id}>
        {label}
      </label>
      <input
        id={id}
        className="form-input"
        type={type}
        value={value}
        placeholder={placeholder}
        autoComplete={autoComplete}
        spellCheck={false}
        autoCapitalize="off"
        onChange={(event) => onChange(event.target.value)}
        data-autofocus={autoFocus || undefined}
      />
    </div>
  );
}

function HostField({
  label,
  host,
  port: portValue,
  onHost,
  onPort,
}: {
  label: string;
  host: string;
  port: string;
  onHost: (value: string) => void;
  onPort: (value: string) => void;
}) {
  const id = useId();
  return (
    <div className="form-field accounts__host">
      <label className="t-footnote t-secondary" htmlFor={id}>
        {label}
      </label>
      <span className="accounts__host-inputs">
        <input id={id} className="form-input" value={host} spellCheck={false} autoCapitalize="off" onChange={(event) => onHost(event.target.value)} />
        <input
          className="form-input form-input--number"
          inputMode="numeric"
          aria-label={`${copy.sheet.port} · ${label}`}
          value={portValue}
          onChange={(event) => onPort(event.target.value.replace(/\D/g, ''))}
        />
      </span>
    </div>
  );
}

/**
 * A sign-in the hub carries on (Microsoft's code, or the way back from Google's page): read
 * again every `interval` seconds until it ends.
 */
function useFlow(initial: Flow | null, id: string) {
  const [flow, setFlow] = useState<Flow | null>(initial);
  const [lost, setLost] = useState<unknown>(null);
  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const read = async () => {
      try {
        const next = await getFlow(hub, id);
        if (stopped) return;
        setFlow(next);
        if (next.status === 'waiting') timer = setTimeout(() => void read(), next.interval * 1000);
      } catch (error) {
        if (!stopped) setLost(error);
      }
    };
    if (initial) timer = setTimeout(() => void read(), initial.interval * 1000);
    else void read();
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
    };
    // The flow is read for its id only; `initial` is its first answer.
  }, [id]);
  return { flow, lost };
}

function FlowView({ initial, flowId, onDone }: { initial?: Flow; flowId?: string; onDone: (account: Account) => void }) {
  const toast = useToast();
  const { flow, lost } = useFlow(initial ?? null, initial?.id ?? flowId ?? '');
  const told = useRef(false);

  useEffect(() => {
    if (flow?.status === 'done' && flow.account && !told.current) {
      told.current = true;
      onDone(flow.account);
    }
  }, [flow, onDone]);

  if (lost || (flow && flow.status !== 'waiting' && flow.status !== 'done')) {
    const status = flow?.status;
    const text =
      status === 'expired' || status === 'declined' ? copy.sheet.flow[status] : flow?.error ?? copy.sheet.flow.failed;
    return <FieldProblem text={text} />;
  }

  if (flow?.user_code && flow.status === 'waiting') {
    const expires = flow.expires_at ? new Date(flow.expires_at) : null;
    return (
      <div className="dialog-form accounts__code-step">
        <p>{copy.sheet.msStep}</p>
        <p className="accounts__code" data-testid="user-code">
          {flow.user_code}
        </p>
        <div className="accounts__code-actions">
          <button
            type="button"
            className="button"
            onClick={() => {
              void navigator.clipboard?.writeText(flow.user_code ?? '').then(
                () => toast.show({ text: copy.sheet.copied }),
                () => undefined,
              );
            }}
          >
            {copy.sheet.copy}
          </button>
          {flow.verification_uri ? (
            <a className="button button--primary" href={flow.verification_uri} target="_blank" rel="noreferrer noopener">
              {copy.sheet.msOpen}
            </a>
          ) : null}
        </div>
        <p className="t-secondary" role="status">
          {copy.sheet.msWaiting}
        </p>
        {expires && !Number.isNaN(expires.getTime()) ? (
          <p className="t-footnote t-secondary">
            {copy.sheet.expires(new Intl.DateTimeFormat(locale(), { hour: '2-digit', minute: '2-digit' }).format(expires))}
          </p>
        ) : null}
      </div>
    );
  }

  return (
    <p className="t-secondary" role="status">
      {copy.sheet.returnWaiting}
    </p>
  );
}

/** Back from Google's page with `?flow=`: the hub finishes the sign-in, read here until it ends. */
export function FlowDialog({ flowId, onClose, onDone }: { flowId: string; onClose: () => void; onDone: (account: Account) => void }) {
  return (
    <Dialog
      title={copy.sheet.returnTitle}
      onClose={onClose}
      footer={
        <button type="button" className="button" onClick={onClose}>
          {copy.sheet.close}
        </button>
      }
    >
      <FlowView flowId={flowId} onDone={onDone} />
    </Dialog>
  );
}
