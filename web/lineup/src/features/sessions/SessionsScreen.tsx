/**
 * Sessions (DESIGN §6.7): the list with its filters and search beside the transcript of the
 * session it opens (`/session/<id>?m=<index>`, the deep link). Ctrl/⌘ F finds in the open
 * transcript, else goes to the list's search field (DESIGN §3.4).
 */

import { useCallback, useEffect, useMemo, useRef, useState, type FocusEvent, type KeyboardEvent } from 'react';
import { useParams, useSearchParams } from 'react-router';
import type { SearchScope } from '../../api/sessions';
import { EmptyState, ListDetail } from '../../design/components';
import { Icon } from '../../design/Icon';
import { commonCopy } from '../../shared/copy';
import { useNow } from '../../shared/hooks';
import { sessionsCopy } from './copy';
import { listPath } from './links';
import {
  clearRecentSearches,
  DEFAULT_FILTER,
  filterFromParams,
  filterParams,
  listEndpointFilter,
  recentSearches,
  rememberSearch,
  type ListFilter,
} from './model';
import { useSessionsList } from './queries';
import { ScopePickerRow, SearchHome, SearchResultsPane, SessionsListPane } from './SessionsList';
import { SessionsRemoteBar } from './remote/entry';
import { RightsView } from './remote/RightsView';
import { TranscriptView } from './TranscriptView';
import './sessions.css';

function scopeOf(value: string | null): SearchScope {
  return value === 'titles' || value === 'messages' ? value : 'all';
}

function messageOf(value: string | null): number | null {
  if (value === null || !/^\d{1,9}$/.test(value)) return null;
  return Number(value);
}

export function SessionsScreen({ rights = false }: { rights?: boolean } = {}) {
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const now = useNow(60_000);
  const paramsKey = params.toString();
  const filter = useMemo(() => filterFromParams(params), [paramsKey]);
  const raw = params.get('q') ?? '';
  const scope = scopeOf(params.get('in'));
  const message = messageOf(params.get('m'));
  const stream = params.get('agent') || 'main';
  const [searchActive, setSearchActive] = useState(false);
  const [recents, setRecents] = useState(recentSearches);
  const [findSignal, setFindSignal] = useState(0);
  const field = useRef<HTMLInputElement>(null);
  const column = useRef<HTMLDivElement>(null);

  const update = useCallback(
    (changes: Record<string, string | null>) => {
      setParams(
        (previous) => {
          const next = new URLSearchParams(previous);
          for (const [key, value] of Object.entries(changes)) {
            if (value) next.set(key, value);
            else next.delete(key);
          }
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  const setFilter = (next: ListFilter) => {
    const values = filterParams(next);
    update({ kind: values.kind ?? null, repo: values.repo ?? null, machine: values.machine ?? null, period: values.period ?? null });
  };

  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.altKey || event.shiftKey || event.key.toLowerCase() !== 'f') return;
      event.preventDefault();
      if (id) setFindSignal((n) => n + 1);
      else field.current?.focus();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [id]);

  const remember = () => setRecents(rememberSearch(raw));

  const onFieldKey = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter') {
      remember();
    } else if (event.key === 'Escape') {
      event.preventDefault();
      if (raw) update({ q: null });
      else {
        setSearchActive(false);
        field.current?.blur();
      }
    }
  };

  const onFieldBlur = (event: FocusEvent<HTMLInputElement>) => {
    const next = event.relatedTarget as Node | null;
    if (!next || !column.current?.contains(next)) setSearchActive(false);
  };

  const latest = useSessionsList(listEndpointFilter(DEFAULT_FILTER, now), searchActive && !raw.trim());
  const latestSessions = latest.data?.pages[0]?.data.sessions.slice(0, 5) ?? [];

  const appendToken = (token: string) => {
    const base = raw.trim();
    update({ q: base ? `${base} ${token} ` : `${token} ` });
    field.current?.focus();
  };

  const searching = raw.trim().length > 0;
  const list = (
    <div className="sessions-column" ref={column}>
      <h1 className="visually-hidden">{sessionsCopy.title}</h1>
      <SessionsRemoteBar />
      <div className="sessions-field">
        <Icon name="search" size={14} />
        <input
          ref={field}
          type="search"
          value={raw}
          placeholder={sessionsCopy.search.prompt}
          aria-label={sessionsCopy.search.prompt}
          onChange={(event) => update({ q: event.target.value || null })}
          onFocus={() => setSearchActive(true)}
          onBlur={onFieldBlur}
          onKeyDown={onFieldKey}
          autoComplete="off"
          spellCheck={false}
        />
      </div>
      {searching || searchActive ? <ScopePickerRow scope={scope} onChange={(value) => update({ in: value === 'all' ? null : value })} /> : null}
      {searching ? (
        <SearchResultsPane
          raw={raw}
          scope={scope}
          kind={filter.kind}
          selectedId={id ?? null}
          keep={params}
          now={now}
          onPick={remember}
        />
      ) : searchActive ? (
        <SearchHome
          recents={recents}
          onRecent={(text) => {
            update({ q: text });
            field.current?.focus();
          }}
          onClearRecents={() => {
            clearRecentSearches();
            setRecents([]);
          }}
          onToken={appendToken}
          latest={latestSessions}
          keep={params}
          now={now}
        />
      ) : (
        <SessionsListPane filter={filter} onFilter={setFilter} selectedId={id ?? null} keep={params} now={now} />
      )}
    </div>
  );

  const detail = id && rights ? (
    <RightsView key={`${id}/rights`} sessionId={id} />
  ) : id ? (
    <TranscriptView key={`${id}/${stream}`} sessionId={id} stream={stream} message={message} keep={params} findSignal={findSignal} />
  ) : (
    <div className="sessions-nothing">
      <EmptyState>{commonCopy.nothingSelected}</EmptyState>
    </div>
  );

  return <ListDetail list={list} detail={detail} hasSelection={Boolean(id)} backTo={listPath(params)} backLabel={sessionsCopy.title} />;
}
