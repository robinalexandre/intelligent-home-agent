/**
 * A PR's CI check (DESIGN §6.3, the native `CheckDetailView`): its state, then, for a GitHub
 * Actions job of the PR's repo, the steps and the failed step's log lines the hub reads on
 * GitHub (`GET /dev/prs/{id}/checks/{name}`, docs/hub-api.md §7.1). Any other check (Azure DevOps, a
 * commit status, another app's) says where its detail is and links to its host.
 */

import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { checkJobQuery, type Check, type CheckJob, type PullRequest } from '../../api/dev';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { offersSessionFeedback } from '../../api/sessionFeedback';
import { paths } from '../../app/links';
import { EmptyState, SkeletonRow, type ItemStatus } from '../../design/components';
import { Icon } from '../../design/Icon';
import { commonCopy, errorMessage } from '../../shared/copy';
import { agoAge, parseInstant } from '../../shared/format';
import { useNow } from '../../shared/hooks';
import {
  ActionBar,
  Caption,
  Chip,
  DetailHeader,
  DetailSection,
  HostChip,
  StateCard,
  StateLine,
  type MenuEntry,
} from './components';
import { useDevCommands } from './commands';
import { devCopy, formatDuration } from './copy';
import { Mark } from './DevIcon';
import { capitalized, checkWord, isFinal, machineLine, prRef, readsJob, safeUrl } from './model';

function status(check: Check, job: CheckJob['job'] | undefined): ItemStatus {
  switch (job?.state) {
    case 'passed':
      return 'ready';
    case 'failed':
      return 'attention';
    case 'running':
    case 'queued':
      return 'running';
    case 'canceled':
    case 'skipped':
      return 'quiet';
    default:
      break;
  }
  switch (check.state) {
    case 'passed':
      return 'ready';
    case 'running':
    case 'queued':
      return 'running';
    case 'failed':
    case 'broken':
    case 'expired':
      return 'attention';
    default:
      return 'quiet';
  }
}

function seconds(from: string | null, to: string | null): number | null {
  const start = parseInstant(from);
  const end = parseInstant(to);
  return start && end ? Math.max(0, (end.getTime() - start.getTime()) / 1000) : null;
}

function sentence(check: Check, job: CheckJob | undefined): string {
  if (job) {
    switch (job.job.state) {
      case 'failed': {
        const step = job.steps.find((s) => s.number === job.failed_step);
        if (step) return devCopy.check.failedAt(step.name);
        break;
      }
      case 'passed': {
        const duration = seconds(job.job.started, job.job.completed);
        if (duration !== null) return devCopy.check.passedIn(formatDuration(duration));
        break;
      }
      case 'running':
      case 'queued':
        return devCopy.check.runningSentence;
      default:
        break;
    }
  }
  return `${capitalized(checkWord(check.state))}.`;
}

function openWord(pr: PullRequest, link: string): string {
  if (pr.host === 'ado') return devCopy.action.openAdo;
  try {
    return new URL(link).host === 'github.com' ? devCopy.action.openGithub : devCopy.action.open;
  } catch {
    return devCopy.action.open;
  }
}

export function CheckDetail({ pr, check }: { pr: PullRequest; check: Check }) {
  const commands = useDevCommands();
  const now = useNow(30_000);
  const reads = readsJob(pr, check);
  const query = useQuery({ ...checkJobQuery(hub, pr.id, check.name, check.state), enabled: reads });
  const job = query.data;
  const link = safeUrl(job?.job.url ?? check.link);
  const completed = parseInstant(job?.job.completed);
  const notGithub = isHubError(query.error, 'not_github');
  const offline = isHubError(query.error, 'offline') || isHubError(query.error, 'timeout');
  const c = commands.pr(pr);
  const failedCheck = check.state === 'failed' || check.state === 'broken' || check.state === 'expired';
  const toSession = offersSessionFeedback() && failedCheck && !isFinal(pr.status);

  const entries: MenuEntry[] = link
    ? [
        { label: devCopy.action.openBrowser, onSelect: () => commands.actions.open(link), hint: 'O' },
        { label: devCopy.action.copyLink, onSelect: () => void commands.actions.copy(link, devCopy.toast.linkCopied) },
      ]
    : [];
  if (toSession) {
    if (entries.length > 0) entries.push('separator');
    entries.push({ label: devCopy.toSession.menuCi, onSelect: () => c.sendCi(check.name) });
  }

  return (
    <article className="dev-detail">
      <ActionBar
        title={check.name}
        primary={link ? { label: openWord(pr, link), onClick: () => commands.actions.open(link) } : null}
        entries={entries}
      />
      <Link to={paths.pr(pr.id)} className="button button--plain dev-back">
        <Icon name="back" size={14} />
        {devCopy.check.backTo(prRef(pr))}
      </Link>
      <DetailHeader title={check.name} titleLang={undefined} subtitle={prRef(pr)}>
        <HostChip host={pr.host} />
        <Chip>{check.required ? devCopy.check.required : devCopy.check.optional}</Chip>
      </DetailHeader>
      <StateCard status={status(check, job?.job)} sentence={sentence(check, job)}>
        {completed ? <StateLine icon="clock">{devCopy.check.ended(agoAge(completed, now))}</StateLine> : null}
        {reads && job && offline ? <StateLine icon="dot">{devCopy.check.offlineCached}</StateLine> : null}
        {toSession ? (
          <StateLine icon="code" action={{ label: devCopy.toSession.action, onClick: () => c.sendCi(check.name) }}>
            {devCopy.toSession.checkLine}
          </StateLine>
        ) : null}
      </StateCard>

      {!reads || (notGithub && !job) ? (
        <HostOnly pr={pr} check={check} />
      ) : job ? (
        <>
          <Steps job={job} />
          <Log job={job} onCopy={(text) => void commands.actions.copy(text, devCopy.toast.logCopied)} />
        </>
      ) : query.error ? (
        <DetailSection title={devCopy.detail.steps}>
          <EmptyState action={{ label: commonCopy.retry, onClick: () => void query.refetch() }}>
            {offline ? devCopy.check.offline : isHubError(query.error) ? errorMessage(query.error) : commonCopy.error.unknown}
          </EmptyState>
        </DetailSection>
      ) : (
        <DetailSection title={devCopy.detail.steps}>
          <ul className="list-section__rows" aria-busy="true" aria-label={devCopy.check.loading}>
            {[0, 1, 2, 3].map((seed) => (
              <SkeletonRow key={seed} seed={seed} />
            ))}
          </ul>
        </DetailSection>
      )}
    </article>
  );
}

