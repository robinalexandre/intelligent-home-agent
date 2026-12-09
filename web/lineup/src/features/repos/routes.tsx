import { Navigate, useParams, useSearchParams, type RouteObject } from 'react-router';
import { DEEP_LINKS, PAGES, paths } from '../../app/links';
import { Offered } from '../settings/FeatureGate';
import { FollowedReposScreen, type ReposIntent } from './FollowedReposScreen';

/** `hub://repos…` (DeepLink.swift): the screen in Réglages, opened on what the link asks. */
function ReposLink() {
  const { id } = useParams();
  const [search] = useSearchParams();
  const intent: ReposIntent =
    id === 'add'
      ? { add: true, provider: search.get('provider'), signIn: search.get('sign_in') === '1' }
      : id
        ? { account: id, q: search.get('q') }
        : {};
  return <Navigate to={paths.followedRepos()} replace state={{ intent }} />;
}

export const reposRoutes: RouteObject[] = [
  {
    path: PAGES.followedRepos,
    element: (
      <Offered feature="dev">
        <FollowedReposScreen />
      </Offered>
    ),
  },
  { path: DEEP_LINKS.repos, element: <ReposLink /> },
];
