/**
 * The four Dev lists (DESIGN §6.2, §6.4): Pull requests in their sections with filters,
 * Revues demandées, Pipelines and Issues, grouped by repo. Each sits in `ListFrame`: skeletons
 * on a first load, the failure and offline states, stale-source banners, one freshness chip
 * per host at the foot.
 */

import { useState, type ReactNode } from 'react';
import { useLocation } from 'react-router';
import type { Build, Deployment, DevActivity, Issue, PullRequest, RecentPR, ReviewRequest } from '../../api/dev';
import { isHubError } from '../../api/errors';
import type { Host } from '../../api/types';
import { paths } from '../../app/links';
import { Banner, EmptyState, FreshnessChip, ItemRow, SkeletonRow, type ContextPart } from '../../design/components';
import { Icon } from '../../design/Icon';
import { commonCopy, errorMessage } from '../../shared/copy';
import { bannerText } from '../../shared/freshness';
import { hostCapsules, hostLabel } from '../../shared/hosts';
import { clock, compactAge, parseInstant } from '../../shared/format';
import { useNow } from '../../shared/hooks';
import { FollowedReposLink } from '../repos/entry';
import { IndeterminateBar, Menu, type MenuEntry } from './components';
import { useDevCommands } from './commands';
import { devCopy } from './copy';
import { DevIcon } from './DevIcon';
import {
  changeLine,
  COLLAPSED_BY_DEFAULT,
  adoAsLastSeen,
  filterActive,
  groupByRepo,
  hostFreshness,
  hostsOf,
  isFinal,
  isMerged,
  issueStateWord,
  issueStatus,
  NO_FILTER,
  partTone,
  prContext,
  prSections,
  prStatus,
  repos,
  runDuration,
  runStatus,
  runWord,
  statusWordOf,
  triggerWord,
  type PRFilter,
  type PRListItem,
  type PRSectionId,
} from './model';
import { deploymentTitle, reviewersLine, useDeployments } from './Deployments';
import { useDev } from './useDev';

export type ListKind = 'pr' | 'review' | 'run' | 'issue';

const COLLAPSE_KEY = 'lineup.dev.prs.collapsed';

function readCollapsed(): Set<PRSectionId> {
  try {
    const value = window.localStorage.getItem(COLLAPSE_KEY);
    if (value !== null) return new Set(value.split(',').filter(Boolean) as PRSectionId[]);
  } catch {
    // Not remembered: the default folding applies.
  }
  return new Set(COLLAPSED_BY_DEFAULT);
}

function writeCollapsed(sections: Set<PRSectionId>): void {
  try {
    window.localStorage.setItem(COLLAPSE_KEY, [...sections].sort().join(','));
  } catch {
    // Kept for this window only.
  }
}

// --- Frame ----------------------------------------------------------------------------------

function ListFrame({
  title,
  hosts,
  isEmpty,
  empty,
  toolbar,
  children,
}: {
  title: string;
  hosts: (activity: DevActivity) => Host[];
  isEmpty: (activity: DevActivity) => boolean;
  empty: (activity: DevActivity) => ReactNode;
  toolbar?: (activity: DevActivity) => ReactNode;
  children: (activity: DevActivity, now: Date) => ReactNode;
}) {
  const query = useDev();
  const now = useNow(30_000);
  const location = useLocation();
  const activity = query.data?.data;
  const retry = () => void query.refetch();

  const head = (
    <div className="dev-list__head">
      <h1 className="t-title2">{title}</h1>
      <div className="dev-list__tools">
        {activity && toolbar ? toolbar(activity) : null}
        <FollowedReposLink back={{ to: location.pathname, label: title }} />
      </div>
    </div>
  );

  if (!activity) {
    if (query.error) {
      const offline = isHubError(query.error, 'offline');
      return (
        <div className="dev-list">
          {head}
          <EmptyState action={{ label: commonCopy.retry, onClick: retry }}>
            {offline ? commonCopy.state.offlineEmpty : isHubError(query.error) ? errorMessage(query.error) : commonCopy.error.unknown}
          </EmptyState>
        </div>
      );
    }
    return (
      <div className="dev-list" aria-busy="true">
        {head}
        <ul className="list-section__rows" aria-label={commonCopy.loading}>
          {[0, 1, 2, 3, 4].map((seed) => (
            <SkeletonRow key={seed} seed={seed} />
          ))}
        </ul>
      </div>
    );
  }

  const shownHosts = hosts(activity);
  const late = shownHosts.map((host) => hostFreshness(activity, host)).filter((f) => bannerText(f, now) !== null);
  const failure = query.error && isHubError(query.error) && query.error.code !== 'offline' ? query.error : null;

  return (
    <div className="dev-list" data-list>
      {head}
      {failure || late.length > 0 ? (
        <div className="dev-list__banners">
          {failure ? (
            <Banner tone="red" icon="warning" action={{ label: commonCopy.retry, onClick: retry }}>
              {errorMessage(failure, { dataFrom: clock(new Date(query.dataUpdatedAt)) })}
            </Banner>
          ) : null}
          {late.map((f) => (
            <Banner
              key={f.source}
              tone="amber"
              icon="warning"
              action={f.source === 'ado' ? undefined : { label: commonCopy.retry, onClick: retry }}
            >
              {bannerText(f, now)}
            </Banner>
          ))}
        </div>
      ) : null}
      {isEmpty(activity) ? empty(activity) : children(activity, now)}
      {shownHosts.length > 0 ? (
        <footer className="dev-list__foot">
          {shownHosts.map((host) => (
            <FreshnessChip key={host} freshness={hostFreshness(activity, host)} now={now} />
          ))}
        </footer>
      ) : null}
    </div>
  );
}

