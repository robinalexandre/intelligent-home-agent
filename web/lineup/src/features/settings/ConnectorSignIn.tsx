/**
 * A connector signed in from the web app (docs/hub-api.md §2.10): a small form whose answer is
 * the service's login page, opened in a new tab; the tab comes back to the callback page
 * (`ConnectorCallbackScreen`), which tells this tab through a `BroadcastChannel`. The app has
 * `Cross-Origin-Opener-Policy: same-origin`, so the tab that opened the login never talks
 * to it directly. No token ever reaches the browser.
 */

import { useEffect, useRef, useState } from 'react';
import { SIGN_IN_CHANNEL, signedInOf, startConnectorSignIn, type SignedIn } from '../../api/connectors';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { FieldProblem } from '../../design/Dialog';
import { commonCopy } from '../../shared/copy';
import { parseInstant, shortDate } from '../../shared/format';
import { assistantErrorText } from './AssistantParts';
import { featuresCopy } from './copy';

function copy() {
  return featuresCopy.connectors;
}

/** What the callback tab says once the sign-in ends. */
export interface SignInNews {
  status: 'connected' | 'declined' | 'failed';
  name: string | null;
  account: string | null;
}

/** Calls `onNews` for each sign-in the callback tab finished, while mounted. */
export function useSignInNews(onNews: (news: SignInNews) => void): void {
  const latest = useRef(onNews);
  latest.current = onNews;
  useEffect(() => {
    if (typeof BroadcastChannel === 'undefined') return;
    const channel = new BroadcastChannel(SIGN_IN_CHANNEL);
    channel.onmessage = (event: MessageEvent) => {
      const data = event.data as Partial<SignInNews> | null;
      if (!data || typeof data !== 'object' || typeof data.status !== 'string') return;
      latest.current({ status: data.status as SignInNews['status'], name: data.name ?? null, account: data.account ?? null });
    };
    return () => channel.close();
  }, []);
}

export function tellSignIn(news: SignInNews): void {
  if (typeof BroadcastChannel === 'undefined') return;
  const channel = new BroadcastChannel(SIGN_IN_CHANNEL);
  channel.postMessage(news);
  channel.close();
}

/** "Connected as …", or "Connected on <day>" when the service said nothing of who. */
export function signedInText(signedIn: SignedIn): string {
  if (signedIn.account) return copy().connectedAs(signedIn.account);
  const at = parseInstant(signedIn.at);
  return at ? copy().connectedOn(shortDate(at)) : copy().connected;
}

export function SignedInLine({ item }: { item: Record<string, unknown> }) {
  const signedIn = signedInOf(item);
  if (!signedIn) return null;
  return <span className="t-footnote configure-signed-in">{signedInText(signedIn)}</span>;
}

type Draft = { name: string; label: string; url: string; scope: string; client_id: string; writes: 'off' | 'confirm' };
const EMPTY: Draft = { name: '', label: '', url: '', scope: '', client_id: '', writes: 'off' };

/**
 * The form, then the wait for the other tab. The tab is opened at the click, before the hub
 * answers, so no popup blocker stops it; blocked anyway, a link opens the page.
 */
