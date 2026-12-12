/**
 * Under an open transcript (docs/sessions.md, "From the app"): the permission prompts and
 * questions waiting for the user, the messages sent from Lineup with where each stands, and
 * the composer when the session's computer is piloted from Lineup.
 */

import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import { Link } from 'react-router';
import { paths } from '../../../app/links';
import { newIdempotencyKey } from '../../../api/client';
import { hub } from '../../../api/hub';
import type { SessionSummary } from '../../../api/overview';
import {
  answerPrompt,
  cancelCommand,
  sendToSession,
  type Answer,
  type RemoteCommand,
  type RemoteMachine,
  type RemotePrompt,
} from '../../../api/sessionsRemote';
import { Icon } from '../../../design/Icon';
import { agoAge, parseInstant } from '../../../shared/format';
import { useNow } from '../../../shared/hooks';
import { useToast } from '../../../shared/toast';
import { remoteCopy } from './copy';
import {
  answersOf,
  commandStateText,
  commandTone,
  isActive,
  minutesLeft,
  modeLabel,
  promptTitle,
  remoteErrorText,
  sendBlocker,
  serverCode,
  shownCommands,
  toggled,
  type QuestionPick,
} from './model';
import { COMMANDS_KEY, PROMPTS_KEY, trusted, useRemoteStatus, useSessionCommands, useSessionPrompts } from './queries';
import './remote.css';

export function RemoteDock({
  sessionId,
  session,
  onActivity,
}: {
  sessionId: string;
  session: SessionSummary | undefined;
  /** Called while a message runs and once it ended: the transcript reads its tail again. */
  onActivity?: () => void;
}) {
  const status = useRemoteStatus(true);
  const available = Boolean(status.data);
  const machine = session ? status.data?.machines.find((m) => m.machine === session.machine) : undefined;
  const commands = useSessionCommands(sessionId, available);
  const running = (commands.data ?? []).some(isActive);
  const prompts = useSessionPrompts(sessionId, available, running);

  const wasActive = useRef(false);
  const activity = useRef(onActivity);
  activity.current = onActivity;
  useEffect(() => {
    if (!commands.data) return;
    if (running || wasActive.current) activity.current?.();
    wasActive.current = running;
  }, [commands.dataUpdatedAt, running]);

  if (!available || !status.data) return null;
  const pending = (prompts.data ?? []).filter((prompt) => prompt.state === 'pending');
  const shown = shownCommands(commands.data ?? []);
  const composer = machine?.enabled ? machine : null;
  if (pending.length === 0 && shown.length === 0 && !composer) return null;

  return (
    <section className="remote-dock" aria-label={remoteCopy.composer.label}>
      {pending.length > 0 ? (
        <div className="remote-prompts" role="list" aria-label={remoteCopy.prompt.list}>
          {pending.map((prompt) => (
            <PromptCard key={prompt.id} prompt={prompt} sessionId={sessionId} />
          ))}
        </div>
      ) : null}
      {shown.length > 0 ? (
        <ul className="remote-commands" aria-label={remoteCopy.command.list}>
          {shown.map((command) => (
            <CommandRow key={command.id} command={command} sessionId={sessionId} />
          ))}
        </ul>
      ) : null}
      {composer ? (
        <Composer
          sessionId={sessionId}
          machine={composer}
          modes={status.data.permission_modes}
          queueHours={status.data.queue_hours.default}
        />
      ) : null}
    </section>
  );
}

function CommandRow({ command, sessionId }: { command: RemoteCommand; sessionId: string }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const now = useNow(60_000);
  const [canceling, setCanceling] = useState(false);
  const at = parseInstant(command.finished_at ?? command.started_at ?? command.created_at);
  const text = command.text?.split('\n')[0]?.trim();

  const cancel = async () => {
    setCanceling(true);
    try {
      await cancelCommand(hub, command.id);
      toast.show({ text: remoteCopy.command.canceledToast });
    } catch (error) {
      toast.show({ text: remoteErrorText(error) });
    } finally {
      setCanceling(false);
      void queryClient.invalidateQueries({ queryKey: [...COMMANDS_KEY, sessionId] });
    }
  };

  return (
    <li className={`remote-command remote-command--${commandTone(command)}`}>
      <span className="remote-command__dot" aria-hidden="true" />
      <span className="remote-command__text">
        <span className="remote-command__state t-subheadline">
          {command.kind === 'start' ? `${remoteCopy.command.started} · ` : ''}
          {commandStateText(command)}
          {at ? <span className="t-secondary"> · {agoAge(at, now)}</span> : null}
        </span>
        {text ? (
          <span className="remote-command__message t-footnote t-secondary" data-hub-content>
            {text}
          </span>
        ) : null}
        {command.detail && (command.state === 'failed' || command.state === 'running') ? (
          <span className="remote-command__detail t-footnote t-secondary" data-hub-content>
            {command.detail}
          </span>
        ) : null}
      </span>
      {isActive(command) && !command.stop_requested ? (
        <button type="button" className="button button--plain" onClick={() => void cancel()} disabled={canceling}>
          {canceling ? remoteCopy.command.canceling : remoteCopy.command.cancel}
        </button>
      ) : null}
    </li>
  );
}

