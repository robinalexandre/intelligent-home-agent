/**
 * PR detail (DESIGN §6.3): header, state card, Nouveautés, CI (every check opens its own
 * screen), votes, description, infos; the action bar by state and its menu; the Azure DevOps rules
 * (approve, merge and rerun on the host only). Read 1.5 s after it shows.
 */

import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import type { Check, PullRequest, RecentPR } from '../../api/dev';
import { offersHunkQuestions, offersPrFiles, offersSessionFeedback } from '../../api/sessionFeedback';
import { paths } from '../../app/links';
import { commonCopy } from '../../shared/copy';
import { agoAge, parseInstant, parseMoment, shortDate } from '../../shared/format';
import { useNow, useOnline } from '../../shared/hooks';
import {
  ActionBar,
  Caption,
  ChangeRows,
  Chip,
  DetailHeader,
  DetailSection,
  HostChip,
  InfoRows,
  StateCard,
  StateLine,
  type BarButton,
  type MenuEntry,
} from './components';
import { useDevCommands } from './commands';
import { devCopy } from './copy';
import { Mark } from './DevIcon';
import { Markdown } from './Markdown';
import {
  attentionReason,
  changeLine,
  checkWord,
  ciSummary,
  adoAsLastSeen,
  hostActionsAllowed,
  isAdo,
  isFinal,
  isMerged,
  openLabel,
  prRef,
  prStatus,
  primaryAction,
  READ_AFTER_MS,
  rerunnableChecks,
  statusWordOf,
  trackingNote,
  waitingPhrase,
} from './model';
import { ConversationSection, stateEntries, useConversation } from './PrConversation';
import { useDev } from './useDev';

const DESCRIPTION_LINES = 40;
/** The check states the server sends to a session (`hub_prs.FAILED`). */
const FAILED_CHECKS = ['failed', 'broken', 'expired'];

const keyHint = (label: string, key: string) => devCopy.keys.with(label, key);

