/**
 * The sheets of DESIGN §6.3: Acquitter (a PR: optional date, note, reminder; a run: note
 * only) and Mettre de côté (one field, "Pourquoi ?"). "Annuler" asks before dropping a draft.
 */

import { useQueryClient } from '@tanstack/react-query';
import { useId, useRef, useState, type ReactNode } from 'react';
import { newIdempotencyKey } from '../../api/client';
import { postComment, reviewDeployment, type AckBody, type CommentBody, type Deployment } from '../../api/dev';
import { hub } from '../../api/hub';
import { commonCopy } from '../../shared/copy';
import { useToast } from '../../shared/toast';
import { ConfirmDialog, Modal } from './components';
import { devCopy } from './copy';
import { failureMessage, type DevActions } from './useDev';
import { devWrites } from './writes';

const NOTE_LIMIT = 200;

const pad = (n: number) => String(n).padStart(2, '0');
const dayOf = (date: Date) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;

function tomorrow(): Date {
  const date = new Date();
  date.setDate(date.getDate() + 1);
  return date;
}

function inDays(days: number): Date {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return date;
}

function Discardable({
  dirty,
  onClose,
  children,
}: {
  dirty: boolean;
  onClose: () => void;
  children: (cancel: () => void) => ReactNode;
}) {
  const [asking, setAsking] = useState(false);
  return (
    <>
      {children(() => (dirty ? setAsking(true) : onClose()))}
      {asking ? (
        <ConfirmDialog
          title={devCopy.discard.title}
          button={devCopy.discard.confirm}
          cancelLabel={devCopy.discard.keep}
          destructive
          onConfirm={onClose}
          onCancel={() => setAsking(false)}
        />
      ) : null}
    </>
  );
}

export function AckSheet({
  subject,
  asksDate = false,
  actions,
  onClose,
}: {
  subject: { kind: 'pr'; id: string; ref: string; repo: string } | { kind: 'run'; id: string; title: string };
  asksDate?: boolean;
  actions: DevActions;
  onClose: () => void;
}) {
  const [hasUntil, setHasUntil] = useState(asksDate);
  const [until, setUntil] = useState(dayOf(inDays(7)));
  const [note, setNote] = useState('');
  const [remind, setRemind] = useState(false);
  const [remindAt, setRemindAt] = useState(`${dayOf(tomorrow())}T09:00`);
  const ids = { until: useId(), note: useId(), remind: useId(), hasUntil: useId(), remindToggle: useId() };
  const dirty = hasUntil !== asksDate || remind || note !== '';

  const save = () => {
    const text = note.trim();
    if (subject.kind === 'pr') {
      const body: AckBody = {};
      if (hasUntil && until) body.until = until;
      if (text) body.note = text;
      if (remind && remindAt) body.remind = { on: remindAt.replace('T', ' ') };
      actions.undoable(devCopy.toast.acked(subject.ref), devWrites.acknowledge(hub, subject.id, body));
    } else {
      actions.undoable(devCopy.toast.runAcked(subject.title), devWrites.acknowledgeRun(hub, subject.id, text || null));
    }
    onClose();
  };

  return (
    <Discardable dirty={dirty} onClose={onClose}>
      {(cancel) => (
        <Modal
          title={devCopy.ack.title}
          onCancel={cancel}
          footer={
            <>
              <button type="button" className="button" onClick={cancel} data-dismiss>
                {commonCopy.cancel}
              </button>
              <button type="button" className="button button--primary" onClick={save}>
                {devCopy.action.ack}
              </button>
            </>
          }
        >
          <p className="dev-sheet__subject t-mono">{subject.kind === 'pr' ? subject.ref : subject.title}</p>
          {subject.kind === 'pr' ? (
            <div className="dev-sheet__group">
              <label className="dev-toggle" htmlFor={ids.hasUntil}>
                <input id={ids.hasUntil} type="checkbox" checked={hasUntil} onChange={(e) => setHasUntil(e.target.checked)} />
                {devCopy.ack.hasUntil}
              </label>
              {hasUntil ? (
                <div className="field">
                  <label className="field__label" htmlFor={ids.until}>
                    {devCopy.ack.untilLabel}
                  </label>
                  <input
                    id={ids.until}
                    className="field__input"
                    type="date"
                    min={dayOf(tomorrow())}
                    value={until}
                    onChange={(e) => setUntil(e.target.value)}
                    data-autofocus={asksDate ? true : undefined}
                  />
                </div>
              ) : null}
              <p className="field__help">{hasUntil ? devCopy.ack.untilFooter : devCopy.ack.openFooter}</p>
            </div>
          ) : null}
          <div className="field">
            <label className="field__label" htmlFor={ids.note}>
              {devCopy.ack.note}
            </label>
            <textarea
              id={ids.note}
              className="field__input dev-textarea"
              rows={2}
              maxLength={NOTE_LIMIT}
              placeholder={devCopy.ack.notePlaceholder}
              value={note}
              onChange={(e) => setNote(e.target.value.slice(0, NOTE_LIMIT))}
              data-autofocus={asksDate ? undefined : true}
            />
            {note.length > NOTE_LIMIT - 40 ? <p className="field__help">{devCopy.ack.left(NOTE_LIMIT - note.length)}</p> : null}
          </div>
          {subject.kind === 'pr' ? (
            <div className="dev-sheet__group">
              <label className="dev-toggle" htmlFor={ids.remindToggle}>
                <input id={ids.remindToggle} type="checkbox" checked={remind} onChange={(e) => setRemind(e.target.checked)} />
                {devCopy.ack.remind}
              </label>
              {remind ? (
                <div className="field">
                  <label className="field__label" htmlFor={ids.remind}>
                    {devCopy.ack.remindAt}
                  </label>
                  <input
                    id={ids.remind}
                    className="field__input"
                    type="datetime-local"
                    value={remindAt}
                    onChange={(e) => setRemindAt(e.target.value)}
                  />
                  <p className="field__help">{devCopy.ack.remindFooter(subject.repo)}</p>
                </div>
              ) : null}
            </div>
          ) : null}
        </Modal>
      )}
    </Discardable>
  );
}

