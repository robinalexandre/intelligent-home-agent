/**
 * Where a service sends the browser back after a connector's sign-in (docs/hub-api.md §2.10):
 * `/lineup/connectors/callback?code=…&state=…`. The query is read once and dropped from the
 * address at once; the code and the state go to the hub in a POST body, never in a URL again.
 * The tab that started the sign-in hears how it ended through a `BroadcastChannel`.
 */

import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router';
import { useQueryClient } from '@tanstack/react-query';
import { completeConnectorSignIn } from '../../api/connectors';
import { featureSettingsQuery } from '../../api/features';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { paths } from '../../app/links';
import { AssistantPage, AssistantProblem, assistantErrorText } from './AssistantParts';
import { tellSignIn } from './ConnectorSignIn';
import { featuresCopy } from './copy';

type Outcome =
  | { kind: 'working' }
  | { kind: 'connected'; name: string; account: string | null }
  | { kind: 'declined' }
  | { kind: 'failed'; text: string };

// One answer per state: React's development double effects, or a reload, never send it twice.
const finishing = new Map<string, Promise<Outcome>>();
// The last answer read from the address, kept in this tab's memory only once the query is gone.
let lastAnswer: { state: string | null; code: string | null; error: string | null } | null = null;

function finish(answer: { state: string; code: string | null; error: string | null }): Promise<Outcome> {
  const found = finishing.get(answer.state);
  if (found) return found;
  const made = completeConnectorSignIn(hub, answer).then(
    (done): Outcome => {
      const news = { status: done.sign_in.status, name: done.sign_in.name, account: done.sign_in.account };
      tellSignIn(news);
      return done.sign_in.status === 'connected'
        ? { kind: 'connected', name: done.sign_in.name, account: done.sign_in.account }
        : { kind: 'declined' };
    },
    (error: unknown): Outcome => {
      tellSignIn({ status: 'failed', name: null, account: null });
      const text = isHubError(error) && error.detail.trim() ? error.detail.trim() : assistantErrorText(error, featuresCopy.callback.failed);
      return { kind: 'failed', text };
    },
  );
  finishing.set(answer.state, made);
  return made;
}

export function ConnectorCallbackScreen() {
  const copy = featuresCopy.callback;
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  // Read once: the address loses its query right after, and the screen may mount again then.
  const [answer] = useState(() => {
    const query = new URLSearchParams(location.search);
    if (query.has('state') || query.has('code') || query.has('error')) {
      lastAnswer = { state: query.get('state'), code: query.get('code'), error: query.get('error') };
    }
    return lastAnswer ?? { state: null, code: null, error: null };
  });
  const [outcome, setOutcome] = useState<Outcome>(() =>
    answer.state ? { kind: 'working' } : { kind: 'failed', text: copy.missing },
  );

  useEffect(() => {
    if (location.search) navigate(paths.connectorsCallback(), { replace: true });
  }, [location.search, navigate]);

  useEffect(() => {
    const { state, code, error } = answer;
    if (!state) return;
    let live = true;
    void finish({ state, code, error }).then((done) => {
      if (!live) return;
      setOutcome(done);
      if (done.kind === 'connected') void queryClient.invalidateQueries({ queryKey: featureSettingsQuery(hub, 'connectors').queryKey });
    });
    return () => {
      live = false;
    };
  }, [answer, queryClient]);

  return (
    <AssistantPage title={copy.title}>
      <div role="status" data-testid="connector-callback">
        {outcome.kind === 'working' ? <p className="t-secondary">{copy.working}</p> : null}
        {outcome.kind === 'connected' ? (
          <>
            <p className="t-body">{copy.connected(outcome.name, outcome.account)}</p>
            <p className="t-footnote t-secondary">{copy.restart}</p>
          </>
        ) : null}
        {outcome.kind === 'declined' ? <p className="t-body">{copy.declined}</p> : null}
      </div>
      {outcome.kind === 'failed' ? <AssistantProblem text={outcome.text} /> : null}
      {outcome.kind !== 'working' ? (
        <>
          <p className="t-footnote t-secondary">{copy.close}</p>
          <Link className="button button--plain" to={paths.features()}>
            {copy.back}
          </Link>
        </>
      ) : null}
    </AssistantPage>
  );
}
