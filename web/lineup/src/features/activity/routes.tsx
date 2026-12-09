import type { RouteObject } from 'react-router';
import { DEEP_LINKS } from '../../app/links';
import { ActivityScreen } from './ActivityScreen';

/** `/activity`: this week at a glance and the long-term goals (no deep link). */
export const activityRoutes: RouteObject[] = [{ path: DEEP_LINKS.activity, element: <ActivityScreen /> }];
