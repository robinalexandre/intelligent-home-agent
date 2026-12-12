/**
 * A session read like a document (DESIGN §6.7): the header, then prompts, replies, tools and
 * markers in a 680 px reading column, loaded by pages around where it opens and drawn only
 * near the viewport. "Sommaire" (the prompts) and the sub-agents in a side panel, find with
 * next / previous over the whole stream, chevrons between prompts, and the session's
 * actions: « Reprendre » (the resume command), « Confier à Claude », its PRs.
 */

import { useQueryClient } from '@tanstack/react-query';
import {
  useCallback,
  useDeferredValue,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from 'react';
import { Link, useNavigate } from 'react-router';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import type { SessionSummary } from '../../api/overview';
import type { Message, MessageAgent, OutlineEntry, SessionAgent, SessionDetail } from '../../api/sessions';
import { EmptyState, SkeletonRow } from '../../design/components';
import { Icon } from '../../design/Icon';
import { JumpToBottom } from '../../design/JumpToBottom';
import { commonCopy, errorMessage } from '../../shared/copy';
import { clock, parseInstant } from '../../shared/format';
import { useNarrow, useNow } from '../../shared/hooks';
import { useToast } from '../../shared/toast';
import { sessionsCopy } from './copy';
import { paths } from '../../app/links';
import { DelegateDialog } from './DelegateDialog';
import { remoteCopy } from './remote/copy';
import { useRemoteStatus } from './remote/queries';
import { RemoteDock } from './remote/RemoteDock';
import { Glyph } from './Glyph';
import { listPath, transcriptPath } from './links';
import {
  entrypointLabel,
  fold,
  isPrompt,
  kindLabel,
  placeOf,
  plainRedacted,
  prLabel,
  resumeCommand,
  safeUrl,
  searchableText,
  sessionDuration,
  sessionTitle,
  spanText,
  displayTitle,
} from './model';
import { copyText, useSessionDetail } from './queries';
import { AgentLink, isLong, LabelledAnswer, Marker, PromptBlock, ReplyBlock, ToolsLine, type BlockContext } from './TranscriptBlocks';
import { TranscriptLoader, type TranscriptState } from './transcriptLoader';
import { VirtualList, type RowKey, type VirtualListHandle } from './VirtualList';

const EMPTY_STATE: TranscriptState = {
  phase: 'loading',
  error: null,
  messages: [],
  total: 0,
  loadingEarlier: false,
  loadingLater: false,
  failedTop: false,
  failedBottom: false,
  coverage: 'part',
};
const noSubscribe = () => () => undefined;
const HEADER = 'header';
const EDGE_TOP = 'edge-top';
const EDGE_BOTTOM = 'edge-bottom';
const FOOTER = 'footer';
const HIGHLIGHT_MS = 2000;

const foldedText = new WeakMap<Message, string>();
function foldedOf(message: Message): string {
  let text = foldedText.get(message);
  if (text === undefined) {
    text = fold(searchableText(message) ?? '');
    foldedText.set(message, text);
  }
  return text;
}

function estimateMessage(message: Message): number {
  const length = message.text?.length ?? 0;
  const lines = Math.ceil(Math.min(length, 2400) / 80) + (message.text?.split('\n').length ?? 1);
  switch (message.kind) {
    case 'prompt':
    case 'command':
    case 'shell':
      return 64 + lines * 19;
    case 'tools':
      return 44 + (message.agent ? 70 : 0);
    case 'turn':
      return 28;
    case 'compact':
      return 44;
    default:
      return 24 + lines * 20;
  }
}

function topSpacing(message: Message, previous: Message | undefined): number {
  if (!previous) return 8;
  switch (message.kind) {
    case 'prompt':
    case 'command':
    case 'shell':
      return previous.kind === 'turn' ? 16 : 24;
    case 'turn':
      return 8;
    case 'compact':
      return 20;
    case 'tools':
      return previous.kind === 'tools' ? 8 : 12;
    default:
      return 16;
  }
}

function launchedAgents(message: Message): MessageAgent[] {
  const agents: MessageAgent[] = [];
  const seen = new Set<string>();
  for (const agent of [message.agent, ...(message.tools ?? []).map((tool) => tool.agent)]) {
    if (agent && !seen.has(agent.stream)) {
      seen.add(agent.stream);
      agents.push(agent);
    }
  }
  return agents;
}

export interface TranscriptViewProps {
  sessionId: string;
  stream: string;
  message: number | null;
  keep: URLSearchParams;
  /** Bumped by Ctrl/⌘ F on the screen. */
  findSignal: number;
}

export function TranscriptView({ sessionId, stream, message, keep, findSignal }: TranscriptViewProps) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const narrow = useNarrow(980);
  const now = useNow(60_000);
  const isAgent = stream !== 'main';

  const [loader, setLoader] = useState<TranscriptLoader | null>(null);
  useEffect(() => {
    const created = new TranscriptLoader(hub, queryClient, { sessionId, stream, message });
    setLoader(created);
    void created.start();
    return () => created.dispose();
    // A new message in the same stream is revealed in place, below.
  }, [sessionId, stream, queryClient]);
  const state = useSyncExternalStore(loader?.subscribe ?? noSubscribe, loader?.getSnapshot ?? (() => EMPTY_STATE));

  const detailQuery = useSessionDetail(sessionId);
  const detail: SessionDetail | undefined = detailQuery.data;
  const session = detail?.session;
  const agent = isAgent ? detail?.agents.find((a) => a.stream === stream) : undefined;

  const list = useRef<VirtualListHandle>(null);
  const [topKey, setTopKey] = useState<RowKey | null>(null);
  const [highlighted, setHighlighted] = useState<number | null>(null);
  const [panel, setPanel] = useState<'outline' | 'agents' | null>(null);
  const [findOpen, setFindOpen] = useState(false);
  const [findText, setFindText] = useState('');
  const [current, setCurrent] = useState<number | null>(null);
  const [unfoldedText, setUnfoldedText] = useState<ReadonlySet<number>>(new Set());
  const [unfoldedTools, setUnfoldedTools] = useState<ReadonlySet<number>>(new Set());
  const [retentionNote, setRetentionNote] = useState<number | null>(null);
  const [showsInfo, setShowsInfo] = useState(false);
  const [delegating, setDelegating] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [nearEnd, setNearEnd] = useState(true);
  const [seenTail, setSeenTail] = useState(-1);
  const [awaitingEnd, setAwaitingEnd] = useState(false);
  const findInput = useRef<HTMLInputElement>(null);
  const anchored = useRef<string | null>(null);
  /** Until the first jump lands, the loading edges wait: the top of the window is not in view. */
  const [landed, setLanded] = useState(message === null);

  const messages = state.messages;
  const firstIndex = messages[0]?.index ?? null;
  const lastIndex = messages.length > 0 ? messages[messages.length - 1]!.index : null;
  const hasEarlier = (firstIndex ?? 0) > 0;
  const hasLater = (lastIndex ?? -1) < state.total - 1;
  const tail = state.total - 1;
  const atEnd = nearEnd && !hasLater;

  // What arrives after the reader left the end is unread; the first read starts the count.
  useEffect(() => {
    if (state.phase === 'loaded' && (atEnd || seenTail < 0)) setSeenTail(tail);
  }, [atEnd, seenTail, state.phase, tail]);
  const unread = atEnd || seenTail < 0 ? 0 : Math.max(0, tail - seenTail);

  const toEnd = () => {
    if (!hasLater) {
      list.current?.scrollToEnd();
      return;
    }
    if (!loader) return;
    setAwaitingEnd(true);
    void loader.reveal(tail).then((ok) => {
      if (!ok) setAwaitingEnd(false);
    });
  };
  useEffect(() => {
    if (!awaitingEnd || hasLater) return;
    setAwaitingEnd(false);
    list.current?.scrollToEnd();
  }, [awaitingEnd, hasLater]);

  const jump = useCallback((index: number, align: 'start' | 'center' = 'start') => {
    list.current?.scrollToKey(index, align);
  }, []);

  const highlight = useCallback((index: number) => {
    setHighlighted(index);
    window.setTimeout(() => setHighlighted((value) => (value === index ? null : value)), HIGHLIGHT_MS);
  }, []);

  const reveal = useCallback(
    async (index: number, align: 'start' | 'center' = 'start') => {
      if (!loader) return false;
      const ok = await loader.reveal(index);
      if (ok) jump(index, align);
      return ok;
    },
    [loader, jump],
  );

  // Open at the message the link names, highlighted once; a later `?m=` in the same stream
  // is revealed in place.
  useEffect(() => {
    if (state.phase !== 'loaded' || message === null || !loader) return;
    const key = `${sessionId}/${stream}/${message}`;
    if (anchored.current === key) return;
    anchored.current = key;
    void reveal(message).then((ok) => {
      if (ok) highlight(message);
      setLanded(true);
    });
  }, [state.phase, message, sessionId, stream, loader, reveal, highlight]);

  // 404: the session is gone. Say so, and go back to the list (DESIGN §10).
  const left = useRef(false);
  useEffect(() => {
    if (state.phase === 'failed' && isHubError(state.error, 'not_found') && !left.current) {
      left.current = true;
      toast.show({ text: commonCopy.error.notFound });
      void queryClient.invalidateQueries({ queryKey: ['sessions', 'list'] });
      navigate(listPath(keep), { replace: true });
    }
  }, [state.phase, state.error, toast, queryClient, navigate, keep]);

  // --- Find --------------------------------------------------------------------------------

  const needle = useDeferredValue(fold(findText.trim()));
  const matches = useMemo(() => {
    if (!needle) return [];
    const found: number[] = [];
    for (const item of messages) if (foldedOf(item).includes(needle)) found.push(item.index);
    return found;
  }, [messages, needle]);

  useEffect(() => {
    setCurrent((value) => (value !== null && matches.includes(value) ? value : (matches[0] ?? null)));
  }, [matches]);

  useEffect(() => {
    if (current !== null && findOpen) jump(current, 'center');
  }, [current, findOpen, jump]);

  const openFind = useCallback(() => {
    setFindOpen(true);
    window.setTimeout(() => findInput.current?.focus(), 0);
    void loader?.loadWholeStream();
  }, [loader]);

  const closeFind = () => {
    setFindOpen(false);
    setFindText('');
    setCurrent(null);
  };

  const seenSignal = useRef(findSignal);
  useEffect(() => {
    if (findSignal === seenSignal.current) return;
    seenSignal.current = findSignal;
    openFind();
  }, [findSignal, openFind]);

  const step = (by: 1 | -1) => {
    if (matches.length === 0) return;
    const position = current === null ? -1 : matches.indexOf(current);
    const next = position === -1 ? (by > 0 ? 0 : matches.length - 1) : (position + by + matches.length) % matches.length;
    setCurrent(matches[next]!);
    jump(matches[next]!, 'center');
  };

  const onFindKey = (event: ReactKeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter' || (event.key.toLowerCase() === 'g' && (event.metaKey || event.ctrlKey))) {
      event.preventDefault();
      step(event.shiftKey ? -1 : 1);
    } else if (event.key === 'Escape') {
      event.preventDefault();
      closeFind();
    }
  };

  // --- Prompts -----------------------------------------------------------------------------

  const outline: OutlineEntry[] = useMemo(() => {
    if (!isAgent) return detail?.outline ?? [];
    return messages
      .filter((item) => item.role === 'user' && item.kind === 'prompt')
      .map((item) => ({ index: item.index, ts: item.ts, text: (item.text ?? '').slice(0, 140) }));
  }, [isAgent, detail, messages]);

  const stops = useMemo(() => {
    const outlined = outline.map((entry) => entry.index);
    return outlined.length > 0 ? outlined : messages.filter(isPrompt).map((item) => item.index);
  }, [outline, messages]);

  const topIndex = typeof topKey === 'number' ? topKey : topKey === HEADER ? -1 : null;
  const currentPrompt = topIndex === null || topIndex < 0 ? stops[0] : [...stops].reverse().find((s) => s <= topIndex);
  const previousPrompt = topIndex === null || topIndex < 0 ? undefined : [...stops].reverse().find((s) => s < topIndex);
  const nextPrompt = stops.find((s) => s > (topIndex ?? -1));

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!event.altKey || (event.key !== 'ArrowUp' && event.key !== 'ArrowDown')) return;
      const target = event.key === 'ArrowUp' ? previousPrompt : nextPrompt;
      if (target === undefined) return;
      event.preventDefault();
      void reveal(target);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [previousPrompt, nextPrompt, reveal]);

  // --- Actions -----------------------------------------------------------------------------

  const copy = useCallback(
    async (text: string, done: string) => {
      const ok = await copyText(text);
      toast.show({ text: ok ? done : sessionsCopy.action.copyFailed });
    },
    [toast],
  );
  const onCopyCode = useCallback((text: string) => void copy(text, sessionsCopy.action.codeCopied), [copy]);
  const command = isAgent ? null : resumeCommand(sessionId);
  const remote = useRemoteStatus().data ?? null;
  const onRemoteActivity = useCallback(() => {
    void loader?.refreshTail();
    void queryClient.invalidateQueries({ queryKey: ['sessions', 'detail', sessionId] });
  }, [loader, queryClient, sessionId]);

  // --- Rows --------------------------------------------------------------------------------

  const keys = useMemo(() => {
    const result: RowKey[] = [HEADER];
    if (state.phase === 'loaded' && hasEarlier) result.push(EDGE_TOP);
    for (const item of messages) result.push(item.index);
    if (state.phase === 'loaded' && hasLater) result.push(EDGE_BOTTOM);
    result.push(FOOTER);
    return result;
  }, [messages, hasEarlier, hasLater, state.phase]);

  const positions = useMemo(() => {
    const map = new Map<number, number>();
    messages.forEach((item, position) => map.set(item.index, position));
    return map;
  }, [messages]);

  const estimate = useCallback(
    (row: number) => {
      const key = keys[row];
      if (key === HEADER) return 150;
      if (key === EDGE_TOP || key === EDGE_BOTTOM) return 100;
      if (key === FOOTER) return 120;
      const position = typeof key === 'number' ? positions.get(key) : undefined;
      const item = position === undefined ? undefined : messages[position];
      return item ? estimateMessage(item) + topSpacing(item, messages[position! - 1]) : 60;
    },
    [keys, positions, messages],
  );

  const context: BlockContext = { inAgent: isAgent, needle: findOpen && needle ? needle : undefined, onCopy: onCopyCode };

  const toggle = (set: ReadonlySet<number>, index: number) => {
    const next = new Set(set);
    if (next.has(index)) next.delete(index);
    else next.add(index);
    return next;
  };

  const openAgent = (target: MessageAgent | SessionAgent) =>
    navigate(transcriptPath(sessionId, { agent: target.stream }, keep));

  const renderMessage = (item: Message, previous: Message | undefined) => {
    const unfolded = unfoldedText.has(item.index) || current === item.index || highlighted === item.index;
    const onToggleFold = () => setUnfoldedText((set) => toggle(set, item.index));
    let body: ReactNode = null;
    if (isPrompt(item)) {
      body = <PromptBlock message={item} context={context} unfolded={unfolded} onToggleFold={onToggleFold} />;
    } else if (item.kind === 'tools') {
      const agents = launchedAgents(item);
      const toolsOpen = unfoldedTools.has(item.index);
      body = (
        <div className="msg-tools">
          {agents.length === 0 || (item.tools?.length ?? 0) > agents.length ? (
            <ToolsLine
              message={item}
              unfolded={toolsOpen}
              needle={context.needle}
              showsRetentionNote={retentionNote === item.index}
              onToggle={() => {
                setUnfoldedTools((set) => toggle(set, item.index));
                if (!toolsOpen && retentionNote === null) setRetentionNote(item.index);
              }}
            />
          ) : null}
          {agents.map((launched) => (
            <AgentLink
              key={launched.stream}
              agent={launched}
              messages={detail?.agents.find((a) => a.stream === launched.stream)?.messages}
              onOpen={() => openAgent(launched)}
            />
          ))}
        </div>
      );
    } else if (item.kind === 'question' || item.kind === 'plan') {
      body = <LabelledAnswer message={item} context={context} unfolded={unfolded} onToggleFold={onToggleFold} />;
    } else if (item.role === 'marker' || item.kind === 'compact' || item.kind === 'turn' || item.kind === 'away') {
      body = <Marker message={item} needle={context.needle} />;
    } else if (item.text) {
      body =
        item.kind === 'text' ? (
          <ReplyBlock text={item.text} context={context} unfolded={unfolded} onToggleFold={onToggleFold} />
        ) : (
          <LabelledAnswer message={item} context={context} unfolded={unfolded} onToggleFold={onToggleFold} />
        );
    }
    const text = searchableText(item);
    const classes = [
      'msg',
      `msg--${item.kind}`,
      current === item.index ? 'is-match' : '',
      highlighted === item.index ? 'is-highlighted' : '',
      isLong(item.text) ? 'is-long' : '',
    ]
      .filter(Boolean)
      .join(' ');
    return (
      <div className="transcript__column" style={{ paddingTop: topSpacing(item, previous) }}>
        <article className={classes} data-message={item.index} aria-current={current === item.index ? 'true' : undefined}>
          {body}
          {text && item.kind !== 'turn' && item.kind !== 'compact' ? (
            <button
              type="button"
              className="button button--icon msg__copy"
              aria-label={sessionsCopy.action.copyMessage}
              title={sessionsCopy.action.copyMessage}
              onClick={() => void copy(plainRedacted(text), sessionsCopy.action.messageCopied)}
            >
              <Glyph name="copy" size={13} />
            </button>
          ) : null}
        </article>
      </div>
    );
  };

  const render = (row: number): ReactNode => {
    const key = keys[row];
    if (key === HEADER) {
      return (
        <div className="transcript__column">
          <TranscriptHeader
            session={session}
            agent={agent}
            stream={stream}
            sessionId={sessionId}
            keep={keep}
            now={now}
            loaded={state.phase === 'loaded' && !hasEarlier && !hasLater ? messages : null}
            showsInfo={showsInfo}
            onInfo={() => setShowsInfo((value) => !value)}
          />
        </div>
      );
    }
    if (key === EDGE_TOP || key === EDGE_BOTTOM) {
      const top = key === EDGE_TOP;
      return (
        <EdgeRow
          ready={landed}
          failed={top ? state.failedTop : state.failedBottom}
          at={top ? firstIndex : lastIndex}
          label={top ? sessionsCopy.transcript.earlier : sessionsCopy.transcript.later}
          onLoad={() => void (top ? loader?.loadEarlier() : loader?.loadLater())}
        />
      );
    }
    if (key === FOOTER) return <div className="transcript__end" aria-hidden="true" />;
    const position = typeof key === 'number' ? positions.get(key) : undefined;
    const item = position === undefined ? undefined : messages[position];
    return item ? renderMessage(item, messages[position! - 1]) : null;
  };

  // --- Layout ------------------------------------------------------------------------------

  let content: ReactNode;
  if (state.phase === 'failed' && messages.length === 0) {
    const error = state.error;
    content = (
      <div className="transcript__column transcript__state">
        <EmptyState action={{ label: commonCopy.retry, onClick: () => void loader?.retry() }}>
          {isHubError(error, 'offline') ? commonCopy.state.offlineEmpty : error ? errorMessage(error) : commonCopy.error.unknown}
        </EmptyState>
      </div>
    );
  } else if (messages.length === 0 && state.phase === 'loading') {
    content = (
      <div className="transcript__scroll" aria-busy="true" aria-label={sessionsCopy.transcript.loading}>
        <div className="transcript__column">
          <TranscriptHeader
            session={session}
            agent={agent}
            stream={stream}
            sessionId={sessionId}
            keep={keep}
            now={now}
            loaded={null}
            showsInfo={false}
            onInfo={() => undefined}
          />
          <ul className="transcript__skeleton">
            {Array.from({ length: 5 }, (_, index) => (
              <SkeletonRow key={index} seed={index} />
            ))}
          </ul>
        </div>
      </div>
    );
  } else {
    content = (
      <VirtualList
        ref={list}
        keys={keys}
        estimate={estimate}
        render={render}
        onTopChange={setTopKey}
        onAtEndChange={setNearEnd}
        className="transcript__scroll"
        label={sessionsCopy.transcript.messages}
        jumpMargin={findOpen ? 24 : 12}
      />
    );
  }

  const title = isAgent
    ? sessionsCopy.agent.title(agent?.description ?? agent?.type ?? sessionsCopy.agent.name)
    : session
      ? sessionTitle(session)
      : sessionsCopy.title;
  const prs = (session?.prs ?? []).filter((pr) => safeUrl(pr.url));
  const agentCount = detail?.agents.length ?? 0;
  const findCount =
    state.coverage === 'loading'
      ? sessionsCopy.find.progress(messages.length, state.total)
      : needle
        ? current !== null && matches.includes(current)
          ? sessionsCopy.find.count(matches.indexOf(current) + 1, matches.length)
          : sessionsCopy.find.none
        : '';

  return (
    <div className={`transcript${panel ? ' has-panel' : ''}${narrow ? ' is-narrow' : ''}`}>
      <div className="transcript__toolbar" role="toolbar" aria-label={title}>
        {isAgent ? (
          <Link to={transcriptPath(sessionId, {}, keep)} className="button button--plain transcript__back">
            <Glyph name="arrowRight" size={13} className="is-mirrored" />
            {sessionsCopy.agent.back}
          </Link>
        ) : null}
        <span className="transcript__toolbar-title t-headline">{title}</span>
        <div className="transcript__actions">
          {outline.length > 0 ? (
            <ToolButton
              icon="outline"
              label={sessionsCopy.outline.title}
              pressed={panel === 'outline'}
              onClick={() => setPanel((value) => (value === 'outline' ? null : 'outline'))}
            />
          ) : null}
          {!isAgent && agentCount > 0 ? (
            <ToolButton
              icon="branch"
              label={sessionsCopy.agent.list}
              badge={agentCount}
              pressed={panel === 'agents'}
              onClick={() => setPanel((value) => (value === 'agents' ? null : 'agents'))}
            />
          ) : null}
          <ToolButton icon="search" label={sessionsCopy.find.open} pressed={findOpen} onClick={() => (findOpen ? closeFind() : openFind())} shortcut="Ctrl F" />
          {command ? (
            <button
              type="button"
              className="button transcript__resume"
              onClick={() => void copy(command, sessionsCopy.action.resumeCopied)}
              title={sessionsCopy.action.copyResumeTitle(command)}
              aria-label={sessionsCopy.action.copyResume}
            >
              <Glyph name="terminal" size={14} />
              {sessionsCopy.action.resume}
            </button>
          ) : null}
          {!isAgent ? (
            <button type="button" className="button button--primary" onClick={() => setDelegating(true)}>
              <Glyph name="sparkle" size={14} />
              {sessionsCopy.action.delegate}
            </button>
          ) : null}
          {!isAgent && (prs.length > 0 || session) ? (
            <div
              className="menu"
              onBlur={(event) => {
                if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setMoreOpen(false);
              }}
              onKeyDown={(event) => {
                if (event.key === 'Escape') setMoreOpen(false);
              }}
            >
              <ToolButton icon="more" label={sessionsCopy.action.more} pressed={moreOpen} onClick={() => setMoreOpen((v) => !v)} />
              {moreOpen ? (
                <div className="menu__list" role="menu" onClick={() => setMoreOpen(false)}>
                  {prs.map((pr) => (
                    <a key={`${pr.repo}#${pr.number}`} role="menuitem" className="menu__item" href={safeUrl(pr.url)!} target="_blank" rel="noopener noreferrer">
                      <Glyph name="pullRequest" size={14} />
                      {sessionsCopy.action.openPr(prLabel(pr))}
                    </a>
                  ))}
                  <button type="button" role="menuitem" className="menu__item" onClick={() => setDelegating(true)}>
                    <Glyph name="sparkle" size={14} />
                    {sessionsCopy.action.handoff}
                  </button>
                  {remote ? (
                    <Link role="menuitem" className="menu__item" to={paths.sessionRights(sessionId)}>
                      <Icon name="lock" size={14} />
                      {remoteCopy.rights.title}
                    </Link>
                  ) : null}
                  {session ? (
                    <button
                      type="button"
                      role="menuitem"
                      className="menu__item"
                      onClick={() => {
                        setShowsInfo(true);
                        list.current?.scrollToKey(HEADER);
                      }}
                    >
                      <Glyph name="info" size={14} />
                      {sessionsCopy.info.title}
                    </button>
                  ) : null}
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      </div>

      {findOpen ? (
        <div className="find-bar" role="search">
          <label className="find-bar__field">
            <Icon name="search" size={14} />
            <input
              ref={findInput}
              value={findText}
              onChange={(event) => setFindText(event.target.value)}
              onKeyDown={onFindKey}
              placeholder={sessionsCopy.find.prompt}
              aria-label={sessionsCopy.find.prompt}
              autoComplete="off"
              spellCheck={false}
            />
            <span className="find-bar__count t-caption" aria-live="polite">
              {findCount}
            </span>
          </label>
          <button type="button" className="button button--icon" onClick={() => step(-1)} disabled={matches.length === 0} aria-label={sessionsCopy.find.previous} title={`${sessionsCopy.find.previous} (${sessionsCopy.find.previousKeys})`}>
            <Glyph name="chevronUp" size={15} />
          </button>
          <button type="button" className="button button--icon" onClick={() => step(1)} disabled={matches.length === 0} aria-label={sessionsCopy.find.next} title={`${sessionsCopy.find.next} (${sessionsCopy.find.nextKeys})`}>
            <Glyph name="chevronUp" size={15} className="is-flipped" />
          </button>
          <button type="button" className="button button--plain" onClick={closeFind}>
            {commonCopy.close}
          </button>
          {state.coverage === 'failed' ? <p className="find-bar__note t-caption t-secondary">{sessionsCopy.find.partial}</p> : null}
        </div>
      ) : null}

      <div className="transcript__body">
        <div className="transcript__main">
          <div className="transcript__stage">
            {content}
            <JumpToBottom visible={!atEnd && messages.length > 0} unread={unread} label={commonCopy.jumpToLatest} onClick={toEnd} />
            {stops.length > 1 && messages.length > 0 ? (
              <div className="prompt-chevrons">
                <button
                  type="button"
                  className="button button--icon"
                  disabled={previousPrompt === undefined}
                  onClick={() => previousPrompt !== undefined && void reveal(previousPrompt)}
                  aria-label={sessionsCopy.transcript.previousPrompt}
                  title={`${sessionsCopy.transcript.previousPrompt} (Alt ↑)`}
                >
                  <Glyph name="chevronUp" size={15} />
                </button>
                <button
                  type="button"
                  className="button button--icon"
                  disabled={nextPrompt === undefined}
                  onClick={() => nextPrompt !== undefined && void reveal(nextPrompt)}
                  aria-label={sessionsCopy.transcript.nextPrompt}
                  title={`${sessionsCopy.transcript.nextPrompt} (Alt ↓)`}
                >
                  <Glyph name="chevronUp" size={15} className="is-flipped" />
                </button>
              </div>
            ) : null}
          </div>
          {!isAgent && remote ? <RemoteDock sessionId={sessionId} session={session} onActivity={onRemoteActivity} /> : null}
        </div>
        {panel === 'outline' ? (
          <OutlinePanel
            entries={outline}
            current={currentPrompt}
            onClose={() => setPanel(null)}
            onSelect={(index) => {
              void reveal(index);
              if (narrow) setPanel(null);
            }}
          />
        ) : null}
        {panel === 'agents' && detail ? (
          <AgentsPanel agents={detail.agents} onClose={() => setPanel(null)} onOpen={openAgent} />
        ) : null}
      </div>

      {delegating ? <DelegateDialog sessionId={sessionId} session={session} onClose={() => setDelegating(false)} /> : null}
    </div>
  );
}

function ToolButton({
  icon,
  label,
  pressed,
  onClick,
  badge,
  shortcut,
}: {
  icon: 'outline' | 'branch' | 'search' | 'more';
  label: string;
  pressed: boolean;
  onClick: () => void;
  badge?: number;
  shortcut?: string;
}) {
  return (
    <button
      type="button"
      className={`button button--icon transcript__tool${pressed ? ' is-pressed' : ''}${badge !== undefined ? ' has-badge' : ''}`}
      aria-pressed={pressed}
      aria-label={label}
      title={shortcut ? `${label} (${shortcut})` : label}
      onClick={onClick}
    >
      {icon === 'search' ? <Icon name="search" size={16} /> : <Glyph name={icon} size={16} />}
      {badge !== undefined ? <span className="transcript__badge">{badge}</span> : null}
    </button>
  );
}

/** Skeleton rows at a loaded edge that read the next page as they come into view. */
function EdgeRow({
  ready,
  failed,
  at,
  label,
  onLoad,
}: {
  ready: boolean;
  failed: boolean;
  at: number | null;
  label: string;
  onLoad: () => void;
}) {
  // Each new edge (a page joined) loads once more; a failure waits for "Réessayer".
  useEffect(() => {
    if (ready && !failed) onLoad();
  }, [ready, at, failed]);
  return (
    <div className="transcript__column transcript__edge" aria-label={label}>
      {failed ? (
        <button type="button" className="button button--plain" onClick={onLoad}>
          {commonCopy.retry}
        </button>
      ) : (
        <ul aria-hidden="true">
          <SkeletonRow seed={1} />
          <SkeletonRow seed={2} />
        </ul>
      )}
    </div>
  );
}

function Chip({ icon, children, mono = false, tone }: { icon: 'folder' | 'branch' | 'computer' | 'calendar' | 'clock'; children: ReactNode; mono?: boolean; tone?: 'ok' }) {
  return (
    <span className={`meta-chip${tone ? ` meta-chip--${tone}` : ''}`}>
      <Glyph name={icon} size={12} />
      <span className={mono ? 't-mono' : undefined}>{children}</span>
    </span>
  );
}

/**
 * Title, then repo, branch, computer, dates, duration and PRs; version and entrypoint under
 * "Infos". A sub-agent shows only what is its own, and its kicker leads back to the session.
 */
function TranscriptHeader({
  session,
  agent,
  stream,
  sessionId,
  keep,
  now,
  loaded,
  showsInfo,
  onInfo,
}: {
  session: SessionSummary | undefined;
  agent: SessionAgent | undefined;
  stream: string;
  sessionId: string;
  keep: URLSearchParams;
  now: Date;
  loaded: Message[] | null;
  showsInfo: boolean;
  onInfo: () => void;
}) {
  const isAgent = stream !== 'main';
  const start = parseInstant(session?.started_at);
  const end = parseInstant(session?.last_at);
  const place = session ? placeOf(session) : null;
  let agentSpan: string | null = null;
  if (isAgent && loaded) {
    const times = loaded.map((item) => parseInstant(item.ts)).filter((d): d is Date => d !== null);
    agentSpan = spanText(times[0] ?? null, times[times.length - 1] ?? null, now);
  }
  const title = isAgent
    ? (agent?.description ?? agent?.type ?? sessionsCopy.agent.name)
    : session
      ? sessionTitle(session)
      : sessionsCopy.title;
  return (
    <header className="transcript-header">
      {isAgent ? (
        <p className="transcript-header__kicker t-kicker">
          <Glyph name="branch" size={12} />
          {sessionsCopy.agent.kicker(agent?.type ?? sessionsCopy.agent.name)}
          {session ? (
            <>
              <span aria-hidden="true">·</span>
              <Link to={transcriptPath(sessionId, {}, keep)} aria-label={sessionsCopy.agent.backTo(sessionTitle(session))}>
                {sessionTitle(session)}
              </Link>
            </>
          ) : null}
        </p>
      ) : null}
      <h1 className={`transcript-header__title t-title2${!isAgent && session && displayTitle(session) === null ? ' t-secondary' : ''}`}>
        {title}
      </h1>
      {session ? (
        <div className="transcript-header__chips">
          {!isAgent && session.open ? (
            <Chip icon="computer" tone="ok">
              {sessionsCopy.transcript.openOn(session.machine)}
            </Chip>
          ) : null}
          {place ? (
            <Chip icon="folder" mono>
              {place}
            </Chip>
          ) : null}
          {session.branch ? (
            <Chip icon="branch" mono>
              {session.branch}
            </Chip>
          ) : null}
          {isAgent ? (
            <>
              {agent ? <span className="meta-chip">{sessionsCopy.agent.messages(agent.messages)}</span> : null}
              {agentSpan ? <Chip icon="calendar">{agentSpan}</Chip> : null}
            </>
          ) : (
            <>
              {!session.open ? <Chip icon="computer">{session.machine}</Chip> : null}
              {spanText(start, end, now) ? <Chip icon="calendar">{spanText(start, end, now)}</Chip> : null}
              {sessionDuration(start, end) ? <Chip icon="clock">{sessionDuration(start, end)}</Chip> : null}
              {session.prs.map((pr) => {
                const url = safeUrl(pr.url);
                const label = prLabel(pr);
                return url ? (
                  <a
                    key={`${pr.repo}#${pr.number}`}
                    className="meta-chip meta-chip--tint"
                    href={url}
                    target="_blank"
                    rel="noopener noreferrer"
                    aria-label={sessionsCopy.row.openPr(label)}
                    title={pr.repo}
                  >
                    <Glyph name="pullRequest" size={12} />
                    <span className="t-mono">{label}</span>
                  </a>
                ) : null;
              })}
              <button
                type="button"
                className="button button--icon transcript-header__info"
                aria-expanded={showsInfo}
                aria-label={sessionsCopy.info.title}
                title={sessionsCopy.info.title}
                onClick={onInfo}
              >
                <Glyph name="info" size={15} />
              </button>
            </>
          )}
        </div>
      ) : (
        <ul className="transcript-header__skeleton" aria-hidden="true">
          <SkeletonRow seed={2} />
        </ul>
      )}
      {showsInfo && session && !isAgent ? <TranscriptInfo session={session} /> : null}
    </header>
  );
}

function TranscriptInfo({ session }: { session: SessionSummary }) {
  const copy = sessionsCopy.info;
  const rows: [string, ReactNode][] = [];
  if (session.version) rows.push([copy.version, `Claude Code ${session.version}`]);
  const entry = entrypointLabel(session.entrypoint);
  if (entry) rows.push([copy.entrypoint, entry]);
  rows.push([copy.kind, kindLabel(session.kind)]);
  rows.push([
    copy.counts,
    <>
      {copy.prompts(session.prompts)}
      <br />
      {copy.messages(session.messages)}
    </>,
  ]);
  if (session.agents > 0) rows.push([copy.agents, sessionsCopy.agent.count(session.agents)]);
  rows.push([copy.id, <span className="t-mono">{session.id}</span>]);
  return (
    <dl className="transcript-info" aria-label={copy.title}>
      {rows.map(([term, value]) => (
        <div key={term} className="transcript-info__row">
          <dt>{term}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** "Sommaire": the numbered prompts, the current one tinted. */
function OutlinePanel({
  entries,
  current,
  onSelect,
  onClose,
}: {
  entries: OutlineEntry[];
  current: number | undefined;
  onSelect: (index: number) => void;
  onClose: () => void;
}) {
  return (
    <aside className="side-panel" aria-label={sessionsCopy.outline.title}>
      <div className="side-panel__head">
        <h2 className="t-headline">{sessionsCopy.outline.title}</h2>
        <button type="button" className="button button--icon" onClick={onClose} aria-label={commonCopy.close}>
          <Glyph name="close" size={14} />
        </button>
      </div>
      {entries.length === 0 ? (
        <EmptyState>{sessionsCopy.outline.empty}</EmptyState>
      ) : (
        <ol className="outline" data-list>
          {entries.map((entry, position) => {
            const at = parseInstant(entry.ts);
            const isCurrent = entry.index === current;
            return (
              <li key={entry.index}>
                <button
                  type="button"
                  className={`outline__item${isCurrent ? ' is-current' : ''}`}
                  aria-current={isCurrent ? 'true' : undefined}
                  data-list-row
                  onClick={() => onSelect(entry.index)}
                >
                  <span className="outline__number">{position + 1}</span>
                  <span className="outline__text">
                    <span className="outline__prompt">{plainRedacted(entry.text)}</span>
                    {at ? <span className="t-caption t-secondary">{clock(at)}</span> : null}
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      )}
    </aside>
  );
}

/** Every sub-agent of the session, filterable: a long session launches hundreds. */
function AgentsPanel({ agents, onOpen, onClose }: { agents: SessionAgent[]; onOpen: (agent: SessionAgent) => void; onClose: () => void }) {
  const [filter, setFilter] = useState('');
  const folded = fold(filter.trim());
  const shown = folded
    ? agents.filter((agent) => fold(`${agent.description ?? ''} ${agent.type ?? ''} ${agent.stream}`).includes(folded))
    : agents;
  return (
    <aside className="side-panel" aria-label={sessionsCopy.agent.list}>
      <div className="side-panel__head">
        <h2 className="t-headline">
          {sessionsCopy.agent.list} <span className="t-secondary">{agents.length}</span>
        </h2>
        <button type="button" className="button button--icon" onClick={onClose} aria-label={commonCopy.close}>
          <Glyph name="close" size={14} />
        </button>
      </div>
      {agents.length > 8 ? (
        <input
          className="field__input side-panel__filter"
          type="search"
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
          placeholder={sessionsCopy.agent.filter}
          aria-label={sessionsCopy.agent.filter}
        />
      ) : null}
      {agents.length === 0 ? (
        <EmptyState>{sessionsCopy.agent.empty}</EmptyState>
      ) : shown.length === 0 ? (
        <EmptyState>{sessionsCopy.agent.none(filter.trim())}</EmptyState>
      ) : (
        <ul className="agents-list" data-list>
          {shown.map((agent) => (
            <li key={agent.stream}>
              <button type="button" className="agents-list__item" data-list-row onClick={() => onOpen(agent)}>
                <span className="agents-list__title">{agent.description ?? agent.type ?? agent.stream}</span>
                <span className="agents-list__meta t-caption t-secondary">
                  {agent.type ? <span className="t-mono">{agent.type}</span> : null}
                  <span>{sessionsCopy.agent.messages(agent.messages)}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}
