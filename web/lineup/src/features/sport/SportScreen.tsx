/**
 * Sport (DESIGN §7.2, §7.5): the home list ("Historique des séances", then one row per
 * programme) beside the history of a day or a week. `/sport` is the list (the week of today
 * beside it in a wide window), `/sport?day=<day>` a day of the history, `/sport?week=<day>`
 * the week holding that day, and `/log/<id>` (`hub://log/<id>`) the history at that log's day
 * with its form open.
 */

import { useQuery } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router';
import { logQuery, type Log } from '../../api/guides';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { paths } from '../../app/links';
import { Banner, EmptyState, ItemRow, ListDetail, ListSection, SkeletonRow } from '../../design/components';
import { Icon } from '../../design/Icon';
import { offers } from '../../shared/assistant';
import { commonCopy, errorMessage } from '../../shared/copy';
import { agoAge } from '../../shared/format';
import { useNow } from '../../shared/hooks';
import { useScreenKeys } from '../../shared/keys';
import { useToast } from '../../shared/toast';
import { activityCopy } from '../activity/copy';
import { sportCopy as copy } from './copy';
import { LogFormDialog, type LogFormMode } from './LogFormDialog';
import {
  addDays,
  dayAndMonth,
  dayTitle,
  formatDuration,
  logSeconds,
  logSortKey,
  sortLogs,
  weekStart,
  weekTitle,
} from './model';
import { Chip, LogCard, SportSkeleton, WeekStrip } from './parts';
import { ScheduleSection } from './ScheduleSection';
import { todayKey, useLogDeletes, useRecentLogs, useWeekLogs, useWorkouts } from './useSport';
import './sport.css';

const isDay = (value: string | null): value is string => Boolean(value && /^\d{4}-\d{2}-\d{2}$/.test(value));

/** The history of the week holding `day`. */
export function weekPath(day: string): string {
  return `${paths.sport()}?week=${encodeURIComponent(day)}`;
}

export function SportScreen() {
  const { id: logId } = useParams();
  const [search] = useSearchParams();
  const navigate = useNavigate();
  const toast = useToast();
  const now = useNow(60_000);
  const today = todayKey();
  const deletes = useLogDeletes();
  const [form, setForm] = useState<LogFormMode | null>(null);

  // `/log/<id>`: the log's form, over the history of its day.
  const linked = useQuery({ ...logQuery(hub, logId ?? ''), enabled: Boolean(logId), retry: false });
  useEffect(() => {
    if (logId) setForm({ kind: 'edit', logId, ...(linked.data ? { log: linked.data.log } : {}) });
  }, [logId, linked.data]);
  useEffect(() => {
    if (logId && linked.error && isHubError(linked.error, 'not_found')) {
      toast.show({ text: errorMessage(linked.error) });
      void navigate(paths.sport(), { replace: true });
    }
  }, [logId, linked.error, toast, navigate]);

  const dayParam = search.get('day');
  const weekParam = search.get('week');
  const linkedDay = linked.data?.log.day ?? null;
  const mode: 'day' | 'week' = isDay(dayParam) || (logId && linkedDay) ? 'day' : 'week';
  const anchorRaw = isDay(dayParam) ? dayParam : isDay(weekParam) ? weekParam : (linkedDay ?? today);
  const anchor = anchorRaw > today ? today : anchorRaw;
  const hasSelection = isDay(dayParam) || isDay(weekParam) || Boolean(logId);

  const show = (next: { mode: 'day' | 'week'; day: string }) =>
    void navigate(next.mode === 'day' ? paths.sport(next.day) : weekPath(next.day), { replace: hasSelection });

  const closeForm = (saved?: Log) => {
    setForm(null);
    if (saved) show({ mode: 'day', day: saved.day });
    else if (logId) void navigate(linkedDay ? paths.sport(linkedDay) : paths.sport(), { replace: true });
  };

  useScreenKeys(({ key, mod, shift }) => {
    if (mod && !shift && key === 'z') return deletes.undoLast();
    if (!mod && key === 'n') {
      setForm({ kind: 'new' });
      return true;
    }
    return false;
  });

  const list = <SportHome now={now} today={today} onLog={() => setForm({ kind: 'new' })} />;
  const detail = (
    <History
      mode={mode}
      anchor={anchor}
      today={today}
      visible={deletes.visible}
      onShow={show}
      onOpen={(log) => setForm({ kind: 'edit', logId: log.id, log })}
      onAdd={() => setForm({ kind: 'new' })}
    />
  );

  return (
    <>
      <ListDetail list={list} detail={detail} hasSelection={hasSelection} backTo={paths.sport()} backLabel={copy.title} />
      {form ? (
        <LogFormDialog
          mode={form}
          onClose={() => closeForm()}
          onSaved={(log) => closeForm(log)}
          onDelete={(log) => {
            deletes.remove(log);
            if (logId) void navigate(paths.sport(log.day), { replace: true });
          }}
        />
      ) : null}
    </>
  );
}