export function PullRequestDetail({ pr }: { pr: PullRequest }) {
  const commands = useDevCommands();
  const query = useDev();
  const online = useOnline();
  const now = useNow(30_000);
  // The news stay on screen once the PR is read; the parent keys this view by PR.
  const [shownChanges] = useState(() => (pr.unread > 0 ? pr.changes : []));
  const [fullDescription, setFullDescription] = useState(false);
  const c = commands.pr(pr);
  const ref = prRef(pr);
  const ado = isAdo(pr);
  const hostOk = hostActionsAllowed(pr);
  const offline = !online || query.data?.offline === true;
  const asLastSeen = query.data ? adoAsLastSeen(query.data.data, now) && ado : false;

  const markRead = useRef(c.markRead);
  markRead.current = c.markRead;
  const unread = pr.unread > 0;
  useEffect(() => {
    if (!unread) return;
    const timer = window.setTimeout(() => markRead.current(true), READ_AFTER_MS);
    return () => window.clearTimeout(timer);
  }, [unread]);

  const primary = primaryAction(pr);
  const primaryButton: BarButton = (() => {
    switch (primary) {
      case 'merge':
        return { label: devCopy.action.merge, onClick: c.merge, prominent: true, disabled: offline, title: offline ? commonCopy.state.unavailableOffline : undefined };
      case 'approve':
        return { label: devCopy.action.approve, onClick: c.approve, prominent: true, disabled: offline, title: offline ? commonCopy.state.unavailableOffline : undefined };
      case 'acknowledge':
        return { label: devCopy.action.ack, onClick: c.acknowledge, prominent: true, title: keyHint(devCopy.action.ack, 'A') };
      case 'open':
        return { label: openLabel(pr.host), onClick: c.open, title: keyHint(openLabel(pr.host), 'O') };
    }
  })();

  const talk = useConversation(pr).data;
  const entries: MenuEntry[] = [];
  if (hostOk) {
    if (!pr.reviewed && primary !== 'approve') entries.push({ label: devCopy.action.approve, onSelect: c.approve, disabled: offline });
    if (rerunnableChecks(pr).length > 0) entries.push({ label: devCopy.action.rerunCi, onSelect: c.rerunCi, disabled: offline });
    entries.push(...stateEntries(pr, talk, offline, c));
    entries.push('separator');
  }
  if (pr.unread > 0) entries.push({ label: devCopy.action.read, onSelect: () => c.markRead(), hint: 'E' });
  if (primary !== 'acknowledge' && pr.attention) entries.push({ label: devCopy.action.ack, onSelect: c.acknowledge, hint: 'A' });
  entries.push({ label: devCopy.action.ackOptions, onSelect: () => c.acknowledgeOptions(false), hint: pr.attention ? 'S' : undefined });
  if (pr.ack) entries.push({ label: devCopy.action.reactivate, onSelect: c.reactivate });
  entries.push(
    pr.parked
      ? { label: devCopy.action.resume, onSelect: c.resume, hint: 'P' }
      : { label: devCopy.action.parkOptions, onSelect: c.park, hint: 'P' },
  );
  const toSession = offersSessionFeedback() && !isFinal(pr.status);
  const failed = pr.checks.some((check) => FAILED_CHECKS.includes(check.state));
  if (toSession && (failed || pr.conflicts)) {
    entries.push('separator');
    if (failed) entries.push({ label: devCopy.toSession.menuCi, onSelect: () => c.sendCi() });
    if (pr.conflicts) entries.push({ label: devCopy.toSession.menuConflict, onSelect: c.sendConflict });
  }
  entries.push(
    'separator',
    { label: devCopy.action.delegate, onSelect: c.delegate },
    { label: devCopy.action.copyPrompt, onSelect: () => void c.copyPrompt(), hint: 'Ctrl Alt C' },
    'separator',
    { label: openLabel(pr.host, 'menu'), onSelect: c.open, hint: 'O' },
    { label: devCopy.action.copyLink, onSelect: c.copyLink },
    'separator',
    { label: devCopy.action.ackRepo, onSelect: c.acknowledgeRepo },
    { label: devCopy.action.stopWatching, onSelect: () => c.stopWatching(true), destructive: true, hint: 'Ctrl ⌫' },
  );

  const reason = attentionReason(pr);
  const sentence = `${reason ? `${reason}. ` : ''}${waitingPhrase(pr)}.`;
  const lines = shownChanges.map((change) => changeLine(change, pr.votes));
  const stackedOn = pr.after !== null ? query.data?.data.prs.find((p) => p.number === pr.after && p.repo === pr.repo) : undefined;
  const note = trackingNote(pr);

  return (
    <article className="dev-detail">
      <ActionBar title={ref} primary={primaryButton} entries={entries} />
      <DetailHeader title={pr.title} subtitle={`${pr.source} → ${pr.target}`}>
        <HostChip host={pr.host} />
        {note ? <Chip icon="person">{note}</Chip> : null}
        {pr.after !== null ? (
          stackedOn ? (
            <Chip icon="stacked" tone="tint" to={paths.pr(stackedOn.id)}>
              {devCopy.after(pr.after)}
            </Chip>
          ) : (
            <Chip icon="stacked">{devCopy.after(pr.after)}</Chip>
          )
        ) : null}
      </DetailHeader>

      <StateCard status={prStatus(pr)} sentence={sentence} asLastSeen={asLastSeen}>
        {ado && pr.checked ? (
          <StateLine icon="computer">{devCopy.ado.seen(agoAge(parseInstant(pr.checked) ?? now, now))}</StateLine>
        ) : null}
        {pr.conflicts ? (
          <StateLine icon="merge" action={toSession ? { label: devCopy.toSession.action, onClick: c.sendConflict } : undefined}>
            {devCopy.state.conflict(pr.target)}
          </StateLine>
        ) : null}
        {pr.ack ? (
          <StateLine icon="bellSlash" action={{ label: devCopy.action.reactivate, onClick: c.reactivate }}>
            {ackSentence(pr, now)}
          </StateLine>
        ) : null}
        {pr.parked ? (
          <StateLine icon="moon" action={{ label: devCopy.action.resume, onClick: c.resume }}>
            {parkSentence(pr, now)}
          </StateLine>
        ) : null}
      </StateCard>
      {ado ? <Caption icon="building">{devCopy.ado.hostOnly}</Caption> : null}

      <div className="dev-columns">
        {lines.length > 0 ? (
          <DetailSection title={devCopy.detail.news} count={lines.length}>
            <ChangeRows
              lines={lines}
              action={(line, index) => {
                const change = shownChanges[index];
                if (!toSession || line.kind !== 'comment' || line.bot || !change) return null;
                return (
                  <button
                    type="button"
                    className="button button--plain dev-change__action"
                    onClick={() => c.sendComment(change.text)}
                    aria-label={devCopy.toSession.commentLabel(line.headline)}
                  >
                    {devCopy.toSession.action}
                  </button>
                );
              }}
            />
          </DetailSection>
        ) : null}
        <DetailSection
          title={devCopy.detail.ci}
          accessory={<span className={`dev-ci-summary dev-ci-summary--${pr.ci_state}`}>{ciSummary(pr)}</span>}
        >
          {pr.checks.length === 0 ? (
            <p className="dev-card__empty">{devCopy.ci.noChecks}</p>
          ) : (
            <ul className="dev-rows">
              {pr.checks.map((check) => (
                <CheckRow
                  key={check.name}
                  pr={pr}
                  check={check}
                  canRerun={hostOk && check.can_rerun}
                  offline={offline}
                  onRerun={() => c.rerunCheck(check.name)}
                />
              ))}
            </ul>
          )}
        </DetailSection>
      </div>

      <ConversationSection pr={pr} offline={offline} />

      {offersPrFiles() && pr.host === 'github' ? (
        <DetailSection title={devCopy.files.title}>
          <Link to={{ pathname: paths.pr(pr.id), search: '?files=1' }} className="dev-check__link dev-padded">
            <span className="dev-check__text">
              <span className="dev-check__name">{devCopy.files.open}</span>
              <span className="dev-check__state">
                {offersHunkQuestions() && !isFinal(pr.status) ? devCopy.files.openDetailAsk : devCopy.files.openDetail}
              </span>
            </span>
            <span className="dev-check__chevron" aria-hidden="true">
              ›
            </span>
          </Link>
        </DetailSection>
      ) : null}

      {pr.votes.length > 0 ? (
        <DetailSection title={devCopy.detail.votes} count={pr.votes.length}>
          <ul className="dev-rows">
            {pr.votes.map((vote) => (
              <li key={vote.reviewer} className="dev-vote">
                <span className={`dev-vote__mark dev-vote__mark--${voteTone(vote.vote)}`} aria-hidden="true" />
                <span className="dev-vote__who">{vote.reviewer}</span>
                <span className="dev-vote__what">{devCopy.vote[vote.vote] ?? devCopy.vote.unknown}</span>
              </li>
            ))}
          </ul>
        </DetailSection>
      ) : null}

      <DetailSection title={devCopy.detail.description}>
        <Description text={pr.description} full={fullDescription} onToggle={() => setFullDescription((v) => !v)} />
      </DetailSection>

      <DetailSection title={devCopy.detail.infos}>
        <InfoRows
          rows={[
            { label: devCopy.info.branches, value: `${pr.source} → ${pr.target}`, mono: true },
            ...(note ? [{ label: devCopy.info.tracked, value: note }] : []),
            ...(parseInstant(pr.updated) ? [{ label: devCopy.info.updated, value: agoAge(parseInstant(pr.updated)!, now) }] : []),
            ...(parseInstant(pr.checked) ? [{ label: devCopy.info.checked, value: agoAge(parseInstant(pr.checked)!, now) }] : []),
          ]}
        />
      </DetailSection>
    </article>
  );
}

