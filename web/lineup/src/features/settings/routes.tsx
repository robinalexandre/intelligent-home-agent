import type { RouteObject } from 'react-router';
import { PAGES } from '../../app/links';
import { ApprovalsScreen } from './ApprovalsScreen';
import { ConnectorCallbackScreen } from './ConnectorCallbackScreen';
import { Offered } from './FeatureGate';
import { FeaturesScreen } from './FeaturesScreen';
import { FollowUpsScreen } from './FollowUpsScreen';
import { MailSendScreen } from './MailSendScreen';
import { SentinelScreen } from './SentinelScreen';
import { SettingsScreen } from './SettingsScreen';

export const settingsRoutes: RouteObject[] = [
  { path: PAGES.settings, element: <SettingsScreen /> },
  { path: PAGES.features, element: <FeaturesScreen /> },
  { path: PAGES.connectorsCallback, element: <ConnectorCallbackScreen /> },
  {
    path: PAGES.followUps,
    element: (
      <Offered feature="followups">
        <FollowUpsScreen />
      </Offered>
    ),
  },
  {
    path: PAGES.sentinel,
    element: (
      <Offered feature="sentinel">
        <SentinelScreen />
      </Offered>
    ),
  },
  {
    path: PAGES.approvals,
    element: (
      <Offered feature="autonomy">
        <ApprovalsScreen />
      </Offered>
    ),
  },
  {
    path: PAGES.mailSend,
    element: (
      <Offered feature="mail_send">
        <MailSendScreen />
      </Offered>
    ),
  },
];
