/**
 * The window (DESIGN §3.3): the sidebar, the toolbar (scope picker, refresh, search,
 * Réglages), the offline banner, and the screen of the current route. Below 760 px the
 * sidebar becomes a drawer and list/detail screens show one pane.
 */

import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, Outlet, useLocation } from 'react-router';
import { hub } from '../api/hub';
import { refreshSources } from '../api/refresh';
import { useSession } from '../auth/session';
import { Banner, ScopePicker } from '../design/components';
import { Icon } from '../design/Icon';
import { commonCopy, errorMessage } from '../shared/copy';
import { clock, parseInstant } from '../shared/format';
import { useNarrow, useOnline } from '../shared/hooks';
import { useScope } from '../shared/scope';
import { useToast } from '../shared/toast';
import { useOverview } from '../shared/useOverview';
import { isHubError } from '../api/errors';
import { FollowReposPrompt } from '../features/repos/entry';
import { PendingPromptsBadge } from '../features/sessions/remote/entry';
import { TimerAlarms } from '../features/timers/TimerAlarms';
import { CommandPalette } from './CommandPalette';
import { shellCopy } from './copy';
import {
  CHAT,
  currentPlace,
  DREAMS,
  KNOWLEDGE,
  offered,
  PERSO_PLACES,
  PLACES,
  PORTRAIT,
  PRO_PLACES,
  SEARCH,
  SETTINGS,
  TODAY,
  type Place,
} from './places';
import { useShortcuts } from './useShortcuts';
import './shell.css';

export function Shell() {
  const { scope, setScope } = useScope();
  const { device } = useSession();
  const overview = useOverview();
  const online = useOnline();
  const narrow = useNarrow();
  const toast = useToast();
  const queryClient = useQueryClient();
  const location = useLocation();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);

  useEffect(() => setDrawerOpen(false), [location.pathname, location.search]);

  const refresh = useMutation({
    mutationFn: () => refreshSources(hub),
    onSettled: () => queryClient.invalidateQueries(),
    onSuccess: (answer) =>
      toast.show({ text: answer.skipped?.ado === 'pc_only' ? commonCopy.refreshedAdo : commonCopy.refreshed }),
    onError: (error) => {
      if (isHubError(error)) toast.show({ text: errorMessage(error) });
    },
  });

  const { mutate } = refresh;
  const handlers = useMemo(
    () => ({ openPalette: () => setPaletteOpen(true), setScope, refresh: () => mutate() }),
    [setScope, mutate],
  );
  useShortcuts(handlers);

  const data = overview.data?.data;
  const dataTime = data ? clock(parseInstant(data.generated_at) ?? new Date(overview.dataUpdatedAt)) : null;
  const servedOffline = overview.data?.offline ?? false;
  const offline = !online || servedOffline || isHubError(overview.error, 'offline');

  const hidden = useMemo(() => {
    if (!data || scope === 'all') return {};
    return scope === 'pro' ? { perso: data.counts.perso_attention } : { pro: data.counts.pro_attention };
  }, [data, scope]);

  const syncLine = !device
    ? shellCopy.sync.unpaired
    : !dataTime
      ? shellCopy.sync.loading
      : offline
        ? shellCopy.sync.offline(dataTime)
        : overview.isError
          ? shellCopy.sync.failed(dataTime)
          : shellCopy.sync.fresh(dataTime);

  const title = currentPlace(location.pathname, new URLSearchParams(location.search), location.state)?.title;

  const closePalette = useCallback(() => setPaletteOpen(false), []);
  const proPlaces = PRO_PLACES.filter(offered);
  const persoPlaces = PERSO_PLACES.filter(offered);
  // The same rule as the sidebar's groups: a space the hub serves nothing of has no choice.
  const spaces = useMemo(
    () => [...(proPlaces.length > 0 ? ['pro' as const] : []), ...(persoPlaces.length > 0 ? ['perso' as const] : [])],
    [proPlaces.length, persoPlaces.length],
  );
  useEffect(() => {
    if (scope !== 'all' && !spaces.includes(scope)) setScope('all');
  }, [scope, spaces, setScope]);

  return (
    <div className={`shell${narrow ? ' shell--narrow' : ''}${drawerOpen ? ' shell--drawer-open' : ''}`}>
      <aside className="sidebar" aria-label={shellCopy.sidebar} id="sidebar">
        <div className="sidebar__brand">
          <img src={`${import.meta.env.BASE_URL}icons/favicon-32.png`} alt="" width={20} height={20} />
          <span>{shellCopy.appName}</span>
        </div>
        <nav className="sidebar__nav">
          <ul>
            <SidebarItem place={TODAY} scope={scope} />
            {offered(CHAT) ? <SidebarItem place={CHAT} scope={scope} /> : null}
            {offered(KNOWLEDGE) ? <SidebarItem place={KNOWLEDGE} scope={scope} /> : null}
            {offered(PORTRAIT) ? <SidebarItem place={PORTRAIT} scope={scope} /> : null}
            {offered(DREAMS) ? <SidebarItem place={DREAMS} scope={scope} /> : null}
            {offered(PLACES) ? <SidebarItem place={PLACES} scope={scope} /> : null}
          </ul>
          {proPlaces.length > 0 ? (
            <SidebarGroup title={shellCopy.groups.pro} places={proPlaces} scope={scope} collapsed={scope === 'perso'} />
          ) : null}
          {persoPlaces.length > 0 ? (
            <SidebarGroup title={shellCopy.groups.perso} places={persoPlaces} scope={scope} collapsed={scope === 'pro'} />
          ) : null}
          <ul>
            <SidebarItem place={SEARCH} scope={scope} />
          </ul>
        </nav>
        <div className="sidebar__foot">
          <Link to={SETTINGS.to} className="sidebar__device" title={shellCopy.settings}>
            <Icon name="settings" size={14} />
            <span className="sidebar__device-name">{device?.name ?? shellCopy.settings}</span>
          </Link>
          <p className="sidebar__sync t-caption" aria-live="polite">
            {offline ? <Icon name="offline" size={12} /> : null}
            {syncLine}
          </p>
          {plainHttp(window.location) ? (
            <p className="sidebar__plain-http t-caption" title={shellCopy.plainHttp.detail}>
              <Icon name="warning" size={12} />
              {shellCopy.plainHttp.badge}
            </p>
          ) : null}
        </div>
      </aside>
      {drawerOpen ? <div className="shell__scrim" onClick={() => setDrawerOpen(false)} aria-hidden="true" /> : null}

      <div className="shell__main">
        <header className="toolbar">
          {narrow ? (
            <button
              type="button"
              className="button button--icon"
              aria-controls="sidebar"
              aria-expanded={drawerOpen}
              aria-label={drawerOpen ? shellCopy.hideSidebar : shellCopy.showSidebar}
              onClick={() => setDrawerOpen((open) => !open)}
            >
              <Icon name="sidebar" size={18} />
            </button>
          ) : null}
          <span className="toolbar__title t-headline">{title ?? shellCopy.appName}</span>
          <div className="toolbar__center">
            <ScopePicker value={scope} onChange={setScope} hidden={hidden} spaces={spaces} />
          </div>
          <div className="toolbar__actions">
            <button
              type="button"
              className={`button button--icon${refresh.isPending ? ' is-spinning' : ''}`}
              onClick={() => refresh.mutate()}
              disabled={refresh.isPending || !online}
              aria-label={shellCopy.refresh}
              title={`${shellCopy.refresh} (Ctrl R)`}
            >
              <Icon name="refresh" size={17} />
            </button>
            <button
              type="button"
              className="button button--icon"
              onClick={() => setPaletteOpen(true)}
              aria-label={shellCopy.search}
              title={`${shellCopy.search} (Ctrl K)`}
            >
              <Icon name="search" size={17} />
            </button>
          </div>
        </header>
        {offline ? (
          <div className="shell__banners">
            <Banner icon="offline">{dataTime ? commonCopy.banner.offline(dataTime) : commonCopy.banner.offlineShort}</Banner>
          </div>
        ) : null}
        <main className="shell__content" id="content">
          <Outlet />
        </main>
      </div>
      {paletteOpen ? <CommandPalette onClose={closePalette} /> : null}
      <TimerAlarms />
      <FollowReposPrompt />
    </div>
  );
}

