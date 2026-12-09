import type { RouteObject } from 'react-router';
import { PAGES } from '../../app/links';
import { AccountsScreen } from './AccountsScreen';

export const accountsRoutes: RouteObject[] = [{ path: PAGES.accounts, element: <AccountsScreen /> }];
