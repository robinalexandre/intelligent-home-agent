/**
 * "Envoyer à la session" (docs/hub-api.md §8.5, the native `SessionFeedbackSheet`): the server's
 * message about a failed CI run, a review comment or a conflict, and where it goes (the pull
 * request's session, or a new session on its branch); editable, sent only on the user's tap,
 * with one idempotency key per message so a double tap queues it once.
 */

import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useId, useRef, useState } from 'react';
import { newIdempotencyKey } from '../../api/client';
import { hub } from '../../api/hub';
import {
  draftSessionMessage,
  sendToSession,
  serverCode,
  startSession,
  type QueuedCommand,
  type SessionDraft,
  type SessionDraftRequest,
} from '../../api/sessionFeedback';
import { EmptyState, SkeletonRow } from '../../design/components';
import { commonCopy } from '../../shared/copy';
import { Modal } from './components';
import { devCopy } from './copy';
import { failureMessage } from './useDev';

type Phase =
  | { kind: 'loading' }
  | { kind: 'failed'; error: unknown }
  | { kind: 'ready'; draft: SessionDraft }
  | { kind: 'sent'; command: QueuedCommand };

function draftFailure(error: unknown): string {
  const code = serverCode(error);
  if (code === 'nothing_to_send') return devCopy.toSession.queueError.nothing_to_send!;
  if (code === 'head_moved') return devCopy.files.headMoved;
  return `${devCopy.toSession.failed} ${failureMessage(error)}`;
}

function sendFailure(error: unknown): string {
  const code = serverCode(error) ?? '';
  return devCopy.toSession.refusal[code] ?? devCopy.toSession.queueError[code] ?? failureMessage(error);
}

function commandLine(command: QueuedCommand): string {
  return command.state === 'running' ? devCopy.toSession.running(command.machine) : devCopy.toSession.queued(command.machine);
}

function targetLine(draft: SessionDraft): string {
  if (draft.session) return devCopy.toSession.session(draft.session.title ?? devCopy.toSession.untitled, draft.session.machine);
  if (draft.start) {
    const place = [draft.start.repo, draft.start.branch].filter(Boolean).join(' · ');
    return devCopy.toSession.newSession(draft.start.machine, place);
  }
  return devCopy.toSession.reason[draft.reason ?? ''] ?? devCopy.toSession.reason.no_computer!;
}

export function SessionSheet({ request, onClose }: { request: SessionDraftRequest; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [phase, setPhase] = useState<Phase>({ kind: 'loading' });
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const key = useRef(newIdempotencyKey());
  const textId = useId();
  const { about, topic, check, comment, hunk, question } = request;
  const hunkPath = hunk?.path;
  const hunkIndex = hunk?.index;
  const hunkHead = hunk?.head;

  useEffect(() => {
    let live = true;
    setPhase({ kind: 'loading' });
    draftSessionMessage(hub, {
      about: { kind: about.kind, id: about.id },
      topic,
      ...(check !== undefined ? { check } : {}),
      ...(comment !== undefined ? { comment } : {}),
      ...(hunkPath !== undefined && hunkIndex !== undefined && hunkHead !== undefined
        ? { hunk: { path: hunkPath, index: hunkIndex, head: hunkHead } }
        : {}),
      ...(question ? { question } : {}),
    }).then(
      (draft) => {
        if (!live) return;
        setText(draft.text);
        setPhase({ kind: 'ready', draft });
      },
      (error: unknown) => {
        if (live) setPhase({ kind: 'failed', error });
      },
    );
    return () => {
      live = false;
    };
  }, [about.kind, about.id, topic, check, comment, hunkPath, hunkIndex, hunkHead, question, attempt]);

  const draft = phase.kind === 'ready' ? phase.draft : null;
  const target = draft?.session ?? draft?.start ?? null;
  const canSend = draft !== null && draft.can_send && target !== null && text.trim() !== '' && !sending;

  const send = async () => {
    if (!draft || !canSend) return;
    setSending(true);
    setSendError(null);
    try {
      const mode = draft.permission_mode;
      const answer = draft.session
        ? await sendToSession(hub, draft.session.id, text, key.current, mode)
        : await startSession(hub, draft.start!, text, key.current, mode);
      void queryClient.invalidateQueries({ queryKey: ['sessions'] });
      setPhase({ kind: 'sent', command: answer.command });
    } catch (error) {
      setSendError(sendFailure(error));
    } finally {
      setSending(false);
    }
  };

  const footer =
    phase.kind === 'sent' ? (
      <button type="button" className="button button--primary" onClick={onClose}>
        {devCopy.toSession.close}
      </button>
    ) : (
      <>
        <button type="button" className="button" onClick={onClose} data-dismiss>
          {commonCopy.cancel}
        </button>
        <button type="button" className="button button--primary" onClick={() => void send()} disabled={!canSend}>
          {draft && !draft.session && draft.start ? devCopy.toSession.start : devCopy.toSession.send}
        </button>
      </>
    );

  return (
    <Modal title={devCopy.toSession.title} onCancel={onClose} wide footer={footer}>
      <p className="dev-sheet__subject">
        {hunk ? devCopy.files.hunkSubject(hunk.path) : (devCopy.toSession.topic[topic] ?? devCopy.toSession.title)}
      </p>
      {phase.kind === 'loading' ? (
        <div aria-busy="true" aria-label={devCopy.toSession.preparing}>
          <p className="t-section-header">{devCopy.toSession.preparing}</p>
          <ul className="list-section__rows">
            {[2, 3, 4].map((seed) => (
              <SkeletonRow key={seed} seed={seed} />
            ))}
          </ul>
        </div>
      ) : phase.kind === 'failed' ? (
        <EmptyState action={{ label: commonCopy.retry, onClick: () => setAttempt((n) => n + 1) }}>
          {draftFailure(phase.error)}
        </EmptyState>
      ) : phase.kind === 'sent' ? (
        <p role="status" className="dev-sheet__group">
          {commandLine(phase.command)}
        </p>
      ) : (
        <>
          <div className="dev-sheet__group">
            <p className="field__label">{devCopy.toSession.to}</p>
            <p className="dev-session-target">{targetLine(phase.draft)}</p>
            {phase.draft.session?.open ? <p className="field__help">{devCopy.toSession.heldOpen}</p> : null}
            {phase.draft.refusal ? (
              <p className="field__error" role="alert">
                {devCopy.toSession.refusal[phase.draft.refusal] ?? devCopy.toSession.refusal.untrusted_pairing}
              </p>
            ) : null}
          </div>
          <div className="field">
            <label className="field__label" htmlFor={textId}>
              {devCopy.toSession.message}
            </label>
            <textarea
              id={textId}
              className="field__input dev-textarea t-mono"
              rows={12}
              value={text}
              onChange={(event) => {
                setText(event.target.value);
                key.current = newIdempotencyKey();
              }}
            />
            {sendError ? (
              <p className="field__error" role="alert">
                {sendError}
              </p>
            ) : null}
            <p className="field__help">{devCopy.toSession.footnote}</p>
            {phase.draft.permission_mode === 'plan' ? <p className="field__help">{devCopy.files.planFootnote}</p> : null}
          </div>
        </>
      )}
    </Modal>
  );
}
