/**
 * A GitHub PR's changed files (DESIGN §6.3, the native `PullRequestFilesView`): each file's hunks
 * at the PR's head commit as the hub reads them on GitHub (`GET /dev/prs/{id}/files`,
 * docs/hub-api.md §7.1). On a hunk, "Expliquer" and "Demander…" prepare a question for the PR's
 * session (§8.5, topic `hunk`); nothing leaves before the user's tap in the sheet.
 */

import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { prFilesQuery, type ChangedFile, type DiffHunk, type PullRequest } from '../../api/dev';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { offersHunkQuestions, type HunkRef } from '../../api/sessionFeedback';
import { paths } from '../../app/links';
import { EmptyState, SkeletonRow } from '../../design/components';
import { Icon } from '../../design/Icon';
import { commonCopy, errorMessage } from '../../shared/copy';
import { ActionBar, Caption, DetailHeader, DetailSection, HostChip } from './components';
import { useDevCommands } from './commands';
import { devCopy } from './copy';
import { isFinal, prRef } from './model';
import { useConversation } from './PrConversation';

export interface NumberedLine {
  kind: 'context' | 'add' | 'del' | 'note';
  old: number | null;
  new: number | null;
  text: string;
}

/** A hunk's lines with their old and new numbers, counted from its header. */
export function numberedLines(hunk: DiffHunk): NumberedLine[] {
  let old = hunk.old_start;
  let next = hunk.new_start;
  return hunk.lines.map((line) => {
    const mark = line.charAt(0);
    const text = line.slice(1);
    if (mark === '+') return { kind: 'add', old: null, new: next++, text };
    if (mark === '-') return { kind: 'del', old: old++, new: null, text };
    if (mark === '\\') return { kind: 'note', old: null, new: null, text: line.slice(1).trim() };
    return { kind: 'context', old: old++, new: next++, text };
  });
}

export function PullRequestFiles({ pr }: { pr: PullRequest }) {
  const commands = useDevCommands();
  const query = useQuery(prFilesQuery(hub, pr.id, pr.updated ?? ''));
  const c = commands.pr(pr);
  const asks = offersHunkQuestions() && !isFinal(pr.status);
  const data = query.data;
  // Line comments, where the server may act on this PR (§7.4).
  const comments = useConversation(pr).data?.can_act === true && !isFinal(pr.status);
  const offline = isHubError(query.error, 'offline') || isHubError(query.error, 'timeout');

  return (
    <article className="dev-detail">
      <ActionBar
        title={devCopy.files.title}
        primary={{ label: devCopy.action.openGithub, onClick: () => commands.actions.open(`${pr.url}/files`) }}
        entries={[{ label: devCopy.files.reload, onSelect: () => void query.refetch() }]}
      />
      <Link to={paths.pr(pr.id)} className="button button--plain dev-back">
        <Icon name="back" size={14} />
        {devCopy.check.backTo(prRef(pr))}
      </Link>
      <DetailHeader title={devCopy.files.title} subtitle={`${prRef(pr)} · ${pr.source} → ${pr.target}`}>
        <HostChip host={pr.host} />
      </DetailHeader>
      {data ? (
        <>
          <p className="t-caption dev-files__summary">
            {devCopy.files.summary(data.changed_files, data.head.slice(0, 7))}
          </p>
          {data.files.length === 0 ? <p className="dev-card__empty">{devCopy.files.none}</p> : null}
          {data.files.map((file) => (
            <FileDiff
              key={file.path}
              file={file}
              asks={asks}
              onExplain={(hunk) => c.explainHunk(hunkRef(file, hunk, data.head))}
              onAsk={(hunk) => c.askHunk(hunkRef(file, hunk, data.head))}
              onComment={
                comments
                  ? (changed, line) => {
                      const number = line.new ?? line.old ?? 0;
                      c.comment(
                        { head: data.head, path: changed.path, line: number, side: line.new !== null ? 'RIGHT' : 'LEFT' },
                        devCopy.conversation.onLine(changed.path, number),
                      );
                    }
                  : undefined
              }
            />
          ))}
          {data.truncated ? <Caption icon="dot">{devCopy.files.moreFiles(data.changed_files)}</Caption> : null}
          {asks ? <Caption icon="code">{devCopy.files.asksFootnote}</Caption> : null}
          {comments ? <Caption icon="comment">{devCopy.conversation.lineFootnote}</Caption> : null}
        </>
      ) : query.error ? (
        <EmptyState action={{ label: commonCopy.retry, onClick: () => void query.refetch() }}>
          {isHubError(query.error, 'not_github')
            ? devCopy.files.notGithub
            : offline
              ? commonCopy.state.offlineEmpty
              : isHubError(query.error)
                ? errorMessage(query.error)
                : commonCopy.error.unknown}
        </EmptyState>
      ) : (
        <ul className="list-section__rows" aria-busy="true" aria-label={devCopy.files.loading}>
          {[0, 1, 2, 3].map((seed) => (
            <SkeletonRow key={seed} seed={seed} />
          ))}
        </ul>
      )}
    </article>
  );
}

