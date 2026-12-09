/**
 * An email the assistant would send (`send_email_draft`), inside the proposals card: the
 * email exactly as it will go, and its own Send and Don't send, acting on this item alone.
 * It is never part of the card's selection nor of Accept all: each email needs its own tap.
 * After the tap the hub holds it a few seconds (`hold`, `undo_until`), with a Cancel.
 */

import { useId, useState } from 'react';
import type { CardItem, Chosen, Decision, EmailPreview, Outcome } from '../../api/chat';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { cancelHold, refusalCode } from '../../api/mailSend';
import { Icon, type IconName } from '../../design/Icon';
import { assistantName } from '../../shared/assistant';
import { errorMessage } from '../../shared/copy';
import { parseInstant } from '../../shared/format';
import { useNow } from '../../shared/hooks';
import { fileKind, size, statusWord } from './chatModel';
import { chatCopy } from './copy';

const PREVIEW_LINES = 6;
const PREVIEW_CHARS = 360;

const GLYPH: Record<CardItem['status'], IconName> = {
  pending: 'waiting',
  running: 'running',
  done: 'check',
  failed: 'attention',
  declined: 'close',
  expired: 'history',
};

/** What this device learned from its own tap, until the hub's next word on the item. */
type After =
  | { kind: 'approved'; note: string | null }
  | { kind: 'declined' }
  | { kind: 'cancelled' }
  | { kind: 'tooLate' }
  | { kind: 'gone' };

export interface EmailProposalProps {
  item: CardItem;
  email: EmailPreview;
  onDecide: (decision: Decision, items: Chosen[]) => Promise<unknown>;
}

function failureText(error: unknown): string {
  if (isHubError(error, 'proposal_changed')) return chatCopy.card.changed;
  if (isHubError(error, 'busy')) return chatCopy.card.busy(assistantName());
  if (isHubError(error)) return errorMessage(error);
  return chatCopy.composer.failed;
}

function outcomeOf(value: unknown): Outcome | null {
  const outcome = value as Partial<Outcome> | null;
  return outcome && Array.isArray(outcome.done) && Array.isArray(outcome.failed) ? (outcome as Outcome) : null;
}

