/**
 * The details of a review request, a pipeline run and an issue (DESIGN §6.4), as the native
 * `ReviewViews`, `PipelineViews` and `IssueViews`.
 */

import { useQuery } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { buildQuery, type Build, type BuildStep, type Issue, type ReviewRequest } from '../../api/dev';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { offersSessionFeedback } from '../../api/sessionFeedback';
import { SkeletonRow } from '../../design/components';
import { commonCopy, errorMessage } from '../../shared/copy';
import { agoAge, clock, parseInstant, parseMoment, shortDate } from '../../shared/format';
import { useNow, useOnline } from '../../shared/hooks';
import {
  ActionBar,
  Caption,
  ChangeRows,
  Chip,
  DetailHeader,
  DetailSection,
  HostChip,
  IndeterminateBar,
  InfoRows,
  StateCard,
  StateLine,
  type MenuEntry,
} from './components';
import { useDevCommands } from './commands';
import { devCopy } from './copy';
import { DevIcon, Mark } from './DevIcon';
import {
  READ_AFTER_MS,
  capitalized,
  changeLine,
  groupByRepo,
  isRunning,
  issueRef,
  issueStateWord,
  issueStatus,
  openLabel,
  prRef,
  runDuration,
  runStatus,
  runTitle,
  runWord,
  triggerWord,
} from './model';
import { useDev } from './useDev';

// --- Review request ---------------------------------------------------------------------------

export function ReviewDetail({ review }: { review: ReviewRequest }) {
  const commands = useDevCommands();
  const online = useOnline();
  const query = useDev();
  const now = useNow(60_000);
  const c = commands.review(review);
  const canApprove = review.host_actions && review.host !== 'ado';
  const offline = !online || query.data?.offline === true;
  const updated = parseInstant(review.updated);

  return (
    <article className="dev-detail">
      <ActionBar
        title={prRef(review)}
        primary={
          canApprove
            ? { label: devCopy.action.approve, onClick: c.approve, prominent: true, disabled: offline }
            : { label: openLabel(review.host), onClick: c.open }
        }
        entries={[
          { label: openLabel(review.host, 'menu'), onSelect: c.open, hint: 'O' },
          { label: devCopy.action.copyLink, onSelect: c.copyLink },
        ]}
      />
      <DetailHeader title={review.title} subtitle={prRef(review)}>
        <HostChip host={review.host} />
        {review.author ? <Chip icon="person">{devCopy.review.by(review.author)}</Chip> : null}
      </DetailHeader>
      <StateCard status="waiting" sentence={devCopy.review.sentence}>
        {updated ? <StateLine icon="clock">{devCopy.review.updated(agoAge(updated, now))}</StateLine> : null}
        {review.host === 'ado' ? <StateLine icon="building">{devCopy.ado.hostOnly}</StateLine> : null}
      </StateCard>
      <DetailSection title={devCopy.review.next}>
        <ul className="dev-rows">
          <li>
            <button type="button" className="dev-next" onClick={() => c.track(true)}>
              <DevIcon name="seal" size={16} />
              <span>
                <span className="dev-next__title">{devCopy.action.track}</span>
                <span className="dev-next__detail">{devCopy.review.trackDetail}</span>
              </span>
            </button>
          </li>
          <li>
            <button type="button" className="dev-next" onClick={c.delegate}>
              <DevIcon name="sparkles" size={16} />
              <span>
                <span className="dev-next__title">{devCopy.action.delegateReview}</span>
                <span className="dev-next__detail">{devCopy.review.delegateDetail}</span>
              </span>
            </button>
          </li>
        </ul>
      </DetailSection>
    </article>
  );
}

// --- Pipeline run -----------------------------------------------------------------------------