function voteTone(vote: string): 'ok' | 'pending' | 'attention' | 'quiet' {
  if (vote === 'approved' || vote === 'approved with suggestions') return 'ok';
  if (vote === 'waiting for author') return 'pending';
  if (vote === 'rejected' || vote === 'changes requested') return 'attention';
  return 'quiet';
}

function ackSentence(pr: PullRequest, now: Date): string {
  if (!pr.ack) return '';
  const until = parseMoment(pr.ack.until);
  const text = until ? devCopy.state.ackedUntil(shortDate(until.date, now)) : devCopy.state.acked;
  return pr.ack.note ? `${text} · ${pr.ack.note}` : text;
}

function parkSentence(pr: PullRequest, now: Date): string {
  if (!pr.parked) return '';
  const at = parseInstant(pr.parked.at);
  const text = at ? devCopy.state.parkedSince(shortDate(at, now)) : devCopy.state.parked;
  return pr.parked.why ? `${text} · ${pr.parked.why}` : text;
}

function Description({ text, full, onToggle }: { text: string; full: boolean; onToggle: () => void }) {
  if (text.trim() === '') return <p className="dev-card__empty">{devCopy.detail.noDescription}</p>;
  const lines = text.split('\n');
  const shown = full ? text : lines.slice(0, DESCRIPTION_LINES).join('\n');
  return (
    <div className="dev-description">
      <Markdown source={shown} />
      {lines.length > DESCRIPTION_LINES ? (
        <button type="button" className="button button--plain" onClick={onToggle} aria-expanded={full}>
          {full ? devCopy.detail.showLess : devCopy.detail.showAll}
        </button>
      ) : null}
    </div>
  );
}