export function ParkSheet({
  id,
  refText,
  actions,
  onClose,
}: {
  id: string;
  refText: string;
  actions: DevActions;
  onClose: () => void;
}) {
  const [why, setWhy] = useState('');
  const field = useId();
  const save = () => {
    const text = why.trim();
    actions.undoable(devCopy.toast.parked(refText), devWrites.park(hub, id, text || null));
    onClose();
  };
  return (
    <Discardable dirty={why !== ''} onClose={onClose}>
      {(cancel) => (
        <Modal
          title={devCopy.park.title}
          onCancel={cancel}
          footer={
            <>
              <button type="button" className="button" onClick={cancel} data-dismiss>
                {commonCopy.cancel}
              </button>
              <button type="button" className="button button--primary" onClick={save}>
                {devCopy.action.park}
              </button>
            </>
          }
        >
          <p className="dev-sheet__subject t-mono">{refText}</p>
          <div className="field">
            <label className="field__label" htmlFor={field}>
              {devCopy.park.why}
            </label>
            <textarea
              id={field}
              className="field__input dev-textarea"
              rows={2}
              maxLength={NOTE_LIMIT}
              placeholder={devCopy.park.placeholder}
              value={why}
              onChange={(e) => setWhy(e.target.value.slice(0, NOTE_LIMIT))}
              data-autofocus
            />
            <p className="field__help">{devCopy.park.footer}</p>
          </div>
        </Modal>
      )}
    </Discardable>
  );
}

const COMMENT_LIMIT = 10_000;

/** A comment posted on GitHub (§7.4): in the conversation, a reply in a review thread, or on a
 * line. The text shown is the text sent; one idempotency key per text, so a double tap posts once. */