export function RunDetail({ run }: { run: Build }) {
  const commands = useDevCommands();
  const online = useOnline();
  const list = useDev();
  const now = useNow(run.status === 'running' ? 1000 : 60_000);
  const steps = useQuery(buildQuery(hub, run.id));
  const c = commands.run(run);
  const title = runTitle(run);
  const offline = !online || list.data?.offline === true;
  const canRerun = run.host === 'github' && !isRunning(run.status);
  const duration = runDuration(run, now);
  const started = parseInstant(run.started);
  const seen = run.stale ? parseInstant(run.ended ?? run.started) : null;

  const entries: MenuEntry[] = [];
  if (run.status === 'failed' && !run.ack) {
    entries.push({ label: devCopy.action.ack, onSelect: c.acknowledge, hint: 'A' });
    entries.push({ label: devCopy.action.ackOptions, onSelect: c.acknowledgeOptions });
  }
  if (run.ack) entries.push({ label: devCopy.action.reactivate, onSelect: c.reactivate });
  const toSession = offersSessionFeedback() && (run.status === 'failed' || run.status === 'partially succeeded');
  if (toSession) entries.push({ label: devCopy.toSession.menuCi, onSelect: c.sendCi });
  entries.push(
    { label: devCopy.action.diagnose, onSelect: c.diagnose },
    'separator',
    { label: openLabel(run.host, 'menu'), onSelect: c.open, hint: 'O' },
    { label: devCopy.action.copyLink, onSelect: c.copyLink },
  );

  const sentence =
    run.status === 'running' && duration ? devCopy.runRunningSentence(duration) : `${capitalized(runWord(run.status))}.`;

  return (
    <article className="dev-detail">
      <ActionBar
        title={title}
        primary={
          canRerun
            ? {
                label: devCopy.action.rerun,
                onClick: c.rerun,
                prominent: true,
                disabled: offline,
                title: offline ? commonCopy.state.unavailableOffline : undefined,
              }
            : { label: openLabel(run.host), onClick: c.open }
        }
        entries={entries}
      />
      <DetailHeader title={run.pipeline} titleLang={undefined} subtitle={`${run.repo} · ${run.number}`}>
        <HostChip host={run.host} />
        <Chip>{triggerWord(run.trigger)}</Chip>
      </DetailHeader>
      <StateCard status={runStatus(run)} sentence={sentence} asLastSeen={run.stale}>
        {run.status === 'running' ? <IndeterminateBar /> : null}
        {offline && canRerun ? <StateLine icon="dot">{devCopy.runRerunOffline}</StateLine> : null}
        {seen ? <StateLine icon="clock">{devCopy.runLastSeen(clock(seen))}</StateLine> : null}
        {toSession ? (
          <StateLine icon="code" action={{ label: devCopy.toSession.action, onClick: c.sendCi }}>
            {devCopy.toSession.runLine}
          </StateLine>
        ) : null}
        {run.ack ? (
          <StateLine icon="bellSlash" action={{ label: devCopy.action.reactivate, onClick: c.reactivate }}>
            {runAckSentence(run, now)}
          </StateLine>
        ) : null}
      </StateCard>
      <DetailSection title={devCopy.detail.infos}>
        <InfoRows
          rows={[
            { label: devCopy.info.pipeline, value: run.pipeline },
            { label: devCopy.info.branch, value: run.branch, mono: true },
            { label: devCopy.info.trigger, value: triggerWord(run.trigger) },
            ...(run.commit ? [{ label: devCopy.info.commit, value: run.commit }] : []),
            ...(duration ? [{ label: devCopy.info.duration, value: duration }] : []),
            ...(started ? [{ label: devCopy.info.started, value: agoAge(started, now) }] : []),
            ...(run.requested_by ? [{ label: devCopy.info.requestedBy, value: run.requested_by }] : []),
          ]}
        />
      </DetailSection>
      <DetailSection title={devCopy.detail.steps}>
        {steps.data ? (
          !steps.data.steps_available && steps.data.steps.length === 0 ? (
            <p className="dev-card__empty">{emptySteps(steps.data.build)}</p>
          ) : steps.data.steps.length === 0 ? (
            <p className="dev-card__empty">{devCopy.steps.unavailable}</p>
          ) : (
            <RunSteps steps={steps.data.steps} />
          )
        ) : steps.error ? (
          <p className="dev-card__empty">{isHubError(steps.error) ? errorMessage(steps.error) : commonCopy.error.unknown}</p>
        ) : (
          <ul className="list-section__rows" aria-busy="true">
            {[0, 1, 2].map((seed) => (
              <SkeletonRow key={seed} seed={seed} />
            ))}
          </ul>
        )}
      </DetailSection>
      {run.host === 'ado' ? <Caption icon="building">{devCopy.ado.runHostOnly}</Caption> : null}
    </article>
  );
}

/** A GitHub run's steps show as soon as it starts; an Azure DevOps one's once it ended. */
function emptySteps(run: Build): string {
  if (!isRunning(run.status)) return devCopy.steps.unavailable;
  return run.host === 'github' ? devCopy.steps.starting : devCopy.steps.running;
}

function runAckSentence(run: Build, now: Date): string {
  if (!run.ack) return '';
  const until = parseMoment(run.ack.until);
  const text = until ? devCopy.state.runAckedUntil(shortDate(until.date, now)) : devCopy.state.runAcked;
  return run.ack.note ? `${text} · ${run.ack.note}` : text;
}

