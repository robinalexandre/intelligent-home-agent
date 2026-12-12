/**
 * One plan (docs/hub-api.md §33): its notes and dated steps. The drafts are validated here:
 * each validated step becomes a reminder. A validated step is marked done by hand; a draft
 * may be removed or added to. Nothing here books or pays: a step is for the user to do.
 */

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { newIdempotencyKey } from '../../api/client';
import { HubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { deleteProject, finishStep, isPlan, projectsQuery, updatePlan, validateSteps, type ProjectStep } from '../../api/projects';
import { paths } from '../../app/links';
import { SkeletonRow } from '../../design/components';
import { ConfirmDialog, Dialog } from '../../design/Dialog';
import { Icon } from '../../design/Icon';
import { commonCopy } from '../../shared/copy';
import { useToast } from '../../shared/toast';
import { AssistantProblem, assistantErrorText } from '../settings/AssistantParts';
import { projectsCopy as copy } from './copy';
import { stateOf, stepDay } from './projectsModel';
import './projects.css';

export function ProjectScreen() {
  const { id = '' } = useParams();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const query = useQuery(projectsQuery(hub));
  const [confirming, setConfirming] = useState(false);
  const [adding, setAdding] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const validation = useRef<string | null>(null);
  /** The drafts the user took out of the validation; every draft is in unless unticked. */
  const [unticked, setUnticked] = useState<ReadonlySet<string>>(new Set());
  const response = query.data?.data;
  const found = response?.projects.find((project) => project.id === id);
  const plan = found && isPlan(found) ? found : null;

  const refresh = () => queryClient.invalidateQueries({ queryKey: projectsQuery(hub).queryKey });
  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setProblem(null);
    try {
      await action();
      await refresh();
    } catch (error) {
      setProblem(error instanceof HubError && error.status === 409 ? copy.detail.changed : assistantErrorText(error, copy.off));
      await refresh();
    } finally {
      setBusy(false);
    }
  };

  if (query.isPending) {
    return (
      <section className="projects" aria-busy="true">
        <SkeletonRow seed={0} />
      </section>
    );
  }
  if (query.error) {
    return (
      <section className="projects">
        <AssistantProblem text={assistantErrorText(query.error, copy.off)} onRetry={() => void query.refetch()} />
      </section>
    );
  }
  if (!plan) {
    return (
      <section className="projects">
        <p>
          <Link className="button button--plain" to={paths.projects('perso')}>
            {copy.back}
          </Link>
        </p>
      </section>
    );
  }

  const drafts = plan.steps.filter((step) => stateOf(step.state) === 'draft');
  const canRemind = response?.reminders !== false;

  const picked = drafts.filter((step) => !unticked.has(step.id));
  const pick = (step: ProjectStep, on: boolean) =>
    setUnticked((current) => {
      const next = new Set(current);
      if (on) next.delete(step.id);
      else next.add(step.id);
      return next;
    });

  const validate = () =>
    run(async () => {
      validation.current ??= newIdempotencyKey();
      await validateSteps(hub, plan.id, picked, plan.digest, validation.current);
      validation.current = null;
      toast.show({ text: copy.toast.validated });
    });

  const removeDraft = (step: ProjectStep) =>
    run(async () => {
      await updatePlan(hub, plan.id, { steps: drafts.filter((draft) => draft.id !== step.id).map(({ id: stepId, title, on, details }) => ({ id: stepId, title, on, details })) });
    });

  const addDraft = async (title: string, on: string) => {
    await updatePlan(hub, plan.id, {
      steps: [...drafts.map(({ id: stepId, title: t, on: o, details }) => ({ id: stepId, title: t, on: o, details })), { title, on }],
    });
    await refresh();
  };

  return (
    <section className="projects" aria-labelledby="project-title">
      <header className="projects__header">
        <div>
          <p className="t-footnote">
            <Link to={paths.projects(plan.space ?? 'perso')}>{copy.back}</Link>
          </p>
          <h1 className="t-title2" id="project-title">
            {plan.title}
          </h1>
          <p className="t-footnote t-secondary">{copy.stepsCount(plan.progress.steps)}</p>
        </div>
        <button type="button" className="button button--icon" aria-label={copy.detail.delete} title={copy.detail.delete} onClick={() => setConfirming(true)}>
          <Icon name="trash" size={16} />
        </button>
      </header>

      {problem ? <AssistantProblem text={problem} /> : null}
      {plan.notes ? (
        <section className="projects__section" aria-labelledby="project-notes">
          <h2 className="t-section-header" id="project-notes">
            {copy.detail.notes}
          </h2>
          <p>{plan.notes}</p>
        </section>
      ) : null}

      <section className="projects__section" aria-labelledby="project-steps">
        <h2 className="t-section-header" id="project-steps">
          {copy.detail.steps}
        </h2>
        {plan.steps.length === 0 ? <p className="t-secondary">{copy.detail.noSteps}</p> : null}
        <ol className="project-steps">
          {plan.steps.map((step) => (
            <StepRow
              key={step.id}
              step={step}
              busy={busy}
              picked={!unticked.has(step.id)}
              onPick={(on) => pick(step, on)}
              onDone={(done) => void run(async () => void (await finishStep(hub, plan.id, step.id, done)))}
              onRemove={() => void removeDraft(step)}
            />
          ))}
        </ol>
        <button type="button" className="button button--plain" onClick={() => setAdding(true)}>
          {copy.detail.addStep}
        </button>
      </section>

      {drafts.length > 0 ? (
        <section className="projects__section">
          <button type="button" className="button button--primary" disabled={busy || !canRemind || picked.length === 0} onClick={() => void validate()}>
            {copy.detail.validate(picked.length)}
          </button>
          <p className="t-footnote t-secondary">{canRemind ? copy.detail.validateHint : copy.noReminders}</p>
        </section>
      ) : null}
      <p className="t-footnote t-secondary">{copy.neverBooks}</p>

      {adding ? <AddStepDialog onClose={() => setAdding(false)} onAdd={addDraft} /> : null}
      {confirming ? (
        <ConfirmDialog
          title={copy.detail.deleteTitle}
          message={copy.detail.deleteMessage(plan.title)}
          confirm={copy.detail.delete}
          cancel={commonCopy.cancel}
          onCancel={() => setConfirming(false)}
          onConfirm={() => {
            setConfirming(false);
            void run(async () => {
              await deleteProject(hub, plan.id);
              toast.show({ text: copy.toast.deleted });
              void navigate(paths.projects(plan.space ?? 'perso'));
            });
          }}
        />
      ) : null}
    </section>
  );
}

