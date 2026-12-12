/**
 * Activity (Perso, docs/hub-api.md §30): this week at a glance (sessions, then small bars per
 * day for steps and active minutes) and a progress ring per long-term goal, with the form to
 * add, edit and delete a goal. A figure no source gives is shown empty, never as zero.
 */

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { Link } from 'react-router';
import { newIdempotencyKey } from '../../api/client';
import { createGoal, deleteGoal, activityQuery, updateGoal, type ActivityWeek, type Goal } from '../../api/goals';
import { hub } from '../../api/hub';
import { EmptyState, SkeletonRow } from '../../design/components';
import { ConfirmDialog } from '../../design/Dialog';
import { Icon } from '../../design/Icon';
import { paths } from '../../app/links';
import { offers } from '../../shared/assistant';
import { commonCopy } from '../../shared/copy';
import { number } from '../../shared/format';
import { useToast } from '../../shared/toast';
import { AssistantProblem, assistantErrorText } from '../settings/AssistantParts';
import { sportCopy } from '../sport/copy';
import { barsOf, goalName, goalSentence, progressText, ringFraction, statusOf, type BarKind } from './activityModel';
import { activityCopy as copy } from './copy';
import { GoalDialog, problemOf, type GoalSave, type SaveProblem } from './GoalDialog';
import { GoalRing } from './GoalRing';
import './activity.css';

type Prompt = { kind: 'new' } | { kind: 'edit'; goal: Goal } | { kind: 'delete'; goal: Goal } | null;

export function ActivityScreen() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const query = useQuery(activityQuery(hub));
  const [prompt, setPrompt] = useState<Prompt>(null);
  const key = useRef<string | null>(null);
  const data = query.data?.data;

  const refresh = () => queryClient.invalidateQueries({ queryKey: activityQuery(hub).queryKey });

  const save = async (form: GoalSave): Promise<SaveProblem | null> => {
    try {
      if (prompt?.kind === 'edit') {
        await updateGoal(hub, prompt.goal.id, {
          target: form.target,
          label: form.label,
          ...(form.period ? { period: form.period } : {}),
        });
        toast.show({ text: copy.toast.saved });
      } else {
        key.current ??= newIdempotencyKey();
        await createGoal(
          hub,
          {
            metric: form.metric,
            target: form.target,
            ...(form.period ? { period: form.period } : {}),
            ...(form.label ? { label: form.label } : {}),
          },
          key.current,
        );
        key.current = null;
        toast.show({ text: copy.toast.created });
      }
      await refresh();
      return null;
    } catch (error) {
      return problemOf(error);
    }
  };

  const remove = async (goal: Goal) => {
    try {
      await deleteGoal(hub, goal.id);
      toast.show({ text: copy.toast.deleted });
      await refresh();
    } catch (error) {
      toast.show({ text: assistantErrorText(error, copy.off) });
    }
  };

  const goals = data?.goals ?? [];
  return (
    <section className="activity" aria-labelledby="activity-title">
      <header className="activity__header">
        <div>
          <h1 className="t-title2" id="activity-title">
            {copy.title}
          </h1>
          <p className="t-footnote t-secondary">{copy.subtitle}</p>
        </div>
        {offers('guides') ? (
          <Link className="button button--plain" to={paths.sport()}>
            {sportCopy.title}
          </Link>
        ) : null}
        <button
          type="button"
          className="button button--icon"
          aria-label={copy.goals.add}
          title={copy.goals.add}
          disabled={!data}
          onClick={() => {
            key.current = null;
            setPrompt({ kind: 'new' });
          }}
        >
          <Icon name="plus" size={18} />
        </button>
      </header>

      {query.error ? <AssistantProblem text={assistantErrorText(query.error, copy.off)} onRetry={() => void query.refetch()} /> : null}
      {query.isPending ? (
        <div aria-busy="true">
          {Array.from({ length: 3 }, (_, index) => (
            <SkeletonRow key={index} seed={index} />
          ))}
        </div>
      ) : null}

      {data ? <WeekCard week={data.week} /> : null}

      {data ? (
        <section className="activity-goals" aria-labelledby="activity-goals-title">
          <h2 className="t-section-header" id="activity-goals-title">
            {copy.goals.title}
          </h2>
          {goals.length === 0 ? (
            <EmptyState action={{ label: copy.goals.add, onClick: () => setPrompt({ kind: 'new' }) }}>
              {copy.goals.empty} {copy.goals.emptyDetail}
            </EmptyState>
          ) : (
            <ul className="activity-goals__list">
              {goals.map((goal) => (
                <GoalCard
                  key={goal.id}
                  goal={goal}
                  onEdit={() => setPrompt({ kind: 'edit', goal })}
                  onDelete={() => setPrompt({ kind: 'delete', goal })}
                />
              ))}
            </ul>
          )}
        </section>
      ) : null}

      {data && (prompt?.kind === 'new' || prompt?.kind === 'edit') ? (
        <GoalDialog
          goal={prompt.kind === 'edit' ? prompt.goal : null}
          metrics={data.metrics}
          onClose={() => setPrompt(null)}
          onSave={save}
        />
      ) : null}
      {prompt?.kind === 'delete' ? (
        <ConfirmDialog
          title={copy.goals.deleteTitle}
          message={copy.goals.deleteMessage(goalName(prompt.goal))}
          confirm={copy.goals.delete}
          cancel={commonCopy.cancel}
          onCancel={() => setPrompt(null)}
          onConfirm={() => {
            const goal = prompt.goal;
            setPrompt(null);
            void remove(goal);
          }}
        />
      ) : null}
    </section>
  );
}

