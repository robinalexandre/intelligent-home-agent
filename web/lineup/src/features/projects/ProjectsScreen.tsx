/**
 * Projects (Perso and Pro, docs/hub-api.md §33): the plans of dated steps, and in Perso the
 * goals as measured projects, each with its ring. A plan opens its steps (`/project/<id>`).
 */

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { newIdempotencyKey } from '../../api/client';
import { hub } from '../../api/hub';
import { createPlan, isPlan, projectsQuery, type MeasuredProject, type Plan, type PlanForm } from '../../api/projects';
import type { Space } from '../../api/types';
import { paths } from '../../app/links';
import { EmptyState, SkeletonRow } from '../../design/components';
import { Icon } from '../../design/Icon';
import { number } from '../../shared/format';
import { useScope } from '../../shared/scope';
import { useToast } from '../../shared/toast';
import { goalName, goalSentence, progressText, ringFraction, statusOf } from '../activity/activityModel';
import { activityCopy } from '../activity/copy';
import { GoalRing } from '../activity/GoalRing';
import { AssistantProblem, assistantErrorText } from '../settings/AssistantParts';
import { projectsCopy as copy } from './copy';
import { NewProjectDialog } from './NewProjectDialog';
import { inSpace, planSummary, stepDay } from './projectsModel';
import './projects.css';

export function ProjectsScreen() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [search] = useSearchParams();
  const { scope } = useScope();
  const space: Space = search.get('space') === 'pro' ? 'pro' : search.get('space') === 'perso' ? 'perso' : scope === 'pro' ? 'pro' : 'perso';
  const query = useQuery(projectsQuery(hub));
  const [adding, setAdding] = useState(false);
  const key = useRef<string | null>(null);
  const shown = (query.data?.data.projects ?? []).filter((project) => inSpace(project, space));
  const plans = shown.filter(isPlan);
  const measured = shown.filter((project): project is MeasuredProject => !isPlan(project));

  const save = async (form: PlanForm) => {
    key.current ??= newIdempotencyKey();
    await createPlan(hub, form, key.current);
    key.current = null;
    toast.show({ text: copy.toast.created });
    await queryClient.invalidateQueries({ queryKey: projectsQuery(hub).queryKey });
  };

  return (
    <section className="projects" aria-labelledby="projects-title">
      <header className="projects__header">
        <div>
          <h1 className="t-title2" id="projects-title">
            {copy.title}
          </h1>
          <p className="t-footnote t-secondary">{copy.subtitle}</p>
        </div>
        <button
          type="button"
          className="button button--icon"
          aria-label={copy.new}
          title={copy.new}
          disabled={!query.data}
          onClick={() => {
            key.current = null;
            setAdding(true);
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

      {query.data && shown.length === 0 ? (
        <EmptyState action={{ label: copy.new, onClick: () => setAdding(true) }}>
          {copy.empty} {copy.emptyDetail}
        </EmptyState>
      ) : null}

      {plans.length > 0 ? (
        <section aria-labelledby="projects-plans-title" className="projects__section">
          <h2 className="t-section-header" id="projects-plans-title">
            {copy.plans}
          </h2>
          <ul className="projects__list">
            {plans.map((plan) => (
              <PlanCard key={plan.id} plan={plan} />
            ))}
          </ul>
        </section>
      ) : null}

      {measured.length > 0 ? (
        <section aria-labelledby="projects-goals-title" className="projects__section">
          <h2 className="t-section-header" id="projects-goals-title">
            {copy.goals}
          </h2>
          <p className="t-footnote t-secondary">{copy.goalsNote}</p>
          <ul className="projects__list">
            {measured.map((goal) => (
              <MeasuredCard key={goal.id} goal={goal} />
            ))}
          </ul>
        </section>
      ) : null}

      {adding ? <NewProjectDialog space={space} onClose={() => setAdding(false)} onSave={save} /> : null}
    </section>
  );
}

function PlanCard({ plan }: { plan: Plan }) {
  const summary = planSummary(plan);
  const next = plan.steps.find((step) => step.state !== 'done');
  return (
    <li className="project-card" data-testid={`project-${plan.id}`}>
      <Link className="project-card__link" to={paths.project(plan.id)}>
        <p className="t-headline">{plan.title}</p>
        <p className="t-footnote t-secondary">
          {copy.stepsCount(plan.progress.steps)}
          {summary ? ` · ${summary}` : ''}
        </p>
        {next ? <p className="t-footnote">{copy.next(stepDay(next))}</p> : null}
      </Link>
    </li>
  );
}

function MeasuredCard({ goal }: { goal: MeasuredProject }) {
  const status = statusOf(goal.progress.status);
  const fraction = ringFraction(goal);
  const name = goalName(goal);
  const progress = progressText(goal);
  return (
    <li className={`goal-card goal-card--${status}`} data-testid={`project-${goal.id}`}>
      <div className="goal-card__ring">
        {fraction === null ? (
          <span className="goal-card__none" aria-hidden="true">
            –
          </span>
        ) : (
          <GoalRing fraction={fraction} status={status} label={activityCopy.goals.ringLabel(name, number(Math.round(fraction * 100)))} />
        )}
      </div>
      <div className="goal-card__body">
        <p className="t-headline goal-card__name">{name}</p>
        {goal.label ? <p className="t-footnote t-secondary">{goalSentence(goal)}</p> : null}
        <p className="t-footnote">
          <span className={`goal-status goal-status--${status}`}>{activityCopy.status[status]}</span>
          {progress ? <span className="t-secondary"> · {progress}</span> : null}
        </p>
      </div>
    </li>
  );
}