/** A row dimmed (acked, parked, final) or indented under the PR it is stacked on. */
function Frame({ dimmed = false, indent = false, children }: { dimmed?: boolean; indent?: boolean; children: ReactNode }) {
  if (!dimmed && !indent) return <>{children}</>;
  return (
    <li className={`dev-frame${dimmed ? ' is-dimmed' : ''}${indent ? ' is-indented' : ''}`}>
      {indent ? (
        <span className="dev-frame__stack" aria-hidden="true">
          <DevIcon name="stacked" size={13} />
        </span>
      ) : null}
      <ul className="dev-frame__rows">{children}</ul>
    </li>
  );
}

function RepoHeader({ repo, children }: { repo: string; children?: ReactNode }) {
  return (
    <li className="dev-repo">
      <span className="dev-repo__name t-mono" aria-label={devCopy.repoLabel(repo)}>
        {repo}
      </span>
      {children}
    </li>
  );
}

// --- Rows -----------------------------------------------------------------------------------

export function PullRequestRow({
  pr,
  now,
  asLastSeen,
  indent,
  selected,
}: {
  pr: PullRequest;
  now: Date;
  asLastSeen: boolean;
  indent: boolean;
  selected: boolean;
}) {
  const updated = parseInstant(pr.updated);
  return (
    <Frame dimmed={pr.ack !== null || pr.parked !== null || isFinal(pr.status)} indent={indent}>
      <ItemRow
        to={paths.pr(pr.id)}
        title={pr.title}
        titleLang="en"
        status={prStatus(pr)}
        asLastSeen={asLastSeen && pr.host === 'ado'}
        context={prContext(pr, now, { indent })}
        trailing={updated ? compactAge(updated, now) : null}
        unread={pr.unread > 0}
        unreadFeminine
        capsules={hostCapsules(pr.host)}
        selected={selected}
      >
        {pr.parked?.why ? <span className="dev-row__detail">{pr.parked.why}</span> : null}
      </ItemRow>
    </Frame>
  );
}

function ReviewRow({
  review,
  now,
  asLastSeen,
  selected,
  fromPrList,
}: {
  review: ReviewRequest;
  now: Date;
  asLastSeen: boolean;
  selected: boolean;
  fromPrList: boolean;
}) {
  const updated = parseInstant(review.updated);
  return (
    <ItemRow
      to={paths.review(review.id)}
      linkState={fromPrList ? { list: 'pr' } : undefined}
      title={review.title}
      titleLang="en"
      status="waiting"
      asLastSeen={asLastSeen && review.host === 'ado'}
      context={[
        { text: `#${review.number}`, mono: true },
        { text: review.author },
        { text: devCopy.review.waiting, tone: 'pending' },
      ]}
      trailing={updated ? compactAge(updated, now) : null}
      capsules={hostCapsules(review.host)}
      selected={selected}
    />
  );
}

function RecentRow({ pr, now, selected }: { pr: RecentPR; now: Date; selected: boolean }) {
  const ended = parseInstant(pr.ended);
  return (
    <Frame dimmed>
      <ItemRow
        to={paths.pr(pr.id)}
        title={pr.title}
        titleLang="en"
        status={isMerged(pr.status) ? 'ready' : 'quiet'}
        context={[
          { text: `#${pr.number}`, mono: true },
          { text: statusWordOf(pr.status) },
          { text: pr.target, mono: true },
        ]}
        trailing={ended ? compactAge(ended, now) : null}
        capsules={hostCapsules(pr.host)}
        selected={selected}
      />
    </Frame>
  );
}