function Steps({ job }: { job: CheckJob }) {
  if (job.steps.length === 0) {
    const running = job.job.state === 'running' || job.job.state === 'queued';
    return (
      <DetailSection title={devCopy.detail.steps}>
        <p className="dev-card__empty">{running ? devCopy.check.stepsComing : devCopy.check.noSteps}</p>
      </DetailSection>
    );
  }
  return (
    <DetailSection title={devCopy.detail.steps} count={job.steps.length}>
      <ol className="dev-rows dev-steps">
        {job.steps.map((step) => {
          const failed = step.number === job.failed_step;
          const duration = seconds(step.started, step.completed);
          return (
            <li key={step.number} className={`dev-step${failed ? ' is-failed' : ''}`} aria-current={failed ? 'step' : undefined}>
              <Mark state={step.state} />
              <span className="dev-step__text">
                <span className="dev-step__name t-mono">{step.name}</span>
                {step.state !== 'passed' ? (
                  <span className={`dev-step__state${failed ? ' tone-text--attention' : ''}`}>
                    {devCopy.step[step.state] ?? devCopy.step.unknown}
                  </span>
                ) : null}
              </span>
              {duration !== null ? <span className="dev-step__duration t-caption">{formatDuration(duration)}</span> : null}
            </li>
          );
        })}
      </ol>
    </DetailSection>
  );
}

function Log({ job, onCopy }: { job: CheckJob; onCopy: (text: string) => void }) {
  const log = job.log;
  if (log && log.text !== '') {
    const step = job.steps.find((s) => s.number === log.step);
    return (
      <DetailSection
        title={devCopy.check.log}
        bare
        accessory={
          <button type="button" className="button button--plain dev-copy" onClick={() => onCopy(log.text)}>
            {devCopy.check.copyLog}
          </button>
        }
      >
        <p className="dev-log__title">{step ? devCopy.check.logStep(step.name) : devCopy.check.logTail}</p>
        <pre className="dev-log" tabIndex={0} aria-label={devCopy.check.logLabel(log.lines)}>
          {log.text}
        </pre>
        {log.truncated ? <p className="field__help">{devCopy.check.logTruncated}</p> : null}
      </DetailSection>
    );
  }
  if (job.log_error) {
    return (
      <DetailSection title={devCopy.check.log}>
        <p className="dev-card__empty">{devCopy.check.logUnavailable}</p>
      </DetailSection>
    );
  }
  return null;
}

function HostOnly({ pr, check }: { pr: PullRequest; check: Check }) {
  const lines = pr.changes.filter((c) => c.kind === 'check' && c.text.startsWith(check.name)).map((c) => machineLine(c.text));
  return (
    <>
      {lines.length > 0 ? (
        <DetailSection title={devCopy.detail.news} count={lines.length}>
          <ul className="dev-rows">
            {lines.map((line) => (
              <li key={line} className="dev-change__detail t-mono dev-padded">
                {line}
              </li>
            ))}
          </ul>
        </DetailSection>
      ) : null}
      <Caption icon={pr.host === 'ado' ? 'building' : 'dot'}>
        {pr.host === 'ado' ? devCopy.check.adoHostOnly : devCopy.check.notActions}
      </Caption>
    </>
  );
}