function SportHome({ now, today, onLog }: { now: Date; today: string; onLog: () => void }) {
  const { workouts, query } = useWorkouts();
  const recent = useRecentLogs();
  const logs = useMemo(() => sortLogs(recent.data?.data.logs ?? []), [recent.data]);
  const thisWeek = logs.filter((log) => log.day >= weekStart(today)).length;
  const error = query.error && isHubError(query.error) ? query.error : null;

  let programmes;
  if (workouts && workouts.length > 0) {
    programmes = (
      <ListSection title={copy.home.programmes} id="sport-programmes">
        {workouts.map((programme) => {
          const latest = logs.find((log) => log.guide_id === programme.id);
          return (
            <ItemRow
              key={programme.id}
              to={paths.guide(programme.id)}
              title={programme.title}
              symbol={{ icon: 'sport', color: 'var(--domain-sport)' }}
              context={programme.sessions?.length ? [{ text: programme.sessions.join(' · ') }] : []}
            >
              {latest ? (
                <span className="sport-latest t-footnote t-secondary">
                  <Icon name="ready" size={11} className="sport-latest__mark" />
                  {copy.home.latest(latest.session || latest.guide_title, agoAge(new Date(logSortKey(latest)), now))}
                </span>
              ) : null}
            </ItemRow>
          );
        })}
      </ListSection>
    );
  } else if (workouts) {
    programmes = <EmptyState>{copy.home.empty}</EmptyState>;
  } else if (error) {
    programmes = (
      <EmptyState action={{ label: commonCopy.retry, onClick: () => void query.refetch() }}>
        {error.code === 'offline' ? commonCopy.state.offlineEmpty : errorMessage(error)}
      </EmptyState>
    );
  } else {
    programmes = (
      <ListSection title={copy.home.programmes}>
        <SkeletonRow seed={1} />
        <SkeletonRow seed={2} />
      </ListSection>
    );
  }

  return (
    <div className="sport-home" data-list>
      <header className="sport-home__header">
        <h1 className="t-title2">{copy.title}</h1>
        {offers('goals') ? (
          <Link className="button button--plain" to={paths.activity()}>
            {activityCopy.title}
          </Link>
        ) : null}
        <button
          type="button"
          className="button button--icon"
          aria-label={copy.sessionLogged}
          title={`${copy.sessionLogged} (N)`}
          disabled={!workouts || workouts.length === 0}
          onClick={onLog}
        >
          <Icon name="plus" size={18} />
        </button>
      </header>
      {workouts && error ? (
        <div className="sport-home__banners">
          <Banner tone="amber" icon="warning" action={{ label: commonCopy.retry, onClick: () => void query.refetch() }}>
            {errorMessage(error)}
          </Banner>
        </div>
      ) : null}
      <ListSection id="sport-history">
        <ItemRow
          to={weekPath(today)}
          title={copy.home.historyTitle}
          symbol={{ icon: 'history', color: 'var(--domain-sport)' }}
          context={[{ text: copy.home.historySubtitle }]}
          trailing={thisWeek > 0 ? <span aria-label={copy.home.historyWeek(thisWeek)}>{thisWeek}</span> : null}
        />
      </ListSection>
      {programmes}
      <ScheduleSection />
    </div>
  );
}