function RunSteps({ steps }: { steps: BuildStep[] }) {
  const [folded, setFolded] = useState<Set<string>>(new Set());
  const [opened, setOpened] = useState<Set<string>>(new Set());
  return (
    <div className="dev-jobs">
      {groupByRepo(steps, (step) => step.job).map((group) => (
        <div key={group.repo} className="dev-job">
          <p className="dev-job__name t-mono">{group.repo}</p>
          <ul className="dev-rows">
            {group.items.map((step) => {
              const id = `${step.job}/${step.name}`;
              const open = step.errors.length > 0 && (step.state === 'failed' ? !folded.has(id) : opened.has(id));
              const toggle = () => {
                const flip = (set: Set<string>) => {
                  const next = new Set(set);
                  if (next.has(id)) next.delete(id);
                  else next.add(id);
                  return next;
                };
                if (step.state === 'failed') setFolded(flip);
                else setOpened(flip);
              };
              const line = (
                <>
                  <Mark state={step.state} />
                  <span className="dev-step__name t-mono">{step.name}</span>
                  <span className={`dev-step__state${step.state === 'failed' ? ' tone-text--attention' : ''}`}>
                    {devCopy.step[step.state] ?? devCopy.step.unknown}
                  </span>
                </>
              );
              return (
                <li key={id} className="dev-run-step">
                  {step.errors.length > 0 ? (
                    <button type="button" className="dev-run-step__line" aria-expanded={open} onClick={toggle}>
                      {line}
                    </button>
                  ) : (
                    <div className="dev-run-step__line">{line}</div>
                  )}
                  {open ? (
                    <div className="dev-run-step__errors">
                      <p className="dev-log__title">{devCopy.steps.failedLines}</p>
                      {step.errors.map((error, index) => (
                        <p key={index} className="t-mono">
                          {error}
                        </p>
                      ))}
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </div>
  );
}

// --- Issue ------------------------------------------------------------------------------------

export function IssueDetail({ issue }: { issue: Issue }) {
  const commands = useDevCommands();
  const now = useNow(60_000);
  const c = commands.issue(issue);
  const [shown] = useState(() => issue.changes);
  const markRead = useRef(c.markRead);
  markRead.current = c.markRead;
  const unread = issue.unread > 0;
  useEffect(() => {
    if (!unread) return;
    const timer = window.setTimeout(() => markRead.current(true), READ_AFTER_MS);
    return () => window.clearTimeout(timer);
  }, [unread]);

  const state = capitalized(issueStateWord(issue));
  const updated = parseInstant(issue.updated);
  const closed = parseInstant(issue.closed);
  const entries: MenuEntry[] = [];
  if (issue.unread > 0) entries.push({ label: devCopy.action.read, onSelect: () => c.markRead(), hint: 'E' });
  entries.push(
    { label: devCopy.action.copyLink, onSelect: c.copyLink },
    'separator',
    { label: devCopy.action.stopWatching, onSelect: () => c.stopWatching(true), destructive: true, hint: 'Ctrl ⌫' },
  );

  return (
    <article className="dev-detail">
      <ActionBar title={issueRef(issue)} primary={{ label: devCopy.action.openGithub, onClick: c.open }} entries={entries} />
      <DetailHeader title={issue.title} subtitle={issueRef(issue)}>
        <Chip tone={issue.state === 'open' ? 'ok' : 'neutral'} icon={issue.state === 'open' ? 'dot' : 'passed'}>
          {issueStateWord(issue)}
        </Chip>
        {issue.labels.map((label) => (
          <Chip key={label} icon="tag">
            {label}
          </Chip>
        ))}
      </DetailHeader>
      <StateCard status={issueStatus(issue)} sentence={issue.unread > 0 ? devCopy.issue.sentenceUpdated(state) : `${state}.`}>
        {issue.author ? <StateLine icon="person">{devCopy.issue.by(issue.author)}</StateLine> : null}
        {updated ? <StateLine icon="clock">{devCopy.issue.updated(agoAge(updated, now))}</StateLine> : null}
      </StateCard>
      {shown.length > 0 ? (
        <DetailSection title={devCopy.detail.news} count={shown.length}>
          <ChangeRows lines={shown.map((change) => changeLine(change, [], true))} />
        </DetailSection>
      ) : null}
      <DetailSection title={devCopy.detail.infos}>
        <InfoRows
          rows={[
            { label: devCopy.info.repo, value: `${issue.owner}/${issue.repo}`, mono: true },
            { label: devCopy.info.comments, value: String(issue.comments) },
            ...(closed ? [{ label: devCopy.info.closed, value: agoAge(closed, now) }] : []),
          ]}
        />
      </DetailSection>
    </article>
  );
}
