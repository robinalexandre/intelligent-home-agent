import { Navigate, type RouteObject } from 'react-router';
import { DEEP_LINKS, PAGES, paths } from '../../app/links';
import { AssistantCardScreen } from './AssistantCard';
import { ChatScreen } from './ChatScreen';

/**
 * `/chat`: the conversation with the assistant; `/assistant`: its card, opened from the chat's
 * title; `/fill`: the chat with the fill dialog of the login the assistant asked for.
 */
export const chatRoutes: RouteObject[] = [
  { path: PAGES.chat, element: <ChatScreen /> },
  { path: PAGES.assistantCard, element: <AssistantCardScreen /> },
  // `hub://fill` opened as a link: the chat, its fill dialog open.
  { path: DEEP_LINKS.fill, element: <Navigate to={`${paths.chat()}?fill=1`} replace /> },
];
