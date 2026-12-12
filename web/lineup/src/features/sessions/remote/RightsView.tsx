/**
 * « Droits accordés » (docs/sessions.md, "The folder's own settings apply"): what the latest
 * run from the app reported it may do in the session, as `GET /sessions/<id>/rights` gives it.
 * Rules by kind, the modes, the hooks, each with the settings file it comes from.
 */

import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { paths } from '../../../app/links';
import type { Rights, RightsHook, RightsRule, RuleKind } from '../../../api/sessionsRemote';
import { EmptyState, SkeletonRow } from '../../../design/components';
import { Icon } from '../../../design/Icon';
import { commonCopy } from '../../../shared/copy';
import { agoAge, parseInstant } from '../../../shared/format';
import { useNow } from '../../../shared/hooks';
import { sessionsCopy } from '../copy';
import { sessionTitle } from '../model';
import { useSessionDetail } from '../queries';
import { remoteCopy } from './copy';
import { modeLabel, remoteErrorText } from './model';
import { useRights } from './queries';
import './remote.css';

const KINDS: RuleKind[] = ['allow', 'ask', 'deny'];

function sourceLabel(source: string): string {
  return remoteCopy.rights.source[source] ?? source;
}

export function RightsView({ sessionId }: { sessionId: string }) {
  const copy = remoteCopy.rights;
  const now = useNow(60_000);
  const detail = useSessionDetail(sessionId);
  const rights = useRights(sessionId);
  const session = detail.data?.session;
  const reported = parseInstant(rights.data?.reported_at);

  let body: ReactNode;
  if (rights.isPending) {
    body = (
      <ul aria-busy="true" aria-label={copy.loading}>
        <SkeletonRow seed={1} />
        <SkeletonRow seed={2} />
      </ul>
    );
  } else if (rights.isError) {
    body = <EmptyState action={{ label: commonCopy.retry, onClick: () => void rights.refetch() }}>{remoteErrorText(rights.error)}</EmptyState>;
  } else if (!rights.data.rights) {
    body = <EmptyState>{copy.none}</EmptyState>;
  } else {
    body = <RightsBody rights={rights.data.rights} />;
  }

  return (
    <div className="transcript rights-view">
      <div className="transcript__toolbar" role="toolbar" aria-label={copy.title}>
        <Link to={paths.session(sessionId)} className="button button--plain transcript__back">
          <Icon name="back" size={13} />
          {copy.back}
        </Link>
      </div>
      <div className="transcript__scroll">
        <div className="transcript__column rights">
          <p className="t-kicker">{session ? sessionTitle(session) : sessionsCopy.title}</p>
          <h1 className="t-title2">{copy.title}</h1>
          <p className="t-secondary">{copy.intro}</p>
          {reported && rights.data?.machine ? (
            <p className="t-footnote t-secondary">{copy.reported(rights.data.machine, agoAge(reported, now))}</p>
          ) : null}
          {body}
        </div>
      </div>
    </div>
  );
}

function RightsBody({ rights }: { rights: Rights }) {
  const copy = remoteCopy.rights;
  const byKind = (kind: RuleKind): RightsRule[] => rights.permissions.filter((rule) => rule.kind === kind);
  return (
    <>
      <dl className="rights__modes">
        {rights.permission_mode ? (
          <div>
            <dt>{copy.mode}</dt>
            <dd>{modeLabel(rights.permission_mode)}</dd>
          </div>
        ) : null}
        {rights.default_mode ? (
          <div>
            <dt>{copy.defaultMode}</dt>
            <dd>
              {modeLabel(rights.default_mode.value)} <SourceTag source={rights.default_mode.source} />
            </dd>
          </div>
        ) : null}
      </dl>

      <section className="rights__section" aria-labelledby="rights-rules">
        <h2 className="t-section-header" id="rights-rules">
          {copy.rules}
        </h2>
        {rights.permissions.length === 0 ? <p className="t-secondary">{copy.noRules}</p> : null}
        {KINDS.map((kind) => {
          const rules = byKind(kind);
          if (rules.length === 0) return null;
          return (
            <div key={kind} className={`rights__group rights__group--${kind}`}>
              <h3 className="t-headline">
                {copy[kind]} <span className="t-secondary">{rules.length}</span>
              </h3>
              <ul className="rights__list">
                {rules.map((rule, index) => (
                  <li key={`${rule.source}/${index}`}>
                    <code className="t-mono" data-hub-content>
                      {rule.rule}
                    </code>
                    <SourceTag source={rule.source} />
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </section>

      <section className="rights__section" aria-labelledby="rights-hooks">
        <h2 className="t-section-header" id="rights-hooks">
          {copy.hooks}
        </h2>
        {rights.hooks.length === 0 ? (
          <p className="t-secondary">{copy.noHooks}</p>
        ) : (
          <ul className="rights__list">
            {rights.hooks.map((hook, index) => (
              <HookRow key={`${hook.source}/${index}`} hook={hook} />
            ))}
          </ul>
        )}
      </section>

      {rights.files.length > 0 ? (
        <section className="rights__section" aria-labelledby="rights-files">
          <h2 className="t-section-header" id="rights-files">
            {copy.files}
          </h2>
          <ul className="rights__list">
            {rights.files.map((file) => (
              <li key={`${file.source}/${file.path}`} className={file.found ? undefined : 't-secondary'}>
                <code className="t-mono" data-hub-content>
                  {file.path}
                </code>
                <SourceTag source={file.source} />
                <span className="t-footnote">{file.found ? copy.found : copy.notFound}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {rights.truncated ? (
        <p className="t-footnote t-secondary" role="note">
          {copy.truncated}
        </p>
      ) : null}
    </>
  );
}

function HookRow({ hook }: { hook: RightsHook }) {
  return (
    <li className="rights__hook">
      <span className="t-headline">
        {hook.event} · <span className="t-mono">{hook.matcher ?? remoteCopy.rights.anyMatcher}</span>
      </span>
      <SourceTag source={hook.source} />
      <code className="t-mono rights__command" data-hub-content>
        {hook.command}
      </code>
    </li>
  );
}

function SourceTag({ source }: { source: string }) {
  return <span className={`rights__source rights__source--${source.replace(/[^a-z]/g, '')}`}>{sourceLabel(source)}</span>;
}