export function CommentSheet({
  prId,
  subject,
  body,
  onClose,
}: {
  prId: string;
  subject: string;
  body: Omit<CommentBody, 'text'>;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const key = useRef(newIdempotencyKey());
  const field = useId();
  const send = async () => {
    if (text.trim() === '' || sending) return;
    setSending(true);
    setError(null);
    try {
      await postComment(hub, prId, { ...body, text: text.trim() }, key.current);
      void queryClient.invalidateQueries({ queryKey: ['dev'] });
      toast.show({ text: devCopy.conversation.posted });
      onClose();
    } catch (caught) {
      setError(failureMessage(caught));
    } finally {
      setSending(false);
    }
  };
  return (
    <Discardable dirty={text !== ''} onClose={onClose}>
      {(cancel) => (
        <Modal
          title={body.reply_to ? devCopy.conversation.replyTitle : devCopy.conversation.commentTitle}
          onCancel={cancel}
          footer={
            <>
              <button type="button" className="button" onClick={cancel} data-dismiss>
                {commonCopy.cancel}
              </button>
              <button type="button" className="button button--primary" onClick={() => void send()} disabled={text.trim() === '' || sending}>
                {devCopy.conversation.post}
              </button>
            </>
          }
        >
          <p className="dev-sheet__subject t-mono">{subject}</p>
          <div className="field">
            <label className="field__label" htmlFor={field}>
              {devCopy.conversation.text}
            </label>
            <textarea
              id={field}
              className="field__input dev-textarea"
              rows={5}
              maxLength={COMMENT_LIMIT}
              value={text}
              onChange={(e) => {
                setText(e.target.value.slice(0, COMMENT_LIMIT));
                key.current = newIdempotencyKey();
              }}
              data-autofocus
            />
            {error ? (
              <p className="field__error" role="alert">
                {error}
              </p>
            ) : null}
            <p className="field__help">{devCopy.conversation.postFootnote(body.head.slice(0, 7))}</p>
          </div>
        </Modal>
      )}
    </Discardable>
  );
}

const REVIEW_LIMIT = 1000;

/** Approve or reject a deployment waiting on GitHub (§7.5): the sheet names what is deployed
 * where and at which commit, and is itself the confirmation. */
export function DeploymentReviewSheet({
  deployment,
  state,
  onClose,
}: {
  deployment: Deployment;
  state: 'approved' | 'rejected';
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [comment, setComment] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const key = useRef(newIdempotencyKey());
  const field = useId();
  const mine = deployment.environments.filter((env) => env.can_approve);
  const names = mine.map((env) => env.name).join(', ');
  const copy = devCopy.deployments;
  const send = async () => {
    if (sending) return;
    setSending(true);
    setError(null);
    try {
      await reviewDeployment(
        hub,
        deployment.id,
        { head: deployment.head, state, comment: comment.trim(), environments: mine.map((env) => env.id) },
        key.current,
      );
      void queryClient.invalidateQueries({ queryKey: ['dev'] });
      toast.show({ text: state === 'approved' ? copy.approved(names) : copy.rejected(names) });
      onClose();
    } catch (caught) {
      setError(failureMessage(caught));
    } finally {
      setSending(false);
    }
  };
  return (
    <Discardable dirty={comment !== ''} onClose={onClose}>
      {(cancel) => (
        <Modal
          title={state === 'approved' ? copy.approveTitle : copy.rejectTitle}
          onCancel={cancel}
          footer={
            <>
              <button type="button" className="button" onClick={cancel} data-dismiss>
                {commonCopy.cancel}
              </button>
              <button
                type="button"
                className={`button ${state === 'approved' ? 'button--primary' : 'button--destructive'}`}
                onClick={() => void send()}
                disabled={sending}
              >
                {state === 'approved' ? copy.approve : copy.reject}
              </button>
            </>
          }
        >
          <p className="dev-sheet__subject">
            {copy.question(state, `${deployment.repo} · ${deployment.workflow}`, names, deployment.head.slice(0, 7))}
          </p>
          <div className="field">
            <label className="field__label" htmlFor={field}>
              {copy.comment}
            </label>
            <textarea
              id={field}
              className="field__input dev-textarea"
              rows={3}
              maxLength={REVIEW_LIMIT}
              value={comment}
              onChange={(e) => {
                setComment(e.target.value.slice(0, REVIEW_LIMIT));
                key.current = newIdempotencyKey();
              }}
              data-autofocus
            />
            {error ? (
              <p className="field__error" role="alert">
                {error}
              </p>
            ) : null}
            <p className="field__help">{copy.footnote}</p>
          </div>
        </Modal>
      )}
    </Discardable>
  );
}

const QUESTION_LIMIT = 2000;

/** "Demander à la session…" on a hunk: the user's question, then the Send to the session sheet. */
export function AskHunkSheet({
  path,
  onCancel,
  onNext,
}: {
  path: string;
  onCancel: () => void;
  onNext: (question: string) => void;
}) {
  const [question, setQuestion] = useState('');
  const field = useId();
  const asked = question.trim();
  return (
    <Discardable dirty={question !== ''} onClose={onCancel}>
      {(cancel) => (
        <Modal
          title={devCopy.files.askTitle}
          onCancel={cancel}
          footer={
            <>
              <button type="button" className="button" onClick={cancel} data-dismiss>
                {commonCopy.cancel}
              </button>
              <button type="button" className="button button--primary" onClick={() => onNext(asked)} disabled={asked === ''}>
                {devCopy.files.askNext}
              </button>
            </>
          }
        >
          <p className="dev-sheet__subject t-mono">{path}</p>
          <div className="field">
            <label className="field__label" htmlFor={field}>
              {devCopy.files.question}
            </label>
            <textarea
              id={field}
              className="field__input dev-textarea"
              rows={4}
              maxLength={QUESTION_LIMIT}
              placeholder={devCopy.files.questionPlaceholder}
              value={question}
              onChange={(e) => setQuestion(e.target.value.slice(0, QUESTION_LIMIT))}
              data-autofocus
            />
            <p className="field__help">{devCopy.files.askFootnote}</p>
          </div>
        </Modal>
      )}
    </Discardable>
  );
}