function StepRow({
  step,
  busy,
  picked,
  onPick,
  onDone,
  onRemove,
}: {
  step: ProjectStep;
  busy: boolean;
  picked: boolean;
  onPick: (on: boolean) => void;
  onDone: (done: boolean) => void;
  onRemove: () => void;
}) {
  const state = stateOf(step.state);
  const word = copy.state[state] ?? state;
  return (
    <li className={`project-step project-step--${state}`} data-testid={`step-${step.id}`} aria-label={copy.detail.stepLabel(step.title, word)}>
      {state === 'draft' ? (
        <button
          type="button"
          role="checkbox"
          aria-checked={picked}
          aria-label={copy.detail.pick(step.title)}
          className={`reminder-check${picked ? ' is-checked' : ''}`}
          disabled={busy}
          onClick={() => onPick(!picked)}
        >
          {picked ? <Icon name="check" size={12} /> : null}
        </button>
      ) : (
        <button
          type="button"
          role="checkbox"
          aria-checked={state === 'done'}
          aria-label={state === 'done' ? copy.detail.undo : copy.detail.markDone(step.title)}
          className={`reminder-check${state === 'done' ? ' is-checked' : ''}`}
          disabled={busy}
          onClick={() => onDone(state !== 'done')}
        >
          {state === 'done' ? <Icon name="check" size={12} /> : null}
        </button>
      )}
      <div className="project-step__body">
        <p className="t-headline">{step.title}</p>
        <p className="t-footnote t-secondary">
          {stepDay(step)} · {word}
        </p>
        {step.details ? <p className="t-footnote project-step__details">{step.details}</p> : null}
      </div>
      {state === 'draft' ? (
        <button type="button" className="button button--icon" aria-label={`${copy.detail.removeStep}: ${step.title}`} title={copy.detail.removeStep} disabled={busy} onClick={onRemove}>
          <Icon name="trash" size={16} />
        </button>
      ) : null}
    </li>
  );
}

function AddStepDialog({ onClose, onAdd }: { onClose: () => void; onAdd: (title: string, on: string) => Promise<void> }) {
  const [title, setTitle] = useState('');
  const [on, setOn] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const submit = async () => {
    if (title.trim() === '' || on === '') {
      setProblem(copy.form.fieldMissing);
      return;
    }
    try {
      await onAdd(title.trim(), on);
      onClose();
    } catch (error) {
      setProblem(assistantErrorText(error, copy.off));
    }
  };
  return (
    <Dialog
      title={copy.detail.addStep}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="button" onClick={onClose}>
            {commonCopy.cancel}
          </button>
          <button type="button" className="button button--primary" onClick={() => void submit()}>
            {copy.form.create}
          </button>
        </>
      }
    >
      <div className="dialog-form">
        {problem ? <AssistantProblem text={problem} /> : null}
        <div className="form-card">
          <div className="form-row">
            <label htmlFor="project-step-title">{copy.form.stepTitle}</label>
            <input id="project-step-title" className="field__input form-input--end" maxLength={120} value={title} onChange={(event) => setTitle(event.target.value.replace(/[\r\n]/g, ''))} data-autofocus />
          </div>
          <div className="form-row">
            <label htmlFor="project-step-day">{copy.form.stepDay}</label>
            <input id="project-step-day" className="field__input form-input--end" type="date" value={on} onChange={(event) => setOn(event.target.value)} />
          </div>
        </div>
      </div>
    </Dialog>
  );
}