function RunRow({ run, now, selected }: { run: Build; now: Date; selected: boolean }) {
  const live = useNow(run.status === 'running' ? 1000 : 60_000);
  const at = parseInstant(run.ended ?? run.started ?? run.queued);
  const status = runStatus(run);
  const context: ContextPart[] = [{ text: run.branch, mono: true }, { text: triggerWord(run.trigger) }];
  if (run.ack) {
    context.push({ text: devCopy.runAcked });
  } else {
    const tone = partTone(status);
    context.push(tone ? { text: runWord(run.status), tone } : { text: runWord(run.status) });
  }
  const duration = runDuration(run, run.status === 'running' ? live : now);
  if (duration) context.push({ text: duration });
  if (run.commit) context.push({ text: run.commit });
  const seen = run.stale ? parseInstant(run.ended ?? run.started) : null;
  return (
    <Frame dimmed={run.ack !== null}>
      <ItemRow
        to={paths.run(run.id)}
        title={run.pipeline}
        status={status}
        asLastSeen={run.stale}
        context={context}
        trailing={at ? compactAge(at, now) : null}
        capsules={hostCapsules(run.host)}
        selected={selected}
      >
        {seen ? <span className="dev-row__detail">{devCopy.runLastSeen(clock(seen))}</span> : null}
        {run.status === 'running' ? <IndeterminateBar /> : null}
      </ItemRow>
    </Frame>
  );
}

function IssueRow({ issue, now, selected }: { issue: Issue; now: Date; selected: boolean }) {
  const updated = parseInstant(issue.updated);
  const latest = issue.unread > 0 && issue.changes[0] ? changeLine(issue.changes[0], [], true) : null;
  const context: ContextPart[] = [{ text: `#${issue.number}`, mono: true }];
  if (latest) context.push({ text: latest.headline });
  if (issue.state === 'closed' && latest?.tellsState !== true) context.push({ text: issueStateWord(issue) });
  context.push({ text: devCopy.issue.comments(issue.comments) });
  return (
    <Frame dimmed={issue.state === 'closed'}>
      <ItemRow
        to={paths.issue(issue.id)}
        title={issue.title}
        titleLang="en"
        status={issueStatus(issue)}
        context={context}
        trailing={updated ? compactAge(updated, now) : null}
        unread={issue.unread > 0}
        unreadFeminine
        capsules={issue.labels}
        selected={selected}
      />
    </Frame>
  );
}

// --- Pull requests --------------------------------------------------------------------------

function FilterMenu({
  filter,
  onChange,
  repoNames,
  hosts,
}: {
  filter: PRFilter;
  onChange: (f: PRFilter) => void;
  repoNames: string[];
  hosts: Host[];
}) {
  // GitLab is offered only once one of its rows is there: most setups never have one.
  const choices: Host[] = ['github', ...(hosts.includes('gitlab') ? (['gitlab'] as Host[]) : []), 'ado'];
  const entries: MenuEntry[] = [
    { label: devCopy.filter.allHosts, checked: filter.host === null, onSelect: () => onChange({ ...filter, host: null }) },
    ...choices.map((host) => ({ label: hostLabel(host), checked: filter.host === host, onSelect: () => onChange({ ...filter, host }) })),
    'separator',
    { label: devCopy.filter.allRepos, checked: filter.repo === null, onSelect: () => onChange({ ...filter, repo: null }) },
    ...repoNames.map((repo) => ({ label: repo, checked: filter.repo === repo, onSelect: () => onChange({ ...filter, repo }) })),
    'separator',
    { label: devCopy.filter.unread, checked: filter.unreadOnly, onSelect: () => onChange({ ...filter, unreadOnly: !filter.unreadOnly }) },
  ];
  if (filterActive(filter)) entries.push('separator', { label: devCopy.filter.clear, onSelect: () => onChange(NO_FILTER) });
  return (
    <Menu
      label={devCopy.filter.title}
      value={filterActive(filter) ? devCopy.filter.active : undefined}
      icon="filter"
      entries={entries}
    />
  );
}

