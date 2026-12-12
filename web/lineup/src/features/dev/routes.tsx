import type { RouteObject } from 'react-router';
import { DEEP_LINKS, PAGES } from '../../app/links';
import { DevScreen } from './DevScreen';

export const devRoutes: RouteObject[] = [
  { path: PAGES.pullRequests, element: <DevScreen kind="pr" /> },
  { path: DEEP_LINKS.pr, element: <DevScreen kind="pr" /> },
  { path: PAGES.reviews, element: <DevScreen kind="review" /> },
  { path: DEEP_LINKS.review, element: <DevScreen kind="review" /> },
  { path: PAGES.pipelines, element: <DevScreen kind="run" /> },
  { path: DEEP_LINKS.run, element: <DevScreen kind="run" /> },
  { path: DEEP_LINKS.deployment, element: <DevScreen kind="run" deployment /> },
  { path: PAGES.issues, element: <DevScreen kind="issue" /> },
  { path: DEEP_LINKS.issue, element: <DevScreen kind="issue" /> },
];
