/**
 * The Dev screens: a list and the detail of what it selects (DESIGN §3.3), at the paths of
 * `app/links.ts` (`/pr`, `/pr/<id>`, `/review/<id>`, `/run/<id>`, `/issue/<id>`). A PR's check
 * opens in the detail at `/pr/<id>?check=<name>`. A review request opened from the PR list
 * keeps that list beside it.
 */

import { useLocation, useParams, useSearchParams } from 'react-router';
import { isHubError } from '../../api/errors';
import { offersPrFiles } from '../../api/sessionFeedback';
import { paths } from '../../app/links';
import { EmptyState, ListDetail } from '../../design/components';
import { commonCopy, errorMessage } from '../../shared/copy';
import { CheckDetail } from './CheckDetail';
import { useDevCommands } from './commands';
import { DetailSkeleton } from './components';
import { devCopy } from './copy';
import { DeploymentDetailFor } from './Deployments';
import { DevList, type ListKind } from './DevLists';
import { DevUiProvider } from './DevUi';
import { useDevKeys } from './keys';
import { IssueDetail, ReviewDetail, RunDetail } from './OtherDetails';
import { PullRequestDetail, RecentPRDetail } from './PullRequestDetail';
import { PullRequestFiles } from './PullRequestFiles';
import { useDev } from './useDev';
import './dev.css';

const LIST: Record<ListKind, { readonly title: string; path: () => string }> = {
  pr: {
    get title() {
      return devCopy.pullRequests;
    },
    path: paths.pullRequests,
  },
  review: {
    get title() {
      return devCopy.reviews;
    },
    path: paths.reviews,
  },
  run: {
    get title() {
      return devCopy.pipelines;
    },
    path: paths.pipelines,
  },
  issue: {
    get title() {
      return devCopy.issues;
    },
    path: paths.issues,
  },
};

export function DevScreen({ kind, deployment = false }: { kind: ListKind; deployment?: boolean }) {
  return (
    <DevUiProvider>
      <DevScreenContent kind={kind} deployment={deployment} />
    </DevUiProvider>
  );
}

function DevScreenContent({ kind, deployment }: { kind: ListKind; deployment: boolean }) {
  const { id } = useParams();
  const [search] = useSearchParams();
  const location = useLocation();
  const query = useDev();
  const commands = useDevCommands();
  const fromPrList = kind === 'review' && (location.state as { list?: unknown } | null)?.list === 'pr';
  const listKind: ListKind = fromPrList ? 'pr' : kind;
  const detail = id && !deployment ? { kind, id } : null;

  useDevKeys(query.data?.data, detail, commands);

  return (
    <ListDetail
      list={<DevList kind={listKind} selectedId={id ?? null} />}
      detail={
        id && deployment ? (
          <DeploymentDetailFor id={id} />
        ) : id ? (
          <DetailFor kind={kind} id={id} check={search.get('check')} files={search.get('files') !== null} />
        ) : (
          <EmptyState>{commonCopy.nothingSelected}</EmptyState>
        )
      }
      hasSelection={id !== undefined}
      backTo={LIST[listKind].path()}
      backLabel={LIST[listKind].title}
    />
  );
}

function DetailFor({ kind, id, check, files }: { kind: ListKind; id: string; check: string | null; files: boolean }) {
  const query = useDev();
  const data = query.data?.data;
  if (!data) {
    if (query.error) {
      return (
        <EmptyState action={{ label: commonCopy.retry, onClick: () => void query.refetch() }}>
          {isHubError(query.error, 'offline')
            ? commonCopy.state.offlineEmpty
            : isHubError(query.error)
              ? errorMessage(query.error)
              : commonCopy.error.unknown}
        </EmptyState>
      );
    }
    return <DetailSkeleton />;
  }
  const missing = (
    <EmptyState action={{ label: commonCopy.retry, onClick: () => void query.refetch() }}>{commonCopy.error.notFound}</EmptyState>
  );
  switch (kind) {
    case 'pr': {
      const pr = data.prs.find((item) => item.id === id);
      if (pr) {
        if (check !== null) {
          const item = pr.checks.find((c) => c.name === check);
          return item ? <CheckDetail key={`${pr.id}/${item.name}`} pr={pr} check={item} /> : missing;
        }
        if (files && offersPrFiles() && pr.host === 'github') return <PullRequestFiles key={`${pr.id}/files`} pr={pr} />;
        return <PullRequestDetail key={pr.id} pr={pr} />;
      }
      const recent = data.recent.find((item) => item.id === id);
      return recent ? <RecentPRDetail pr={recent} /> : missing;
    }
    case 'review': {
      const review = data.reviews.find((item) => item.id === id);
      return review ? <ReviewDetail key={review.id} review={review} /> : missing;
    }
    case 'run': {
      const run = data.builds.find((item) => item.id === id);
      return run ? <RunDetail key={run.id} run={run} /> : missing;
    }
    case 'issue': {
      const issue = data.issues.find((item) => item.id === id);
      return issue ? <IssueDetail key={issue.id} issue={issue} /> : missing;
    }
  }
}