export function PullRequestList({ selectedId }: { selectedId: string | null }) {
  const [filter, setFilter] = useState<PRFilter>(NO_FILTER);
  const [collapsed, setCollapsed] = useState<Set<PRSectionId>>(readCollapsed);

  const toggle = (id: PRSectionId) =>
    setCollapsed((old) => {
      const next = new Set(old);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      writeCollapsed(next);
      return next;
    });

  return (
    <ListFrame
      title={devCopy.pullRequests}
      hosts={(activity) => hostsOf([...activity.prs, ...activity.reviews])}
      isEmpty={(activity) => prSections(activity, filter).length === 0}
      toolbar={(activity) => (
        <FilterMenu
          filter={filter}
          onChange={setFilter}
          repoNames={repos(activity)}
          hosts={hostsOf([...activity.prs, ...activity.reviews])}
        />
      )}
      empty={(activity) =>
        activity.prs.length === 0 && activity.reviews.length === 0 ? (
          <EmptyState>
            {devCopy.empty.prs}
            <br />
            <span className="t-subheadline">{devCopy.empty.prsDetail}</span>
          </EmptyState>
        ) : (
          <EmptyState action={{ label: devCopy.filter.clear, onClick: () => setFilter(NO_FILTER) }}>{devCopy.empty.filtered}</EmptyState>
        )
      }
    >
      {(activity, now) => {
        const lastSeen = adoAsLastSeen(activity, now);
        return prSections(activity, filter).map((section) => {
          const isCollapsed = collapsed.has(section.id);
          const title = devCopy.section[section.id];
          const headingId = `dev-section-${section.id}`;
          return (
            <section key={section.id} className="list-section dev-section-list" aria-labelledby={headingId}>
              <h2 className="list-section__title">
                <button
                  type="button"
                  className="dev-fold"
                  id={headingId}
                  aria-expanded={!isCollapsed}
                  onClick={() => toggle(section.id)}
                >
                  <span className="t-section-header dev-fold__title">{devCopy.section.header(title, section.count)}</span>
                  {section.id === 'ready' && section.mergeable > 0 ? (
                    <span className="dev-fold__note tone-text--ok">{devCopy.section.readyCount(section.mergeable)}</span>
                  ) : null}
                  <Icon name={isCollapsed ? 'chevronRight' : 'chevronDown'} size={11} />
                </button>
              </h2>
              {isCollapsed ? null : (
                <ul className="list-section__rows">
                  {section.groups.map((group) => (
                    <PRGroupRows
                      key={group.repo}
                      repo={group.repo}
                      items={group.items}
                      now={now}
                      lastSeen={lastSeen}
                      selectedId={selectedId}
                    />
                  ))}
                </ul>
              )}
            </section>
          );
        });
      }}
    </ListFrame>
  );
}

function PRGroupRows({
  repo,
  items,
  now,
  lastSeen,
  selectedId,
}: {
  repo: string;
  items: PRListItem[];
  now: Date;
  lastSeen: boolean;
  selectedId: string | null;
}) {
  return (
    <>
      <RepoHeader repo={repo} />
      {items.map((item) => {
        switch (item.kind) {
          case 'pr':
            return (
              <PullRequestRow
                key={item.id}
                pr={item.pr}
                now={now}
                asLastSeen={lastSeen}
                indent={items.some((other) => other.number === item.pr.after)}
                selected={selectedId === item.id}
              />
            );
          case 'review':
            return (
              <ReviewRow
                key={`review-${item.id}`}
                review={item.review}
                now={now}
                asLastSeen={lastSeen}
                selected={selectedId === item.id}
                fromPrList
              />
            );
          case 'recent':
            return <RecentRow key={`recent-${item.id}`} pr={item.recent} now={now} selected={selectedId === item.id} />;
        }
      })}
    </>
  );
}

// --- Revues demandées, Pipelines, Issues ------------------------------------------------------

export function ReviewList({ selectedId }: { selectedId: string | null }) {
  return (
    <ListFrame
      title={devCopy.reviews}
      hosts={(activity) => hostsOf(activity.reviews)}
      isEmpty={(activity) => activity.reviews.length === 0}
      empty={() => <EmptyState>{devCopy.empty.reviews}</EmptyState>}
    >
      {(activity, now) => (
        <ul className="list-section__rows">
          {groupByRepo(activity.reviews, (r) => r.repo).map((group) => (
            <GroupRows key={group.repo} repo={group.repo}>
              {group.items.map((review) => (
                <ReviewRow
                  key={review.id}
                  review={review}
                  now={now}
                  asLastSeen={adoAsLastSeen(activity, now)}
                  selected={selectedId === review.id}
                  fromPrList={false}
                />
              ))}
            </GroupRows>
          ))}
        </ul>
      )}
    </ListFrame>
  );
}

