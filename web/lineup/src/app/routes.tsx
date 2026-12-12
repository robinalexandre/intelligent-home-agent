/**
 * The route tree. Paths come from `links.ts` (the deep link table); each feature lists its
 * routes in `features/<name>/routes.tsx`, so a feature is built without touching this file.
 */

import type { ReactNode } from 'react';
import { Link, Navigate, useLocation, type RouteObject } from 'react-router';
import type { Feature } from '../api/about';
import { useSession } from '../auth/session';
import { Offered } from '../features/settings/FeatureGate';
import { activityRoutes } from '../features/activity/routes';
import { chatRoutes } from '../features/chat/routes';
import { devRoutes } from '../features/dev/routes';
import { handoffsRoutes } from '../features/handoffs/routes';
import { knowledgeRoutes } from '../features/knowledge/routes';
import { mailRoutes } from '../features/mail/routes';
import { mealsRoutes } from '../features/meals/routes';
import { dreamsRoutes, portraitRoutes } from '../features/night/routes';
import { pairingRoutes } from '../features/pairing/routes';
import { placesRoutes } from '../features/places/routes';
import { projectsRoutes } from '../features/projects/routes';
import { recipesRoutes } from '../features/recipes/routes';
import { remindersRoutes } from '../features/reminders/routes';
import { reposRoutes } from '../features/repos/routes';
import { searchRoutes } from '../features/search/routes';
import { sessionsRoutes } from '../features/sessions/routes';
import { accountsRoutes } from '../features/accounts/routes';
import { settingsRoutes } from '../features/settings/routes';
import { sportRoutes } from '../features/sport/routes';
import { tasksRoutes } from '../features/tasks/routes';
import { timersRoutes } from '../features/timers/routes';
import { todayRoutes } from '../features/today/routes';
import { watchesRoutes } from '../features/watches/routes';
import { shellCopy } from '../shell/copy';
import { Shell } from '../shell/Shell';
import { paths } from './links';

/** Every screen of the shell needs a paired device; otherwise pairing, then back here. */
function RequireSession({ children }: { children: ReactNode }) {
  const { session } = useSession();
  const location = useLocation();
  if (!session) return <Navigate to={paths.pair()} replace state={{ from: location.pathname + location.search }} />;
  return children;
}

function NotFound() {
  return (
    <section className="placeholder">
      <h1 className="t-title2">{shellCopy.notFound}</h1>
      <Link className="button button--plain" to={paths.today()}>
        {shellCopy.backToToday}
      </Link>
    </section>
  );
}

/**
 * A feature's routes, each showing "turned off on your hub" while `/about` does not list it
 * (docs/hub-api.md §2.5), so a deep link to it never lands on a screen failing on 404.
 */
function gated(feature: Feature, routes: RouteObject[]): RouteObject[] {
  return routes.map((route) => ({ ...route, element: <Offered feature={feature}>{route.element}</Offered> }));
}

export const shellRoutes: RouteObject[] = [
  ...todayRoutes,
  ...gated('chat', chatRoutes),
  ...gated('dev', devRoutes),
  ...gated('reminders', remindersRoutes),
  ...gated('handoffs', handoffsRoutes),
  ...gated('sessions', sessionsRoutes),
  ...gated('guides', sportRoutes),
  ...gated('meals', mealsRoutes),
  ...gated('goals', activityRoutes),
  ...gated('projects', projectsRoutes),
  ...gated('guides', recipesRoutes),
  ...gated('tasks', tasksRoutes),
  ...gated('mail_automations', mailRoutes),
  ...gated('watches', watchesRoutes),
  ...gated('knowledge', knowledgeRoutes),
  ...gated('portrait', portraitRoutes),
  ...gated('dreams', dreamsRoutes),
  ...gated('location', placesRoutes),
  ...timersRoutes,
  ...searchRoutes,
  ...gated('accounts', accountsRoutes),
  ...settingsRoutes,
  ...reposRoutes,
];

export const appRoutes: RouteObject[] = [
  ...pairingRoutes,
  {
    element: (
      <RequireSession>
        <Shell />
      </RequireSession>
    ),
    children: [
      { index: true, element: <Navigate to={paths.today()} replace /> },
      ...shellRoutes,
      { path: '*', element: <NotFound /> },
    ],
  },
];