function History({
  mode,
  anchor,
  today,
  visible,
  onShow,
  onOpen,
  onAdd,
}: {
  mode: 'day' | 'week';
  anchor: string;
  today: string;
  visible: (logs: Log[]) => Log[];
  onShow: (next: { mode: 'day' | 'week'; day: string }) => void;
  onOpen: (log: Log) => void;
  onAdd: () => void;
}) {
  const query = useWeekLogs(anchor);
  const start = weekStart(anchor);
  const weekLogs = useMemo(() => visible(sortLogs(query.data?.data.logs ?? [])), [query.data, visible]);
  const shown = query.data ? (mode === 'day' ? weekLogs.filter((log) => log.day === anchor) : weekLogs) : null;
  const sessionsByDay = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const log of weekLogs) counts[log.day] = (counts[log.day] ?? 0) + 1;
    return counts;
  }, [weekLogs]);
  const canGoForward = mode === 'day' ? anchor < today : addDays(start, 6) < today;
  const step = (sign: number) => {
    if (sign > 0 && !canGoForward) return;
    const next = addDays(anchor, sign * (mode === 'day' ? 1 : 7));
    onShow({ mode, day: next > today ? today : next });
  };
  const span = `${dayAndMonth(start, today)} – ${dayAndMonth(addDays(start, 6), today)}`;
  const title = mode === 'day' ? dayTitle(anchor, today) : weekTitle(start, today);
  const subtitle = mode === 'day' ? `${weekTitle(start, today)} · ${span}` : span;
  const total = (shown ?? []).reduce((sum, log) => sum + (logSeconds(log) ?? 0), 0);
  const error = query.error && isHubError(query.error) ? query.error : null;
  const weeks = (query.data?.data.weeks ?? []).filter((week) => week.start !== start && week.sessions > 0).slice(0, 12);

  let content;
  if (shown) {
    if (shown.length === 0) {
      content = <EmptyState>{mode === 'day' ? copy.history.emptyDay : copy.history.emptyWeek}</EmptyState>;
    } else if (mode === 'day') {
      content = (
        <div className="log-grid">
          {shown.map((log) => (
            <LogCard key={log.id} log={log} onOpen={() => onOpen(log)} />
          ))}
        </div>
      );
    } else {
      const days = [...new Set(shown.map((log) => log.day))].sort().reverse();
      content = (
        <div className="history-days">
          {days.map((day) => (
            <section key={day} className="history-day" aria-labelledby={`history-${day}`}>
              <h3 className="t-section-header" id={`history-${day}`}>
                {dayTitle(day, today)}
              </h3>
              <div className="log-grid">
                {shown
                  .filter((log) => log.day === day)
                  .map((log) => (
                    <LogCard key={log.id} log={log} onOpen={() => onOpen(log)} />
                  ))}
              </div>
            </section>
          ))}
        </div>
      );
    }
  } else if (error) {
    content = (
      <EmptyState action={{ label: commonCopy.retry, onClick: () => void query.refetch() }}>
        {error.code === 'offline' ? copy.history.offline : errorMessage(error)}
      </EmptyState>
    );
  } else {
    content = <SportSkeleton rows={3} />;
  }

  return (
    <div className="sport-page history">
      <h1 className="visually-hidden">{copy.historyTitle}</h1>
      <div className="history-nav">
        <div className="segmented history-nav__mode" role="radiogroup" aria-label={copy.history.mode}>
          {(['day', 'week'] as const).map((value) => (
            <button
              key={value}
              type="button"
              role="radio"
              aria-checked={mode === value}
              className={`segmented__item${mode === value ? ' is-checked' : ''}`}
              onClick={() => onShow({ mode: value, day: anchor })}
            >
              {value === 'day' ? copy.history.day : copy.history.week}
            </button>
          ))}
        </div>
        <div className="history-nav__step">
          <button
            type="button"
            className="button button--icon"
            aria-label={mode === 'day' ? copy.history.previousDay : copy.history.previousWeek}
            onClick={() => step(-1)}
          >
            <Icon name="back" size={16} />
          </button>
          <div className="history-nav__title">
            <h2 className="t-headline t-rounded">{title}</h2>
            <p className="t-caption t-secondary">{subtitle}</p>
          </div>
          <button
            type="button"
            className="button button--icon"
            aria-label={mode === 'day' ? copy.history.nextDay : copy.history.nextWeek}
            disabled={!canGoForward}
            onClick={() => step(1)}
          >
            <Icon name="chevronRight" size={16} />
          </button>
        </div>
        <WeekStrip
          start={start}
          today={today}
          sessions={sessionsByDay}
          selected={mode === 'day' ? anchor : null}
          onSelect={(day) => onShow({ mode: 'day', day })}
        />
        {shown && shown.length > 0 ? (
          <p className="sport-chips">
            <Chip icon="sport" tone="sport">
              {copy.count.sessions(shown.length)}
            </Chip>
            {total > 0 ? <Chip icon="timer">{formatDuration(Math.floor((total + 30) / 60) * 60)}</Chip> : null}
          </p>
        ) : null}
      </div>
      {shown && query.data?.offline ? (
        <Banner tone="amber" icon="offline">
          {copy.history.offline}
        </Banner>
      ) : null}
      {content}
      {weeks.length > 0 ? (
        <section className="sport-section" aria-labelledby="history-previous">
          <h2 className="t-section-header" id="history-previous">
            {copy.history.previousWeeks}
          </h2>
          <ul className="form-card previous-weeks">
            {weeks.map((week) => (
              <li key={week.start}>
                <button type="button" className="form-row previous-weeks__row" onClick={() => onShow({ mode: 'week', day: week.start })}>
                  <span>{weekTitle(week.start, today)}</span>
                  <span className="form-row__end t-secondary">
                    {copy.count.sessions(week.sessions)}
                    <Icon name="chevronRight" size={12} />
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <button type="button" className="button sport-wide-button" onClick={onAdd}>
        <Icon name="plus" size={14} />
        {copy.addLogged}
      </button>
    </div>
  );
}