function WeekCard({ week }: { week: ActivityWeek }) {
  return (
    <section className="activity-week" aria-labelledby="activity-week-title">
      <header className="activity-week__head">
        <h2 className="t-section-header" id="activity-week-title">
          {copy.week.title}
        </h2>
        <p className="t-subheadline" data-testid="week-sessions">
          {week.sessions === null ? copy.week.noSessions : copy.week.sessions(week.sessions)}
        </p>
      </header>
      <Bars week={week} kind="steps" title={copy.week.steps} />
      <Bars week={week} kind="active_minutes" title={copy.week.activeMinutes} />
    </section>
  );
}

function Bars({ week, kind, title }: { week: ActivityWeek; kind: BarKind; title: string }) {
  const bars = barsOf(week.days, kind);
  return (
    <div className="activity-bars">
      <h3 className="t-footnote t-secondary">{title}</h3>
      <ol className="activity-bars__days" aria-label={title}>
        {bars.map((bar) => (
          <li
            key={bar.date}
            className={`activity-bar${bar.future ? ' activity-bar--future' : ''}${bar.value === null ? ' activity-bar--empty' : ''}`}
            role="img"
            aria-label={copy.week.figure(bar.label, bar.value === null ? copy.week.noData : number(bar.value))}
            data-kind={kind}
          >
            <span className="activity-bar__track">
              <span className="activity-bar__fill" style={{ height: `${Math.round(bar.height * 100)}%` }} />
            </span>
            <span className="activity-bar__day t-caption" aria-hidden="true">
              {bar.label}
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}

function GoalCard({ goal, onEdit, onDelete }: { goal: Goal; onEdit: () => void; onDelete: () => void }) {
  const status = statusOf(goal.progress.status);
  const fraction = ringFraction(goal);
  const name = goalName(goal);
  const progress = progressText(goal);
  return (
    <li className={`goal-card goal-card--${status}`} data-testid={`goal-${goal.id}`}>
      <div className="goal-card__ring">
        {fraction === null ? (
          <span className="goal-card__none" aria-hidden="true">
            –
          </span>
        ) : (
          <GoalRing fraction={fraction} status={status} label={copy.goals.ringLabel(name, number(Math.round(fraction * 100)))} />
        )}
      </div>
      <div className="goal-card__body">
        <p className="t-headline goal-card__name">{name}</p>
        {goal.label ? <p className="t-footnote t-secondary">{goalSentence(goal)}</p> : null}
        <p className="t-footnote">
          <span className={`goal-status goal-status--${status}`}>{copy.status[status]}</span>
          {progress ? <span className="t-secondary"> · {progress}</span> : <span className="t-secondary"> · {copy.goals.noRing}</span>}
        </p>
      </div>
      <div className="goal-card__actions">
        <button type="button" className="button button--icon" aria-label={`${copy.goals.edit} ${name}`} title={copy.goals.edit} onClick={onEdit}>
          <Icon name="pencil" size={16} />
        </button>
        <button type="button" className="button button--icon" aria-label={`${copy.goals.delete} ${name}`} title={copy.goals.delete} onClick={onDelete}>
          <Icon name="trash" size={16} />
        </button>
      </div>
    </li>
  );
}
