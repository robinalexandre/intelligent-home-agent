import type { RouteObject } from 'react-router';
import { DEEP_LINKS, PAGES } from '../../app/links';
import { ProjectScreen } from './ProjectScreen';
import { ProjectsScreen } from './ProjectsScreen';

/** `/projects?space=pro|perso` lists a space's projects; `/project/<id>` is one plan (`hub://project/<id>`). */
export const projectsRoutes: RouteObject[] = [
  { path: PAGES.projects, element: <ProjectsScreen /> },
  { path: DEEP_LINKS.project, element: <ProjectScreen /> },
];
