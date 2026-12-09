import type { RouteObject } from 'react-router';
import { DEEP_LINKS } from '../../app/links';
import { WatchesScreen } from './WatchesScreen';

/** `/watches` and `/watch/<id>` (`hub://watches`, `hub://watch/<id>`): the searches and prices the user follows. */
export const watchesRoutes: RouteObject[] = [
  { path: DEEP_LINKS.watches, element: <WatchesScreen /> },
  { path: DEEP_LINKS.watch, element: <WatchesScreen /> },
];