function Composer({
  sessionId,
  machine,
  modes,
  queueHours,
}: {
  sessionId: string;
  machine: RemoteMachine;
  modes: string[];
  queueHours: number;
}) {
  const copy = remoteCopy.composer;
  const toast = useToast();
  const queryClient = useQueryClient();
  const modeId = useId();
  const [text, setText] = useState('');
  const [mode, setMode] = useState(modes.includes('default') ? 'default' : (modes[0] ?? 'default'));
  const [key, setKey] = useState(newIdempotencyKey);
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const blocker = sendBlocker(machine);

  const send = async () => {
    const message = text.trim();
    if (!message || sending || blocker) return;
    setSending(true);
    setProblem(null);
    try {
      await trusted(() => sendToSession(hub, { session_id: sessionId, text: message, permission_mode: mode }, key));
      setText('');
      setKey(newIdempotencyKey());
      toast.show({ text: copy.sent(machine.machine) });
      void queryClient.invalidateQueries({ queryKey: [...COMMANDS_KEY, sessionId] });
      void queryClient.invalidateQueries({ queryKey: ['sessions', 'list'] });
    } catch (error) {
      setProblem(remoteErrorText(error));
    } finally {
      setSending(false);
    }
  };

  const onKey = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      void send();
    }
  };

  return (
    <div className="remote-composer">
      {blocker ? (
        <p className="remote-composer__note t-footnote" role="status">
          <Icon name="warning" size={12} />
          {blocker}{' '}
          <Link to={paths.sessionsSettings()}>{copy.settings}</Link>
        </p>
      ) : !machine.online ? (
        <p className="remote-composer__note t-footnote t-secondary">{copy.away(machine.machine, queueHours)}</p>
      ) : null}
      <div className="remote-composer__row">
        <textarea
          className="field__input remote-composer__input"
          rows={2}
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKey}
          placeholder={copy.placeholder(machine.machine)}
          aria-label={copy.label}
          disabled={Boolean(blocker)}
          maxLength={20000}
        />
        <div className="remote-composer__actions">
          <label className="visually-hidden" htmlFor={modeId}>
            {remoteCopy.mode.label}
          </label>
          <select
            id={modeId}
            className="assistant__select remote-composer__mode"
            value={mode}
            onChange={(event) => setMode(event.target.value)}
            disabled={Boolean(blocker)}
            title={remoteCopy.mode.label}
          >
            {modes.map((value) => (
              <option key={value} value={value}>
                {modeLabel(value)}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="button button--primary"
            onClick={() => void send()}
            disabled={Boolean(blocker) || sending || !text.trim()}
            title={`${copy.send} (Ctrl Enter)`}
          >
            <Icon name="paperplane" size={14} />
            {sending ? copy.sending : copy.send}
          </button>
        </div>
      </div>
      {problem ? (
        <p className="field__error" role="alert">
          {problem}
        </p>
      ) : null}
      <Link to={paths.sessionRights(sessionId)} className="remote-composer__rights t-footnote">
        <Icon name="lock" size={12} />
        {copy.rights}
      </Link>
    </div>
  );
}

export function PromptCard({ prompt, sessionId }: { prompt: RemotePrompt; sessionId?: string }) {
  const copy = remoteCopy.prompt;
  const toast = useToast();
  const queryClient = useQueryClient();
  const now = useNow(30_000);
  const [picks, setPicks] = useState<Record<string, QuestionPick>>({});
  const [reason, setReason] = useState('');
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const questions = prompt.kind === 'question' ? (prompt.questions ?? []) : [];
  const answers = questions.length > 0 ? answersOf(questions, picks) : null;
  const left = minutesLeft(prompt, now);

  const answer = async (body: Answer, done: string) => {
    setWorking(true);
    setProblem(null);
    try {
      await trusted(() => answerPrompt(hub, prompt.id, body));
      toast.show({ text: done });
      void queryClient.invalidateQueries({ queryKey: PROMPTS_KEY });
    } catch (error) {
      setProblem(remoteErrorText(error));
      const code = serverCode(error);
      if (code === 'answered' || code === 'expired' || code === 'canceled') {
        void queryClient.invalidateQueries({ queryKey: PROMPTS_KEY });
      }
    } finally {
      setWorking(false);
    }
  };

  const deny = () => {
    const message = reason.trim();
    void answer({ decision: 'deny', ...(message ? { message } : {}) }, copy.denied);
  };

  return (
    <article className="remote-prompt" role="listitem" aria-label={promptTitle(prompt)} data-session={sessionId}>
      <header className="remote-prompt__head">
        <Icon name="attention" size={14} />
        <span className="t-headline">{promptTitle(prompt)}</span>
        {left !== null ? <span className="t-caption t-secondary">{copy.expires(left)}</span> : null}
      </header>
      {prompt.summary ? (
        <p className="remote-prompt__summary" data-hub-content>
          {prompt.summary}
        </p>
      ) : null}
      {prompt.detail ? (
        <pre className="remote-prompt__detail t-mono" data-hub-content>
          {prompt.detail}
        </pre>
      ) : null}
      {questions.map((question) => (
        <QuestionBlock
          key={question.question}
          question={question}
          pick={picks[question.question]}
          onPick={(pick) => setPicks((current) => ({ ...current, [question.question]: pick }))}
        />
      ))}
      {questions.length === 0 ? (
        <input
          className="field__input remote-prompt__reason"
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          placeholder={copy.reason}
          aria-label={copy.reason}
          maxLength={1000}
        />
      ) : null}
      {problem ? (
        <p className="field__error" role="alert">
          {problem}
        </p>
      ) : null}
      <div className="remote-prompt__actions">
        <button type="button" className="button" onClick={deny} disabled={working}>
          {copy.deny}
        </button>
        {questions.length > 0 ? (
          <button
            type="button"
            className="button button--primary"
            disabled={working || answers === null}
            onClick={() => answers && void answer({ decision: 'allow', answers }, copy.answered)}
          >
            {working ? copy.answering : copy.answer}
          </button>
        ) : (
          <button type="button" className="button button--primary" disabled={working} onClick={() => void answer({ decision: 'allow' }, copy.allowed)}>
            {copy.allow}
          </button>
        )}
      </div>
    </article>
  );
}

function QuestionBlock({
  question,
  pick,
  onPick,
}: {
  question: NonNullable<RemotePrompt['questions']>[number];
  pick: QuestionPick | undefined;
  onPick: (pick: QuestionPick) => void;
}) {
  const copy = remoteCopy.prompt;
  const groupId = useId();
  const picked = pick?.picked ?? [];
  return (
    <div className="remote-question">
      {question.header ? <span className="remote-question__header t-caption">{question.header}</span> : null}
      <p className="t-body" id={groupId} data-hub-content>
        {question.question}
      </p>
      <p className="t-caption t-secondary">{question.multi_select ? copy.multi : copy.single}</p>
      <div className="remote-question__options" role={question.multi_select ? 'group' : 'radiogroup'} aria-labelledby={groupId}>
        {question.options.map((option) => {
          const on = picked.includes(option.label);
          return (
            <button
              key={option.label}
              type="button"
              role={question.multi_select ? 'checkbox' : 'radio'}
              aria-checked={on}
              className={`remote-option${on ? ' is-checked' : ''}`}
              onClick={() => onPick(toggled(question, pick, option.label))}
            >
              <span className="remote-option__label" data-hub-content>
                {option.label}
              </span>
              {option.description ? (
                <span className="remote-option__description t-footnote t-secondary" data-hub-content>
                  {option.description}
                </span>
              ) : null}
            </button>
          );
        })}
      </div>
      <input
        className="field__input"
        value={pick?.own ?? ''}
        onChange={(event) => onPick({ picked: event.target.value.trim() ? [] : picked, own: event.target.value })}
        placeholder={copy.ownPlaceholder}
        aria-label={copy.own}
        maxLength={1000}
      />
    </div>
  );
}
