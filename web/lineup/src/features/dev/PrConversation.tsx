/**
 * A GitHub PR's conversation (DESIGN §6.3, the native `PullRequestConversationView`): its comments
 * and review threads as GitHub shows them now (`GET /dev/prs/{id}/conversation`, docs/hub-api.md
 * §7.4), with reply, comment and reactions when the server may act. Every action carries the head
 * commit shown here: a push in between and the server refuses it.
 */

import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { conversationQuery, REACTIONS, type Conversation, type PrComment, type PullRequest, type Reaction } from '../../api/dev';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { offersPrActions } from '../../api/sessionFeedback';
import { EmptyState, SkeletonRow } from '../../design/components';
import { commonCopy, errorMessage } from '../../shared/copy';
import { agoAge, parseInstant } from '../../shared/format';
import { useNow } from '../../shared/hooks';
import { DetailSection, type MenuEntry } from './components';
import { useDevCommands } from './commands';
import { devCopy } from './copy';
import { isFinal, prRef } from './model';

export const REACTION_EMOJI: Record<Reaction, string> = {
  '+1': '👍',
  '-1': '👎',
  laugh: '😄',
  confused: '😕',
  heart: '❤️',
  hooray: '🎉',
  rocket: '🚀',
  eyes: '👀',
};

export function useConversation(pr: { id: string; host: string; updated?: string | null }, enabled = true) {
  return useQuery({
    ...conversationQuery(hub, pr.id, pr.updated ?? ''),
    enabled: enabled && offersPrActions() && pr.host === 'github',
  });
}

/** Threads in the order they started: a conversation comment alone, a review comment with its replies. */
export function threadsOf(comments: PrComment[]): PrComment[][] {
  const threads = new Map<string, PrComment[]>();
  for (const comment of comments) {
    const root = comment.reply_to && threads.has(comment.reply_to) ? comment.reply_to : comment.id;
    threads.set(root, [...(threads.get(root) ?? []), comment]);
  }
  return [...threads.values()];
}

/** The PR's state entries for the action menu: ready or back to draft, close. */
export function stateEntries(
  pr: PullRequest,
  talk: Conversation | undefined,
  offline: boolean,
  c: { setDraft: (head: string, draft: boolean) => void; setState: (head: string, state: 'open' | 'closed') => void },
): MenuEntry[] {
  if (!talk || !talk.can_act || talk.state !== 'open' || isFinal(pr.status)) return [];
  return [
    talk.draft
      ? { label: devCopy.conversation.ready, onSelect: () => c.setDraft(talk.head, false), disabled: offline }
      : { label: devCopy.conversation.toDraft, onSelect: () => c.setDraft(talk.head, true), disabled: offline },
    { label: devCopy.conversation.close, onSelect: () => c.setState(talk.head, 'closed'), destructive: true, disabled: offline },
  ];
}

