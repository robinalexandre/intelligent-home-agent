/** A goal's form: what to measure, over which period, the target and an optional name. */

import { useId, useState } from 'react';
import { GOAL_PERIODS, type Goal, type GoalPeriod, type MetricInfo } from '../../api/goals';
import { isHubError } from '../../api/errors';
import { Dialog, FieldProblem } from '../../design/Dialog';
import { commonCopy } from '../../shared/copy';
import { AssistantProblem, assistantErrorText } from '../settings/AssistantParts';
import { isBody, offeredMetrics } from './activityModel';
import { activityCopy as copy } from './copy';

export interface GoalSave {
  metric: string;
  period: GoalPeriod | null;
  target: number;
  label: string;
}

export interface SaveProblem {
  field?: string;
  text: string;
}

/** The failure of a save as a line under its field, or a banner when no field is named. */
export function problemOf(error: unknown): SaveProblem {
  if (isHubError(error, 'invalid') && error.field) return { field: error.field, text: error.detail };
  return { text: assistantErrorText(error, copy.off) };
}

export function GoalDialog({
  goal,
  metrics,
  onClose,
  onSave,
}: {
  goal: Goal | null;
  metrics: Record<string, MetricInfo>;
  onClose: () => void;
  /** The failure, or null once saved. */
  onSave: (save: GoalSave) => Promise<SaveProblem | null>;
}) {
  const ids = useId();
  const choices = offeredMetrics(metrics, goal?.metric);
  const [metric, setMetric] = useState(goal?.metric ?? choices[0] ?? '');
  const [period, setPeriod] = useState<GoalPeriod>(goal?.period ?? 'week');
  const [target, setTarget] = useState(goal ? String(goal.target) : '');
  const [label, setLabel] = useState(goal?.label ?? '');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<SaveProblem | null>(null);
  const body = isBody(metrics, metric);
  const under = (field: string) => (problem?.field === field ? problem.text : null);

  const submit = async () => {
    const value = Number(target.replace(',', '.'));
    if (target.trim() === '' || !Number.isFinite(value)) {
      setProblem({ field: 'target', text: copy.form.fieldMissing });
      return;
    }
    setBusy(true);
    const failed = await onSave({ metric, period: body ? null : period, target: value, label: label.trim() });
    setBusy(false);
    if (failed) setProblem(failed);
    else onClose();
  };

  return (
    <Dialog
      title={goal ? copy.form.editTitle : copy.form.newTitle}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="button" onClick={onClose}>
            {commonCopy.cancel}
          </button>
          <button type="submit" form={`${ids}-form`} className="button button--primary" disabled={busy || !metric}>
            {goal ? copy.form.save : copy.form.create}
          </button>
        </>
      }
    >
      <form
        id={`${ids}-form`}
        className="dialog-form"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        {problem && !problem.field ? <AssistantProblem text={problem.text} /> : null}
        {choices.length === 0 ? <p className="t-footnote t-secondary">{copy.form.noMetric}</p> : null}
        <div className="form-card">
          <div className="form-row">
            <label htmlFor={`${ids}-metric`}>{copy.form.metric}</label>
            <select
              id={`${ids}-metric`}
              className="assistant__select"
              value={metric}
              disabled={goal !== null}
              onChange={(event) => setMetric(event.target.value)}
            >
              {choices.map((name) => (
                <option key={name} value={name}>
                  {copy.metric[name] ?? name}
                </option>
              ))}
            </select>
          </div>
          <FieldProblem text={under('metric')} />
          {body ? null : (
            <div className="form-row">
              <label htmlFor={`${ids}-period`}>{copy.form.period}</label>
              <select
                id={`${ids}-period`}
                className="assistant__select"
                value={period}
                onChange={(event) => setPeriod(event.target.value as GoalPeriod)}
              >
                {GOAL_PERIODS.map((name) => (
                  <option key={name} value={name}>
                    {copy.periodName[name]}
                  </option>
                ))}
              </select>
            </div>
          )}
          <FieldProblem text={under('period')} />
          <div className="form-row">
            <label htmlFor={`${ids}-target`}>{copy.form.target}</label>
            <input
              id={`${ids}-target`}
              className="field__input form-input--end"
              inputMode="decimal"
              value={target}
              onChange={(event) => setTarget(event.target.value)}
              data-autofocus
            />
          </div>
          <FieldProblem text={under('target')} />
          <div className="form-row">
            <label htmlFor={`${ids}-label`}>{copy.form.label}</label>
            <input
              id={`${ids}-label`}
              className="field__input form-input--end"
              maxLength={80}
              value={label}
              onChange={(event) => setLabel(event.target.value.replace(/[\r\n]/g, ''))}
            />
          </div>
          <FieldProblem text={under('label')} />
        </div>
        {body ? <p className="form-footnote t-footnote t-secondary">{copy.form.bodyNote}</p> : null}
      </form>
    </Dialog>
  );
}
