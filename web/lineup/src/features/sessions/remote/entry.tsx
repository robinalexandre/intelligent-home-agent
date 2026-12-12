/** Where the remote part shows outside its own screens: the list's bar and the sidebar's badge. */

import { useState } from 'react';
import { Link } from 'react-router';
import { paths } from '../../../app/links';
import { Icon } from '../../../design/Icon';
import { remoteCopy } from './copy';
import { NewSessionDialog } from './NewSessionDialog';
import { usePendingPrompts, useRemoteStatus } from './queries';
import './remote.css';

/** « Nouvelle session » and the way to the computers' switches, above the list. */
export function SessionsRemoteBar() {
  const status = useRemoteStatus();
  const [starting, setStarting] = useState(false);
  if (!status.data) return null;
  return (
    <div className="remote-bar">
      <button type="button" className="button button--primary" onClick={() => setStarting(true)}>
        <Icon name="plus" size={14} />
        {remoteCopy.start.button}
      </button>
      <Link
        to={paths.sessionsSettings()}
        className="button button--icon"
        aria-label={remoteCopy.settings.section}
        title={remoteCopy.settings.section}
      >
        <Icon name="settings" size={16} />
      </Link>
      {starting ? <NewSessionDialog status={status.data} onClose={() => setStarting(false)} /> : null}
    </div>
  );
}

/** How many prompts and questions wait for the user, on every computer. */
export function PendingPromptsBadge() {
  const prompts = usePendingPrompts();
  const count = (prompts.data ?? []).filter((prompt) => prompt.state === 'pending').length;
  if (count === 0) return null;
  return (
    <span className="sidebar__count sidebar__count--attention" aria-label={remoteCopy.badge(count)} title={remoteCopy.badge(count)}>
      {count}
    </span>
  );
}
