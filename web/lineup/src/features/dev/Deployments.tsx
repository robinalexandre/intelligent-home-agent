/**
 * GitHub deployments waiting for a review (DESIGN §6.4, the native `DeploymentDetailView`):
 * listed at the top of Pipelines (`GET /dev/deployments`, docs/hub-api.md §7.5), each with what
 * it deploys and where; a reviewer the environment names approves or rejects it in a sheet that
 * names the commit, sent with that commit so a push in between is refused.
 */

import { useQuery } from '@tanstack/react-query';
import { deploymentsQuery, type Deployment } from '../../api/dev';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { offersDeployments } from '../../api/sessionFeedback';
import { useSession } from '../../auth/session';
import { EmptyState } from '../../design/components';
import { commonCopy, errorMessage } from '../../shared/copy';
import { agoAge, parseInstant } from '../../shared/format';
import { useNow } from '../../shared/hooks';
import { ActionBar, Caption, DetailHeader, DetailSection, HostChip, InfoRows, StateCard, StateLine } from './components';
import { useDevCommands } from './commands';
import { devCopy } from './copy';
import { useDevUi } from './DevUi';

export function useDeployments() {
  const { session } = useSession();
  return useQuery({ ...deploymentsQuery(hub), enabled: session !== null && offersDeployments() });
}

export function deploymentTitle(item: Deployment): string {
  return item.number !== null ? `${item.workflow} #${item.number}` : item.workflow;
}

/** Who may review a deployment the user may not: its environments' reviewers. */
export function reviewersLine(item: Deployment): string {
  const names = [...new Set(item.environments.flatMap((env) => env.reviewers))];
  return names.length > 0 ? devCopy.deployments.waitsFor(names.join(', ')) : devCopy.deployments.waitsForSomeone;
}

export function DeploymentDetailFor({ id }: { id: string }) {
  const query = useDeployments();
  if (!offersDeployments()) return <EmptyState>{commonCopy.error.notFound}</EmptyState>;
  const item = query.data?.deployments.find((d) => d.id === id);
  if (item) return <DeploymentDetail key={item.id} item={item} canAct={query.data?.can_act === true} />;
  if (query.error) {
    return (
      <EmptyState action={{ label: commonCopy.retry, onClick: () => void query.refetch() }}>
        {isHubError(query.error) ? errorMessage(query.error) : commonCopy.error.unknown}
      </EmptyState>
    );
  }
  return query.isPending ? null : <EmptyState>{devCopy.deployments.gone}</EmptyState>;
}

function DeploymentDetail({ item, canAct }: { item: Deployment; canAct: boolean }) {
  const commands = useDevCommands();
  const ui = useDevUi();
  const now = useNow(60_000);
  const created = parseInstant(item.created);
  const mine = item.can_approve && canAct;
  const copy = devCopy.deployments;
  return (
    <article className="dev-detail">
      <ActionBar
        title={deploymentTitle(item)}
        primary={
          mine
            ? { label: copy.approve, prominent: true, onClick: () => ui.open({ kind: 'deployReview', deployment: item, state: 'approved' }) }
            : { label: devCopy.action.openGithub, onClick: () => commands.actions.open(item.url) }
        }
        entries={[
          ...(mine
            ? [
                { label: copy.reject, destructive: true, onSelect: () => ui.open({ kind: 'deployReview', deployment: item, state: 'rejected' }) },
                'separator' as const,
              ]
            : []),
          { label: devCopy.action.openGithub, onSelect: () => commands.actions.open(item.url) },
          { label: devCopy.action.copyLink, onSelect: () => void commands.actions.copy(item.url, devCopy.toast.linkCopied) },
        ]}
      />
      <DetailHeader title={deploymentTitle(item)} subtitle={`${item.owner}/${item.repo}`}>
        <HostChip host="github" />
      </DetailHeader>
      <StateCard status="attention" sentence={item.can_approve ? copy.waitsForYou : reviewersLine(item)}>
        {created ? <StateLine icon="clock">{copy.since(agoAge(created, now))}</StateLine> : null}
        {item.can_approve && !canAct ? <StateLine icon="dot">{copy.actionsOff}</StateLine> : null}
      </StateCard>
      <DetailSection title={copy.environments} count={item.environments.length}>
        <ul className="dev-rows">
          {item.environments.map((env) => (
            <li key={env.id} className="dev-thread">
              <span className="dev-comment__author">{env.name}</span>
              <span className="t-caption">
                {env.can_approve ? copy.youMayReview : copy.reviewers(env.reviewers.join(', ') || '—')}
                {env.wait_timer > 0 ? ` · ${copy.waitTimer(env.wait_timer)}` : ''}
              </span>
            </li>
          ))}
        </ul>
      </DetailSection>
      <DetailSection title={devCopy.detail.infos}>
        <InfoRows
          rows={[
            ...(item.branch ? [{ label: copy.branch, value: item.branch, mono: true }] : []),
            { label: copy.commit, value: `${item.head.slice(0, 7)} · ${item.commit}` },
            ...(item.actor ? [{ label: copy.actor, value: item.actor }] : []),
          ]}
        />
      </DetailSection>
      <Caption icon="building">{copy.githubOnly}</Caption>
    </article>
  );
}