export function ConversationSection({ pr, offline }: { pr: PullRequest; offline: boolean }) {
  const commands = useDevCommands();
  const query = useConversation(pr);
  const now = useNow(60_000);
  const c = commands.pr(pr);
  const talk = query.data;
  const acts = talk?.can_act === true && !offline;

  if (!offersPrActions() || pr.host !== 'github') return null;
  return (
    <DetailSection title={devCopy.conversation.title} count={talk?.comments.length}>
      {talk ? (
        <>
          {talk.draft ? <p className="field__help">{devCopy.conversation.isDraft}</p> : null}
          {talk.comments.length === 0 ? <p className="dev-card__empty">{devCopy.conversation.none}</p> : null}
          <ul className="dev-rows dev-thread-list">
            {threadsOf(talk.comments).map((thread) => (
              <li key={thread[0]!.id} className="dev-thread">
                {thread[0]!.file ? (
                  <p className="dev-thread__place t-mono t-caption">
                    {thread[0]!.line ? devCopy.conversation.onLine(thread[0]!.file, thread[0]!.line) : thread[0]!.file}
                    {thread[0]!.outdated ? ` · ${devCopy.conversation.outdated}` : ''}
                  </p>
                ) : null}
                {thread.map((comment) => (
                  <CommentRow
                    key={comment.id}
                    comment={comment}
                    now={now}
                    acts={acts}
                    onReact={(content) => c.react(talk.head, comment.id, content)}
                  />
                ))}
                {acts && thread[0]!.kind === 'review' ? (
                  <button
                    type="button"
                    className="button button--plain"
                    onClick={() =>
                      c.comment(
                        { head: talk.head, reply_to: thread[0]!.id },
                        devCopy.conversation.replyTo(thread[0]!.author, thread[0]!.file ?? prRef(pr)),
                      )
                    }
                  >
                    {devCopy.conversation.reply}
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
          {talk.truncated ? <p className="field__help">{devCopy.conversation.truncated}</p> : null}
          {acts ? (
            <div className="dev-thread__actions">
              <button type="button" className="button" onClick={() => c.comment({ head: talk.head }, prRef(pr))}>
                {devCopy.conversation.comment}
              </button>
              <ReactionPicker label={devCopy.conversation.reactPr} onPick={(content) => c.react(talk.head, 'pr', content)} />
            </div>
          ) : talk.can_act ? null : (
            <p className="field__help">{devCopy.conversation.readOnly}</p>
          )}
        </>
      ) : query.error ? (
        <EmptyState action={{ label: commonCopy.retry, onClick: () => void query.refetch() }}>
          {isHubError(query.error) ? errorMessage(query.error) : commonCopy.error.unknown}
        </EmptyState>
      ) : (
        <ul className="list-section__rows" aria-busy="true" aria-label={devCopy.conversation.loading}>
          {[0, 1].map((seed) => (
            <SkeletonRow key={seed} seed={seed} />
          ))}
        </ul>
      )}
    </DetailSection>
  );
}

function CommentRow({
  comment,
  now,
  acts,
  onReact,
}: {
  comment: PrComment;
  now: Date;
  acts: boolean;
  onReact: (content: Reaction) => void;
}) {
  const at = parseInstant(comment.at);
  const shown = REACTIONS.filter((name) => (comment.reactions[name] ?? 0) > 0);
  return (
    <div className="dev-comment">
      <p className="dev-comment__head">
        <span className="dev-comment__author">{comment.author}</span>
        {comment.bot ? <span className="t-caption"> · {devCopy.conversation.bot}</span> : null}
        {at ? <span className="t-caption"> · {agoAge(at, now)}</span> : null}
      </p>
      <p className="dev-comment__text">{comment.text}</p>
      <div className="dev-comment__reactions">
        {shown.map((name) => (
          <span key={name} className="dev-reaction" aria-label={devCopy.conversation.reactionCount(devCopy.reaction[name] ?? name, comment.reactions[name] ?? 0)}>
            {REACTION_EMOJI[name]} {comment.reactions[name]}
          </span>
        ))}
        {acts ? <ReactionPicker label={devCopy.conversation.reactTo(comment.author)} onPick={onReact} /> : null}
      </div>
    </div>
  );
}

function ReactionPicker({ label, onPick }: { label: string; onPick: (content: Reaction) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <span className="dev-reaction-picker">
      <button type="button" className="button button--plain" aria-expanded={open} onClick={() => setOpen((v) => !v)} aria-label={label}>
        {devCopy.conversation.react}
      </button>
      {open ? (
        <span role="group" aria-label={label} className="dev-reaction-picker__choices">
          {REACTIONS.map((name) => (
            <button
              key={name}
              type="button"
              className="button button--plain"
              aria-label={devCopy.reaction[name] ?? name}
              onClick={() => {
                setOpen(false);
                onPick(name);
              }}
            >
              {REACTION_EMOJI[name]}
            </button>
          ))}
        </span>
      ) : null}
    </span>
  );
}