/** A CI check: mark, name, state and "requise" / "optionnelle"; it opens the check's screen. */
function CheckRow({
  pr,
  check,
  canRerun,
  offline,
  onRerun,
}: {
  pr: PullRequest;
  check: Check;
  canRerun: boolean;
  offline: boolean;
  onRerun: () => void;
}) {
  const failing = check.state === 'failed' || check.state === 'broken';
  return (
    <li className="dev-check">
      <Link
        to={{ pathname: paths.pr(pr.id), search: `?check=${encodeURIComponent(check.name)}` }}
        className="dev-check__link"
        aria-label={`${check.name}, ${checkWord(check.state)}, ${check.required ? devCopy.check.required : devCopy.check.optional}. ${devCopy.check.openSteps(check.name)}`}
      >
        <Mark state={check.state} />
        <span className="dev-check__text">
          <span className="dev-check__name t-mono">{check.name}</span>
          <span className={`dev-check__state${failing ? ' tone-text--attention' : ''}`}>
            {checkWord(check.state)} · {check.required ? devCopy.check.required : devCopy.check.optional}
          </span>
        </span>
        <span className="dev-check__chevron" aria-hidden="true">
          ›
        </span>
      </Link>
      {canRerun ? (
        <button
          type="button"
          className="button dev-check__rerun"
          onClick={onRerun}
          disabled={offline}
          aria-label={devCopy.check.rerunLabel(check.name)}
          title={offline ? commonCopy.state.unavailableOffline : undefined}
        >
          {devCopy.action.rerun}
        </button>
      ) : null}
    </li>
  );
}

/** A PR merged or closed lately: what is left of it. */
export function RecentPRDetail({ pr }: { pr: RecentPR }) {
  const commands = useDevCommands();
  const now = useNow(60_000);
  const ended = parseInstant(pr.ended);
  const talk = useConversation(pr, pr.status === 'closed').data;
  const entries: MenuEntry[] = [
    { label: devCopy.action.copyLink, onSelect: () => void commands.actions.copy(pr.url, devCopy.toast.linkCopied) },
  ];
  if (talk?.can_act && talk.state === 'closed') {
    entries.push('separator', { label: devCopy.conversation.reopen, onSelect: () => commands.recent(pr).reopen(talk.head) });
  }
  return (
    <article className="dev-detail">
      <ActionBar
        title={prRef(pr)}
        primary={{ label: openLabel(pr.host), onClick: () => commands.actions.open(pr.url) }}
        entries={entries}
      />
      <DetailHeader title={pr.title} subtitle={prRef(pr)}>
        <HostChip host={pr.host} />
      </DetailHeader>
      <StateCard status={isMerged(pr.status) ? 'ready' : 'quiet'} sentence={`${statusWordOf(pr.status)}.`}>
        {ended ? <StateLine icon="clock">{agoAge(ended, now)}</StateLine> : null}
      </StateCard>
      <DetailSection title={devCopy.detail.infos}>
        <InfoRows
          rows={[
            { label: devCopy.info.target, value: pr.target, mono: true },
            { label: devCopy.info.reviewed, value: pr.reviewed ? devCopy.info.yes : devCopy.info.no },
          ]}
        />
      </DetailSection>
    </article>
  );
}
