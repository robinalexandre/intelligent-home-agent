/**
 * What each Dev action does, given once for the action bars, their menus and the keys (the
 * native `DevRowActions.swift` and the detail views): the undoable writes behind a toast, the
 * host actions behind a confirmation dialog, leaving the app for the host.
 */

import { useMemo } from 'react';
import { useNavigate } from 'react-router';
import {
  approvePullRequest,
  mergePullRequest,
  postReaction,
  rerunBuild,
  rerunCheck,
  setDraft,
  setPrState,
  type CommentBody,
  type Reaction,
  type Build,
  type Issue,
  type PullRequest,
  type RecentPR,
  type ReviewRequest,
} from '../../api/dev';
import { draftHandoff } from '../../api/delegate';
import type { HunkRef } from '../../api/sessionFeedback';
import { hub } from '../../api/hub';
import { paths } from '../../app/links';
import { devCopy } from './copy';
import { useDevUi } from './DevUi';
import { issueRef, prRef, rerunnableChecks, runTitle } from './model';
import { useDevActions } from './useDev';
import { devWrites, putBuild, putPr } from './writes';

export function useDevCommands() {
  const actions = useDevActions();
  const ui = useDevUi();
  const navigate = useNavigate();

  return useMemo(() => {
    const pr = (item: PullRequest) => {
      const ref = prRef(item);
      return {
        markRead: (silent = false) => actions.quietly(devWrites.markRead(hub, item.id), silent),
        acknowledge: () => actions.undoable(devCopy.toast.acked(ref), devWrites.acknowledge(hub, item.id)),
        acknowledgeOptions: (asksDate = false) =>
          ui.open({ kind: 'ack', prId: item.id, ref, repo: item.repo, asksDate }),
        reactivate: () => actions.undoable(devCopy.toast.reactivated(ref), devWrites.unacknowledge(hub, item.id)),
        park: () => ui.open({ kind: 'park', prId: item.id, ref }),
        resume: () => actions.undoable(devCopy.toast.resumed(ref), devWrites.unpark(hub, item.id)),
        stopWatching: (leave: boolean) => {
          if (leave) navigate(paths.pullRequests());
          actions.undoable(devCopy.toast.stopped(ref), devWrites.stopWatching(hub, item.id), () => {
            if (leave) navigate(paths.pr(item.id));
          });
        },
        acknowledgeRepo: () =>
          actions.undoable(devCopy.toast.ackedRepo(item.repo), devWrites.acknowledgeRepo(hub, item.repo, item.host)),
        delegate: () =>
          ui.open({
            kind: 'delegate',
            about: { kind: 'pr', id: item.id },
            mode: item.attention ? 'fix' : 'review',
            space: item.space,
          }),
        sendCi: (check?: string) =>
          ui.open({
            kind: 'toSession',
            request: { about: { kind: 'pr', id: item.id }, topic: 'ci', ...(check !== undefined ? { check } : {}) },
          }),
        sendComment: (text: string) =>
          ui.open({ kind: 'toSession', request: { about: { kind: 'pr', id: item.id }, topic: 'comment', comment: text } }),
        sendConflict: () =>
          ui.open({ kind: 'toSession', request: { about: { kind: 'pr', id: item.id }, topic: 'conflict' } }),
        explainHunk: (hunk: HunkRef) =>
          ui.open({ kind: 'toSession', request: { about: { kind: 'pr', id: item.id }, topic: 'hunk', hunk } }),
        askHunk: (hunk: HunkRef) => ui.open({ kind: 'askHunk', prId: item.id, hunk }),
        comment: (body: Omit<CommentBody, 'text'>, subject: string) =>
          ui.open({ kind: 'comment', prId: item.id, subject, body }),
        react: (head: string, on: string, content: Reaction) =>
          void actions.host(devCopy.conversation.reacted, () => postReaction(hub, item.id, head, on, content)),
        setDraft: (head: string, draft: boolean) =>
          ui.open({
            kind: 'confirm',
            title: draft
              ? devCopy.conversation.confirmDraft(ref, head.slice(0, 7))
              : devCopy.conversation.confirmReady(ref, head.slice(0, 7)),
            button: draft ? devCopy.conversation.toDraft : devCopy.conversation.ready,
            onConfirm: () =>
              void actions.host(
                draft ? devCopy.conversation.drafted(ref) : devCopy.conversation.readied(ref),
                () => setDraft(hub, item.id, head, draft),
                (data, answer) => putPr(data, answer.pr),
              ),
          }),
        setState: (head: string, state: 'open' | 'closed') =>
          ui.open({
            kind: 'confirm',
            title:
              state === 'closed'
                ? devCopy.conversation.confirmClose(ref, head.slice(0, 7))
                : devCopy.conversation.confirmReopen(ref, head.slice(0, 7)),
            button: state === 'closed' ? devCopy.conversation.close : devCopy.conversation.reopen,
            destructive: state === 'closed',
            onConfirm: () =>
              void actions.host(
                state === 'closed' ? devCopy.conversation.closed(ref) : devCopy.conversation.reopened(ref),
                () => setPrState(hub, item.id, head, state),
                (data, answer) => putPr(data, answer.pr),
              ),
          }),
        copyPrompt: async () => {
          try {
            const draft = await draftHandoff(hub, {
              about: { kind: 'pr', id: item.id },
              mode: item.attention ? 'fix' : 'review',
            });
            await actions.copy(draft.prompt, devCopy.toast.promptCopied);
          } catch (error) {
            actions.failed(error);
          }
        },
        open: () => actions.open(item.url),
        copyLink: () => void actions.copy(item.url, devCopy.toast.linkCopied),
        approve: () =>
          ui.open({
            kind: 'confirm',
            title: devCopy.confirm.approve(ref),
            button: devCopy.action.approve,
            onConfirm: () =>
              void actions.host(devCopy.toast.approved(ref), () => approvePullRequest(hub, item.id), (data, answer) =>
                putPr(data, answer.pr),
              ),
          }),
        merge: () =>
          ui.open({
            kind: 'confirm',
            title: devCopy.confirm.merge(ref, item.target),
            button: devCopy.confirm.mergeButton,
            onConfirm: () =>
              void actions.host(devCopy.toast.merged(ref), () => mergePullRequest(hub, item.id), (data, answer) =>
                putPr(data, answer.pr),
              ),
          }),
        rerunCheck: (name: string) =>
          ui.open({
            kind: 'confirm',
            title: devCopy.confirm.rerunCheck(name, ref),
            button: devCopy.action.rerun,
            onConfirm: () =>
              void actions.host(devCopy.toast.rerun(name), () => rerunCheck(hub, item.id, name), (data, answer) =>
                putPr(data, answer.pr),
              ),
          }),
        rerunCi: () =>
          ui.open({
            kind: 'confirm',
            title: devCopy.confirm.rerunCi(ref),
            button: devCopy.action.rerun,
            onConfirm: () =>
              void actions.host(devCopy.toast.rerunCi, async () => {
                let last: { pr: PullRequest } | null = null;
                for (const check of rerunnableChecks(item)) last = await rerunCheck(hub, item.id, check.name);
                return last;
              }, (data, answer) => (answer ? putPr(data, answer.pr) : data)),
          }),
      };
    };

    const review = (item: ReviewRequest) => {
      const ref = prRef(item);
      return {
        open: () => actions.open(item.url),
        copyLink: () => void actions.copy(item.url, devCopy.toast.linkCopied),
        track: (leave: boolean) => {
          if (leave) navigate(paths.reviews());
          actions.undoable(devCopy.toast.tracked(ref), devWrites.track(hub, item.id), () => {
            if (leave) navigate(paths.review(item.id));
          });
        },
        delegate: () =>
          ui.open({ kind: 'delegate', about: { kind: 'review', id: item.id }, mode: 'review', space: item.space }),
        approve: () =>
          ui.open({
            kind: 'confirm',
            title: devCopy.confirm.approve(ref),
            button: devCopy.action.approve,
            onConfirm: () => {
              void actions
                .host(devCopy.toast.approved(ref), () => approvePullRequest(hub, item.id), (data, answer) => ({
                  ...putPr(data, answer.pr),
                  reviews: data.reviews.filter((r) => r.id !== item.id),
                }))
                .then((answer) => {
                  if (answer) navigate(paths.pr(answer.pr.id), { replace: true });
                });
            },
          }),
      };
    };

    const run = (item: Build) => {
      const title = runTitle(item);
      return {
        acknowledge: () => actions.undoable(devCopy.toast.runAcked(title), devWrites.acknowledgeRun(hub, item.id, null)),
        acknowledgeOptions: () => ui.open({ kind: 'ackRun', runId: item.id, title }),
        reactivate: () => actions.undoable(devCopy.toast.runReactivated(title), devWrites.unacknowledgeRun(hub, item.id)),
        rerun: () =>
          ui.open({
            kind: 'confirm',
            title: devCopy.confirm.rerunRun(title),
            button: devCopy.action.rerun,
            onConfirm: () =>
              void actions.host(devCopy.toast.rerun(title), () => rerunBuild(hub, item.id), (data, answer) =>
                putBuild(data, answer.build),
              ),
          }),
        diagnose: () =>
          ui.open({ kind: 'delegate', about: { kind: 'build', id: item.id }, mode: 'diagnose', space: item.space }),
        sendCi: () => ui.open({ kind: 'toSession', request: { about: { kind: 'build', id: item.id }, topic: 'ci' } }),
        open: () => actions.open(item.url),
        copyLink: () => void actions.copy(item.url, devCopy.toast.linkCopied),
      };
    };

    const issue = (item: Issue) => {
      const ref = issueRef(item);
      return {
        markRead: (silent = false) => actions.quietly(devWrites.markIssueRead(hub, item.id), silent),
        stopWatching: (leave: boolean) => {
          if (leave) navigate(paths.issues());
          actions.undoable(devCopy.toast.issueStopped(ref), devWrites.dismissIssue(hub, item.id), () => {
            if (leave) navigate(paths.issue(item.id));
          });
        },
        stopWatchingRepo: (repo: string) =>
          ui.open({
            kind: 'confirm',
            title: devCopy.confirm.dismissRepo(repo),
            button: devCopy.action.stopWatching,
            destructive: true,
            onConfirm: () => actions.undoable(devCopy.toast.issuesRepo(repo), devWrites.dismissIssuesOfRepo(hub, repo)),
          }),
        open: () => actions.open(item.url),
        copyLink: () => void actions.copy(item.url, devCopy.toast.linkCopied),
      };
    };

    const recent = (item: RecentPR) => {
      const ref = prRef(item);
      return {
        reopen: (head: string) =>
          ui.open({
            kind: 'confirm',
            title: devCopy.conversation.confirmReopen(ref, head.slice(0, 7)),
            button: devCopy.conversation.reopen,
            onConfirm: () =>
              void actions.host(devCopy.conversation.reopened(ref), () => setPrState(hub, item.id, head, 'open'), (data, answer) =>
                putPr(data, answer.pr),
              ),
          }),
      };
    };

    return { pr, review, run, issue, recent, actions, ui };
  }, [actions, navigate, ui]);
}

export type DevCommands = ReturnType<typeof useDevCommands>;
