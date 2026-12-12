/** A new plan: a title, notes, the space it is for and its first steps (all of them drafts). */

import { useId, useState } from 'react';
import { isHubError } from '../../api/errors';
import type { PlanForm } from '../../api/projects';
import type { Space } from '../../api/types';
import { Dialog, FieldProblem } from '../../design/Dialog';
import { Icon } from '../../design/Icon';
import { commonCopy } from '../../shared/copy';
import { AssistantProblem, assistantErrorText } from '../settings/AssistantParts';
import { projectsCopy as copy } from './copy';

interface Row {
  key: number;
  title: string;
  on: string;
}

export function NewProjectDialog({
  space,
  onClose,
  onSave,
}: {
  space: Space;
  onClose: () => void;
  /** Throws the hub's error; resolves once saved. */
  onSave: (form: PlanForm) => Promise<void>;
}) {
  const ids = useId();
  const [title, setTitle] = useState('');
  const [notes, setNotes] = useState('');
  const [chosen, setChosen] = useState<Space | ''>(space);
  const [rows, setRows] = useState<Row[]>([]);
  const [next, setNext] = useState(1);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<{ field?: string; text: string } | null>(null);
  const under = (field: string) => (problem?.field === field ? problem.text : null);

  const submit = async () => {
    if (title.trim() === '') {
      setProblem({ field: 'title', text: copy.form.fieldMissing });
      return;
    }
    if (rows.some((row) => row.title.trim() === '' || row.on === '')) {
      setProblem({ field: 'steps', text: copy.form.fieldMissing });
      return;
    }
    setBusy(true);
    try {
      await onSave({
        title: title.trim(),
        notes: notes.trim(),
        space: chosen === '' ? null : chosen,
        steps: rows.map((row) => ({ title: row.title.trim(), on: row.on })),
      });
      onClose();
    } catch (error) {
      setProblem(
        isHubError(error, 'invalid') && error.field
          ? { field: error.field, text: error.detail }
          : { text: assistantErrorText(error, copy.off) },
      );
    } finally {
      setBusy(false);
    }
  };

  const change = (key: number, patch: Partial<Row>) => setRows((all) => all.map((row) => (row.key === key ? { ...row, ...patch } : row)));

  return (
    <Dialog
      title={copy.form.newTitle}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="button" onClick={onClose}>
            {commonCopy.cancel}
          </button>
          <button type="submit" form={`${ids}-form`} className="button button--primary" disabled={busy}>
            {copy.form.create}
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
        <div className="form-card">
          <div className="form-row">
            <label htmlFor={`${ids}-title`}>{copy.form.title}</label>
            <input
              id={`${ids}-title`}
              className="field__input form-input--end"
              maxLength={80}
              value={title}
              onChange={(event) => setTitle(event.target.value.replace(/[\r\n]/g, ''))}
              data-autofocus
            />
          </div>
          <FieldProblem text={under('title')} />
          <div className="form-row">
            <label htmlFor={`${ids}-notes`}>{copy.form.notes}</label>
            <input
              id={`${ids}-notes`}
              className="field__input form-input--end"
              value={notes}
              onChange={(event) => setNotes(event.target.value.replace(/[\r\n]/g, ' '))}
            />
          </div>
          <FieldProblem text={under('notes')} />
          <div className="form-row">
            <label htmlFor={`${ids}-space`}>{copy.form.space}</label>
            <select id={`${ids}-space`} className="assistant__select" value={chosen} onChange={(event) => setChosen(event.target.value as Space | '')}>
              <option value="">{copy.form.spaceNone}</option>
              <option value="perso">{copy.form.perso}</option>
              <option value="pro">{copy.form.pro}</option>
            </select>
          </div>
        </div>
        <h3 className="t-section-header">{copy.form.steps}</h3>
        {rows.length > 0 ? (
          <div className="form-card">
            {rows.map((row) => (
              <div className="form-row project-step-row" key={row.key}>
                <input
                  className="field__input"
                  aria-label={copy.form.stepTitle}
                  placeholder={copy.form.stepTitle}
                  maxLength={120}
                  value={row.title}
                  onChange={(event) => change(row.key, { title: event.target.value.replace(/[\r\n]/g, '') })}
                />
                <input
                  className="field__input"
                  type="date"
                  aria-label={copy.form.stepDay}
                  value={row.on}
                  onChange={(event) => change(row.key, { on: event.target.value })}
                />
                <button
                  type="button"
                  className="button button--icon"
                  aria-label={copy.detail.removeStep}
                  title={copy.detail.removeStep}
                  onClick={() => setRows((all) => all.filter((other) => other.key !== row.key))}
                >
                  <Icon name="trash" size={16} />
                </button>
              </div>
            ))}
          </div>
        ) : null}
        <FieldProblem text={under('steps') ?? under('on')} />
        <button
          type="button"
          className="button button--plain"
          onClick={() => {
            setRows((all) => [...all, { key: next, title: '', on: '' }]);
            setNext(next + 1);
          }}
        >
          {copy.form.add}
        </button>
        <p className="form-footnote t-footnote t-secondary">{copy.neverBooks}</p>
      </form>
    </Dialog>
  );
}