function GroupRows({ repo, header, children }: { repo: string; header?: ReactNode; children: ReactNode }) {
  return (
    <>
      <RepoHeader repo={repo}>{header}</RepoHeader>
      {children}
    </>
  );
}

function DeploymentRow({ item, now, selected }: { item: Deployment; now: Date; selected: boolean }) {
  const at = parseInstant(item.created);
  const envs = item.environments.map((env) => env.name).join(', ');
  const context: ContextPart[] = [
    ...(item.branch ? [{ text: item.branch, mono: true }] : []),
    item.can_approve ? { text: devCopy.deployments.yourReview, tone: 'attention' as const } : { text: reviewersLine(item) },
    { text: envs },
  ];
  return (
    <Frame dimmed={false}>
      <ItemRow
        to={paths.deployment(item.id)}
        title={deploymentTitle(item)}
        status="attention"
        asLastSeen={false}
        context={context}
        trailing={at ? compactAge(at, now) : null}
        capsules={hostCapsules('github')}
        selected={selected}
      />
    </Frame>
  );
}

function WaitingDeployments({ items, now, selectedId }: { items: Deployment[]; now: Date; selectedId: string | null }) {
  if (items.length === 0) return null;
  return (
    <section className="list-section" aria-label={devCopy.deployments.title}>
      <h2 className="t-section-header">{devCopy.deployments.title}</h2>
      <ul className="list-section__rows">
        {groupByRepo(items, (d) => d.repo).map((group) => (
          <GroupRows key={group.repo} repo={group.repo}>
            {group.items.map((item) => (
              <DeploymentRow key={item.id} item={item} now={now} selected={selectedId === item.id} />
            ))}
          </GroupRows>
        ))}
      </ul>
    </section>
  );
}

export function PipelineList({ selectedId }: { selectedId: string | null }) {
  const waiting = useDeployments().data?.deployments ?? [];
  return (
    <ListFrame
      title={devCopy.pipelines}
      hosts={(activity) => hostsOf(activity.builds)}
      isEmpty={(activity) => activity.builds.length === 0 && waiting.length === 0}
      empty={() => <EmptyState>{devCopy.empty.pipelines}</EmptyState>}
    >
      {(activity, now) => (
        <>
        <WaitingDeployments items={waiting} now={now} selectedId={selectedId} />
        <ul className="list-section__rows">
          {groupByRepo(activity.builds, (run) => run.repo).map((group) => (
            <GroupRows key={group.repo} repo={group.repo}>
              {group.items.map((run) => (
                <RunRow key={run.id} run={run} now={now} selected={selectedId === run.id} />
              ))}
            </GroupRows>
          ))}
        </ul>
        </>
      )}
    </ListFrame>
  );
}

export function IssueList({ selectedId }: { selectedId: string | null }) {
  const commands = useDevCommands();
  return (
    <ListFrame
      title={devCopy.issues}
      hosts={() => ['github']}
      isEmpty={(activity) => activity.issues.length === 0}
      empty={() => <EmptyState>{devCopy.empty.issues}</EmptyState>}
    >
      {(activity, now) => (
        <ul className="list-section__rows">
          {groupByRepo(activity.issues, (issue) => `${issue.owner}/${issue.repo}`).map((group) => (
            <GroupRows
              key={group.repo}
              repo={group.repo}
              header={
                <Menu
                  label={devCopy.issue.repoMenu(group.repo)}
                  iconOnly
                  entries={[
                    {
                      label: devCopy.action.stopWatchingRepo,
                      destructive: true,
                      onSelect: () => commands.issue(group.items[0]!).stopWatchingRepo(group.repo),
                    },
                  ]}
                />
              }
            >
              {group.items.map((issue) => (
                <IssueRow key={issue.id} issue={issue} now={now} selected={selectedId === issue.id} />
              ))}
            </GroupRows>
          ))}
        </ul>
      )}
    </ListFrame>
  );
}

export function DevList({ kind, selectedId }: { kind: ListKind; selectedId: string | null }) {
  switch (kind) {
    case 'pr':
      return <PullRequestList selectedId={selectedId} />;
    case 'review':
      return <ReviewList selectedId={selectedId} />;
    case 'run':
      return <PipelineList selectedId={selectedId} />;
    case 'issue':
      return <IssueList selectedId={selectedId} />;
  }
}
