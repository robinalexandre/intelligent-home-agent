/**
 * The ways into Followed repositories: a link in the Dev lists' header, one in Réglages, and
 * the first-run step "Do you code?" shown once after this device paired. Each shows only on a
 * server of API level 4 that serves the dev activity, or offers to turn it on; on an older
 * server nothing is shown and nothing is asked.
 */

import { skipToken, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useId, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router';
import { featuresQuery, switchFeature } from '../../api/features';
import { hub } from '../../api/hub';
import { REPOS_LEVEL } from '../../api/repos';
import { paths } from '../../app/links';
import { Dialog } from '../../design/Dialog';
import { Icon } from '../../design/Icon';
import { ABOUT_KEY, refreshAbout } from '../../shared/AboutProvider';
import { aboutStore, apiLevel, offers } from '../../shared/assistant';
import { localValue } from '../../shared/localValue';
import { useToast } from '../../shared/toast';
import { reposCopy as copy } from './copy';
import { useReposOffered } from './model';

/** In the Dev lists' header, beside the filter. */
export function FollowedReposLink({ back }: { back: { to: string; label: string } }) {
  if (!useReposOffered()) return null;
  return (
    <Link
      className="button button--icon"
      to={paths.followedRepos()}
      state={{ back }}
      aria-label={copy.links.devTitle}
      title={copy.links.devTitle}
    >
      <Icon name="folder" size={16} />
    </Link>
  );
}

/** A row of Réglages' features group. */
export function FollowedReposSettingsLink() {
  if (!useReposOffered()) return null;
  return (
    <Link to={paths.followedRepos()} className="settings__link">
      <span className="t-headline">{copy.title}</span>
      <span className="t-subheadline t-secondary">{copy.links.settingsFooter}</span>
      <Icon name="chevronRight" size={14} />
    </Link>
  );
}

/** `pending` once this device paired, `done` once the step was answered or does not apply. */
export const firstRunStore = localValue<'pending' | 'done' | null>('lineup.repos.first-run.v1', null, (raw) =>
  raw === 'pending' || raw === 'done' ? raw : null,
);

/** Called once pairing succeeded: the step may be shown on the next screen. */
export function offerFollowedRepos(): void {
  if (firstRunStore.get() === null) firstRunStore.set('pending');
}

export function FollowReposPrompt() {
  const state = firstRunStore.use();
  const location = useLocation();
  if (state !== 'pending' || location.pathname.startsWith(paths.followedRepos())) return null;
  return <Prompt />;
}

function Prompt() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  aboutStore.use();
  // `/about` answered since this page opened: the level and the features are this server's.
  const about = useQuery({ queryKey: ABOUT_KEY, queryFn: skipToken });
  const answered = about.isSuccess;
  const recent = answered && about.data !== null && apiLevel() >= REPOS_LEVEL;
  const served = recent && offers('dev');
  const features = useQuery({ ...featuresQuery(hub), enabled: recent && !served, retry: false });
  const dev = features.data?.features.find((feature) => feature.name === 'dev');
  const canTurnOn = Boolean(dev && dev.switchable && !dev.on);
  const [working, setWorking] = useState(false);
  const bodyId = useId();

  const shown = served || (recent && canTurnOn);
  const settled = answered && (!recent || served || features.isSuccess || features.isError);

  useEffect(() => {
    if (settled && !shown) firstRunStore.set('done');
  }, [settled, shown]);

  if (!shown) return null;

  const skip = () => firstRunStore.set('done');

  const yes = async () => {
    setWorking(true);
    try {
      if (!served) {
        await switchFeature(hub, 'dev', true);
        await refreshAbout(queryClient);
      }
      firstRunStore.set('done');
      navigate(paths.followedRepos());
    } catch {
      setWorking(false);
      firstRunStore.set('done');
      toast.show({ text: copy.firstRun.failed });
    }
  };

  return (
    <Dialog
      title={copy.firstRun.title}
      onClose={skip}
      describedBy={bodyId}
      footer={
        <>
          <button type="button" className="button" onClick={skip} disabled={working}>
            {copy.firstRun.skip}
          </button>
          <button type="button" className="button button--primary" onClick={() => void yes()} disabled={working} data-autofocus>
            {working ? copy.firstRun.turningOn : copy.firstRun.yes}
          </button>
        </>
      }
    >
      <div className="repos-first-run" id={bodyId}>
        <span className="repos-first-run__icon" aria-hidden="true">
          <Icon name="branch" size={22} />
        </span>
        <p>{copy.firstRun.body}</p>
        <p className="t-footnote t-secondary">{copy.firstRun.later}</p>
      </div>
    </Dialog>
  );
}