export function EmailProposal({ item, email, onDecide }: EmailProposalProps) {
  const [busy, setBusy] = useState<Decision | 'cancel' | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  // Kept with the item's state it answered: a newer state from the hub wins over it.
  const key = `${item.status}|${item.hold ?? ''}`;
  const [after, setAfter] = useState<{ key: string; value: After } | null>(null);
  const known = after?.key === key ? after.value : null;
  const until = parseInstant(item.undo_until);
  const held = Boolean(item.hold) && until !== null;
  const now = useNow(held ? 500 : 60_000);
  const left = held ? Math.ceil((until.getTime() - now.getTime()) / 1000) : 0;
  const open = item.status === 'pending' && !item.hold && known === null;
  // Written from what others wrote: Send waits until the whole text was unfolded once.
  const [readWhole, setReadWhole] = useState(false);
  const unfoldHintId = useId();
  const mustUnfold = item.read !== 'none' && foldsText(email) && !readWhole;

  async function decide(decision: Decision) {
    if (busy) return;
    setBusy(decision);
    setProblem(null);
    try {
      const chosen: Chosen = { number: item.number, rev: item.rev };
      if (decision === 'approve') chosen.email = email.digest;
      const outcome = outcomeOf(await onDecide(decision, [chosen]));
      const failed = outcome?.failed.find((entry) => entry.number === item.number);
      if (failed) {
        setProblem(failed.error);
        return;
      }
      const done = outcome?.done.find((entry) => entry.number === item.number);
      setAfter({ key, value: decision === 'approve' ? { kind: 'approved', note: done?.note ?? null } : { kind: 'declined' } });
    } catch (error) {
      setProblem(failureText(error));
    } finally {
      setBusy(null);
    }
  }

  async function cancel() {
    if (busy || !item.hold) return;
    setBusy('cancel');
    setProblem(null);
    try {
      await cancelHold(hub, item.hold);
      setAfter({ key, value: { kind: 'cancelled' } });
    } catch (error) {
      if (refusalCode(error) === 'too_late') setAfter({ key, value: { kind: 'tooLate' } });
      else if (isHubError(error, 'not_found')) setAfter({ key, value: { kind: 'gone' } });
      else setProblem(failureText(error));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className={`email-proposal email-proposal--${item.status}`} aria-label={chatCopy.email.label(email.subject || chatCopy.email.noSubject)}>
      <header className="email-proposal__head">
        <span className="proposal-item__number t-caption">{item.number}</span>
        <span className="email-proposal__title t-subheadline">
          <Icon name="paperplane" size={13} />
          {chatCopy.email.title}
        </span>
        {email.account ? (
          <span className="chip email-proposal__account" data-hub-content>
            {chatCopy.email.account(email.account)}
          </span>
        ) : null}
      </header>
      <EmailView email={email} onUnfold={() => setReadWhole(true)} />
      {open ? (
        <>
          <div className="email-proposal__actions">
            <button
              type="button"
              className="button button--primary"
              onClick={() => void decide('approve')}
              disabled={busy !== null || mustUnfold}
              aria-describedby={mustUnfold ? unfoldHintId : undefined}
            >
              {busy === 'approve' ? <Icon name="running" size={14} /> : <Icon name="paperplane" size={14} />}
              {chatCopy.email.send}
            </button>
            <button
              type="button"
              className="button button--plain email-proposal__decline"
              onClick={() => void decide('decline')}
              disabled={busy !== null}
            >
              {chatCopy.email.dontSend}
            </button>
          </div>
          {mustUnfold ? (
            <p id={unfoldHintId} className="email-proposal__hint t-caption">
              {chatCopy.email.unfoldFirst}
            </p>
          ) : null}
          <p className="email-proposal__hint t-caption">{chatCopy.email.oneTap}</p>
        </>
      ) : (
        <EmailState item={item} known={known} held={held} left={left} busy={busy === 'cancel'} onCancel={() => void cancel()} />
      )}
      {problem ? (
        <p className="proposal-card__problem t-footnote" role="alert">
          {problem}
        </p>
      ) : null}
    </section>
  );
}

function EmailState({
  item,
  known,
  held,
  left,
  busy,
  onCancel,
}: {
  item: CardItem;
  known: After | null;
  held: boolean;
  left: number;
  busy: boolean;
  onCancel: () => void;
}) {
  if (known?.kind === 'cancelled' || known?.kind === 'tooLate' || known?.kind === 'gone') {
    const text = known.kind === 'cancelled' ? chatCopy.email.cancelled : known.kind === 'tooLate' ? chatCopy.email.tooLate : chatCopy.email.gone;
    return (
      <p className={`email-proposal__state email-proposal__state--${known.kind} t-footnote`} role="status">
        <Icon name={known.kind === 'tooLate' ? 'check' : known.kind === 'cancelled' ? 'close' : 'info'} size={13} />
        {text}
      </p>
    );
  }
  if (held) {
    return left > 0 ? (
      <div className="email-proposal__hold">
        <span className="email-proposal__countdown t-footnote" role="timer">
          <Icon name="waiting" size={13} />
          {chatCopy.email.countdown(left)}
        </span>
        <button type="button" className="button email-proposal__cancel" onClick={onCancel} disabled={busy}>
          {busy ? <Icon name="running" size={14} /> : null}
          {busy ? chatCopy.email.cancelling : chatCopy.email.cancel}
        </button>
      </div>
    ) : (
      <p className="email-proposal__state t-footnote" role="status">
        <Icon name="running" size={13} />
        {chatCopy.email.leaving}
      </p>
    );
  }
  if (known?.kind === 'approved') {
    return (
      <p className="email-proposal__state t-footnote" role="status">
        <Icon name="running" size={13} />
        {known.note ?? chatCopy.email.sending}
      </p>
    );
  }
  const status = known?.kind === 'declined' ? 'declined' : item.status;
  return (
    <p className={`email-proposal__state email-proposal__state--${status} t-footnote`}>
      <Icon name={GLYPH[status]} size={13} />
      {statusWord(status)}
      {item.note && status === item.status ? <span data-hub-content>{` · ${item.note}`}</span> : null}
    </p>
  );
}

/** Whether the card folds the text behind "Tout afficher". */
export function foldsText(email: EmailPreview): boolean {
  return email.preview.split('\n').length > PREVIEW_LINES || email.preview.length > PREVIEW_CHARS;
}

/** The email as it will go: who, the subject, the start of its text and its files. */
export function EmailView({ email, onUnfold }: { email: EmailPreview; onUnfold?: () => void }) {
  const [unfolded, setUnfolded] = useState(false);
  const textId = useId();
  const long = foldsText(email);
  const rows: [string, string][] = [
    [chatCopy.email.from, email.from],
    ...(email.to.length ? ([[chatCopy.email.to, email.to.join(', ')]] as [string, string][]) : []),
    ...(email.cc.length ? ([[chatCopy.email.cc, email.cc.join(', ')]] as [string, string][]) : []),
    ...(email.bcc.length ? ([[chatCopy.email.bcc, email.bcc.join(', ')]] as [string, string][]) : []),
  ];
  return (
    <div className="email-view">
      {email.recipients !== null ? <p className="email-view__recipients t-footnote">{chatCopy.email.recipients(email.recipients)}</p> : null}
      <dl className="email-view__fields">
        {rows.map(([label, value]) => (
          <div key={label} className="email-view__field">
            <dt className="t-footnote">{label}</dt>
            <dd data-hub-content>{value}</dd>
          </div>
        ))}
        <div className="email-view__field email-view__field--subject">
          <dt className="t-footnote">{chatCopy.email.subject}</dt>
          <dd data-hub-content>{email.subject || chatCopy.email.noSubject}</dd>
        </div>
      </dl>
      <p
        id={textId}
        className={`email-view__text${long && !unfolded ? ' email-view__text--clamped' : ''}`}
        data-hub-content={email.preview ? true : undefined}
      >
        {email.preview || <span className="t-secondary">{chatCopy.email.noText}</span>}
      </p>
      {long ? (
        <button
          type="button"
          className="button button--plain email-view__more t-footnote"
          aria-expanded={unfolded}
          aria-controls={textId}
          onClick={() => {
            if (!unfolded) onUnfold?.();
            setUnfolded((value) => !value);
          }}
        >
          {unfolded ? chatCopy.email.less : chatCopy.email.more}
        </button>
      ) : null}
      {email.attachments.length ? (
        <ul className="email-view__files" aria-label={chatCopy.email.attachments}>
          {email.attachments.map((file, index) => (
            <li key={`${file.name}-${index}`} className="chat-file email-view__file">
              <Icon name="paperclip" size={13} />
              <span className="chat-file__name" data-hub-content>
                {file.name}
              </span>
              {file.type ? (
                <span className="chat-file__size t-caption" data-hub-content>
                  {fileKind(file.type)}
                </span>
              ) : null}
              {file.size !== null ? <span className="chat-file__size t-caption">{size(file.size)}</span> : null}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