export function SignInForm({ onCancel }: { onCancel: () => void }) {
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [problem, setProblem] = useState<{ field?: string | undefined; text: string } | null>(null);
  const [working, setWorking] = useState(false);
  const [waiting, setWaiting] = useState<{ url: string; blocked: boolean } | null>(null);
  const [needsClient, setNeedsClient] = useState(false);
  const clientRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (needsClient) clientRef.current?.focus();
  }, [needsClient]);

  const set = (key: keyof Draft, value: string) => {
    setDraft((old) => ({ ...old, [key]: value }));
    if (problem?.field === key) setProblem(null);
  };
  const complete = /^[a-z][a-z0-9_]{0,19}$/.test(draft.name.trim()) && draft.url.trim() !== '';

  const start = async () => {
    if (!complete || working) return;
    const opened = window.open('', '_blank');
    setWorking(true);
    setProblem(null);
    try {
      const started = await startConnectorSignIn(hub, {
        name: draft.name.trim(),
        url: draft.url.trim(),
        label: draft.label,
        scope: draft.scope,
        client_id: draft.client_id,
        writes: draft.writes,
      });
      if (opened) {
        opened.opener = null;
        opened.location.href = started.authorize_url;
      }
      setWaiting({ url: started.authorize_url, blocked: !opened });
    } catch (error) {
      opened?.close();
      if (isHubError(error) && (error.body?.code === 'no_registration' || error.field === 'client_id')) setNeedsClient(true);
      setProblem(
        isHubError(error) && error.detail.trim()
          ? { field: error.field, text: error.detail.trim() }
          : { text: assistantErrorText(error, featuresCopy.configure.failed) },
      );
    } finally {
      setWorking(false);
    }
  };

  if (waiting) {
    return (
      <div className="configure-object-form" data-testid="connector-sign-in" role="status">
        <p className="t-footnote">{waiting.blocked ? copy().blocked : copy().waiting}</p>
        <div className="configure-secret">
          <a className="button button--plain" href={waiting.url} target="_blank" rel="noopener noreferrer">
            {copy().openPage}
          </a>
          <button type="button" className="button" onClick={onCancel}>
            {commonCopy.cancel}
          </button>
        </div>
      </div>
    );
  }

  const text = (key: keyof Draft, label: string, extra: { placeholder?: string; help?: string; optional?: boolean } = {}) => {
    const id = `connector-sign-in-${key}`;
    return (
      <div className="field" key={key}>
        <label className="field__label" htmlFor={id}>
          {label}
          {extra.optional ? <span className="t-secondary"> · {featuresCopy.configure.optional}</span> : null}
        </label>
        <input
          id={id}
          ref={key === 'client_id' ? clientRef : undefined}
          className="field__input"
          value={draft[key]}
          placeholder={extra.placeholder}
          autoComplete="off"
          autoCapitalize="off"
          spellCheck={false}
          inputMode={key === 'url' ? 'url' : undefined}
          aria-invalid={problem?.field === key}
          onChange={(event) => set(key, event.target.value)}
        />
        {extra.help ? <span className="field__help">{extra.help}</span> : null}
        <FieldProblem text={problem?.field === key ? problem.text : null} />
      </div>
    );
  };

  return (
    <div className="configure-object-form" data-testid="connector-sign-in">
      <p className="t-footnote t-secondary">{copy().signInFooter}</p>
      {text('name', copy().name, { placeholder: 'bank' })}
      {text('label', copy().label, { placeholder: 'Qonto', optional: true })}
      {text('url', copy().url, { placeholder: 'https://mcp.example.com/mcp' })}
      {text('scope', copy().scope, { help: copy().scopeHelp, optional: true })}
      {needsClient || draft.client_id ? text('client_id', copy().clientId, { help: copy().clientIdHelp }) : null}
      <div className="field">
        <label className="field__label" htmlFor="connector-sign-in-writes">
          {copy().writes}
        </label>
        <select id="connector-sign-in-writes" className="field__input" value={draft.writes} onChange={(e) => set('writes', e.target.value)}>
          <option value="off">{copy().readOnly}</option>
          <option value="confirm">{copy().onMyYes}</option>
        </select>
      </div>
      {problem && !['name', 'label', 'url', 'scope', 'client_id'].includes(problem.field ?? '') ? <FieldProblem text={problem.text} /> : null}
      <div className="configure-secret">
        <button type="button" className="button" onClick={onCancel}>
          {commonCopy.cancel}
        </button>
        <button type="button" className="button button--primary" disabled={!complete || working} onClick={() => void start()}>
          {working ? copy().starting : copy().start}
        </button>
      </div>
    </div>
  );
}
