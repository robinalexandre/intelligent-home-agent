/**
 * What Portrait and Rêves share: the page with its one line saying what it is for, a failure
 * in French and the dialog that rewords a line. Every text shown here was written by the model
 * or the user: React renders it as text, never as markup.
 */

import { useId, useState, type ReactNode } from 'react';
import { isHubError } from '../../api/errors';
import { Dialog } from '../../design/Dialog';
import { errorMessage } from '../../shared/copy';
import { commonCopy } from '../../shared/copy';
import { nightCopy } from './copy';
import '../../design/dialog.css';
import '../settings/settings.css';
import './night.css';

export function NightPage({ title, intro, children }: { title: string; intro: string; children: ReactNode }) {
  const titleId = useId();
  return (
    <section className="settings assistant night" aria-labelledby={titleId}>
      <header className="night__head">
        <h1 className="t-large-title" id={titleId}>
          {title}
        </h1>
        <p className="t-secondary">{intro}</p>
      </header>
      {children}
    </section>
  );
}

/** A failed call in French; `off` for a feature the hub does not serve (`404`). */
export function nightErrorText(error: unknown, off: string): string {
  if (!isHubError(error)) return commonCopy.error.unknown;
  const raw = error.body?.code;
  if (raw === 'not_set_up') return nightCopy.memoryOff;
  if (error.code === 'answered') return nightCopy.answered;
  if (error.code === 'changed_elsewhere') return nightCopy.changedElsewhere;
  if (error.code === 'invalid') return nightCopy.refused;
  if (error.code === 'not_found') return off;
  return errorMessage(error);
}

/** One line reworded: 1 to `max` characters on one line. */
export function RewordDialog({
  title,
  initial,
  max,
  onClose,
  onSave,
}: {
  title: string;
  initial: string;
  max: number;
  onClose: () => void;
  onSave: (text: string) => Promise<boolean>;
}) {
  const [text, setText] = useState(initial);
  const [busy, setBusy] = useState(false);
  const id = useId();
  const words = text.replace(/\s+/g, ' ').trim();
  const save = async () => {
    setBusy(true);
    const done = await onSave(words);
    setBusy(false);
    if (done) onClose();
  };
  return (
    <Dialog
      title={title}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="button" onClick={onClose}>
            {nightCopy.cancel}
          </button>
          <button
            type="button"
            className="button button--primary"
            onClick={() => void save()}
            disabled={busy || words.length === 0 || words === initial}
          >
            {nightCopy.save}
          </button>
        </>
      }
    >
      <div className="dialog-form">
        <label className="visually-hidden" htmlFor={id}>
          {title}
        </label>
        <textarea
          id={id}
          className="form-textarea"
          rows={3}
          maxLength={max}
          value={text}
          onChange={(event) => setText(event.target.value)}
          data-autofocus
        />
      </div>
    </Dialog>
  );
}