/** Served without HTTPS: a home server its owner chose to reach in plain HTTP on the home
 * network (docs/install.md). A development server on this computer is not one. */
export function plainHttp(location: Pick<Location, 'protocol' | 'hostname'>): boolean {
  return location.protocol === 'http:' && !['localhost', '127.0.0.1', '[::1]', '::1'].includes(location.hostname);
}

function SidebarGroup({
  title,
  places,
  scope,
  collapsed,
}: {
  title: string;
  places: Place[];
  scope: ReturnType<typeof useScope>['scope'];
  collapsed: boolean;
}) {
  const [open, setOpen] = useState(!collapsed);
  useEffect(() => setOpen(!collapsed), [collapsed]);
  return (
    <div className="sidebar__group">
      <button type="button" className="sidebar__group-title" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <span className="t-section-header">{title}</span>
        <Icon name={open ? 'chevronDown' : 'chevronRight'} size={11} />
      </button>
      <ul hidden={!open}>
        {places.map((place) => (
          <SidebarItem key={place.id} place={place} scope={scope} />
        ))}
      </ul>
    </div>
  );
}

function SidebarItem({ place, scope }: { place: Place; scope: ReturnType<typeof useScope>['scope'] }) {
  const location = useLocation();
  const overview = useOverview();
  const data = overview.data?.data;
  const count = data && place.count ? place.count(data, place.space ?? scope) : 0;
  const active = place.matches(location.pathname, new URLSearchParams(location.search), location.state);
  return (
    <li>
      <Link to={place.to} className={`sidebar__item${active ? ' is-active' : ''}`} aria-current={active ? 'page' : undefined}>
        <span className="sidebar__icon" style={{ color: place.color }}>
          <Icon name={place.icon} size={16} />
        </span>
        <span className="sidebar__label">{place.title}</span>
        {count > 0 ? <span className="sidebar__count">{count}</span> : null}
        {place.id === 'sessions' ? <PendingPromptsBadge /> : null}
      </Link>
    </li>
  );
}