function hunkRef(file: ChangedFile, hunk: DiffHunk, head: string): HunkRef {
  return { path: file.path, index: hunk.index, head };
}

function FileDiff({
  file,
  asks,
  onExplain,
  onAsk,
  onComment,
}: {
  file: ChangedFile;
  asks: boolean;
  onExplain: (hunk: DiffHunk) => void;
  onAsk: (hunk: DiffHunk) => void;
  onComment?: ((file: ChangedFile, line: NumberedLine) => void) | undefined;
}) {
  const status = devCopy.files.status[file.status] ?? devCopy.files.status.changed!;
  return (
    <DetailSection
      title={file.path}
      bare
      accessory={
        <span className="dev-files__counts t-caption">
          {status} · <span className="tone-text--ok">+{file.additions}</span>{' '}
          <span className="tone-text--attention">−{file.deletions}</span>
        </span>
      }
    >
      {file.previous_path ? <p className="t-caption dev-files__moved">{devCopy.files.renamedFrom(file.previous_path)}</p> : null}
      {file.no_patch ? <p className="dev-card__empty">{devCopy.files.noPatch}</p> : null}
      {file.hunks.map((hunk) => (
        <div key={hunk.index} className="dev-hunk">
          <div className="dev-hunk__head">
            <span className="dev-hunk__range t-mono">
              {`@@ −${hunk.old_start},${hunk.old_lines} +${hunk.new_start},${hunk.new_lines} @@`}
              {hunk.section ? ` ${hunk.section}` : ''}
            </span>
            {asks ? (
              <span className="dev-hunk__actions">
                <button
                  type="button"
                  className="button button--plain"
                  onClick={() => onExplain(hunk)}
                  aria-label={devCopy.files.explainLabel(file.path, hunk.new_start)}
                >
                  {devCopy.files.explain}
                </button>
                <button
                  type="button"
                  className="button button--plain"
                  onClick={() => onAsk(hunk)}
                  aria-label={devCopy.files.askLabel(file.path, hunk.new_start)}
                >
                  {devCopy.files.ask}
                </button>
              </span>
            ) : null}
          </div>
          <table className="dev-diff t-mono">
            <tbody>
              {numberedLines(hunk).map((line, index) => (
                <tr key={index} className={`dev-diff__line dev-diff__line--${line.kind}`}>
                  <td className="dev-diff__number" aria-hidden="true">
                    {line.old ?? ''}
                  </td>
                  <td className="dev-diff__number" aria-hidden={onComment && line.kind !== 'note' ? undefined : 'true'}>
                    {onComment && line.kind !== 'note' ? (
                      <button
                        type="button"
                        className="button button--plain dev-diff__comment"
                        onClick={() => onComment(file, line)}
                        aria-label={devCopy.conversation.commentLine(file.path, line.new ?? line.old ?? 0)}
                      >
                        {line.new ?? '·'}
                      </button>
                    ) : (
                      (line.new ?? '')
                    )}
                  </td>
                  <td className="dev-diff__text">
                    {line.kind === 'add' ? <span className="visually-hidden">{devCopy.files.added(line.new ?? 0)}</span> : null}
                    {line.kind === 'del' ? <span className="visually-hidden">{devCopy.files.removed(line.old ?? 0)}</span> : null}
                    <span aria-hidden="true">{line.kind === 'add' ? '+' : line.kind === 'del' ? '−' : ' '}</span>
                    {line.text}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
      {file.truncated ? <p className="field__help">{devCopy.files.fileCut}</p> : null}
    </DetailSection>
  );
}
