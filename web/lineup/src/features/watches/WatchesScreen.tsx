/**
 * Veilles (Perso): the searches and prices the user follows across sites (docs/hub-api.md §26).
 * The list says each watch's best price now, its change since the run before and how many new
 * offers wait; a watch opens its offers grouped across sites, with their price history. Offers
 * are web content written by others: React renders their words as text, links as links.
 */

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router';
import { hub } from '../../api/hub';
import {
  createWatch,
  deleteWatch,
  markWatchSeen,
  updateWatch,
  watchesQuery,
  watchQuery,
  type CatalogSite,
  type WatchDetail,
  type WatchInput,
  type WatchSummary,
} from '../../api/watches';
import { newIdempotencyKey } from '../../api/client';
import { paths } from '../../app/links';
import { EmptyState, ItemRow, ListDetail, ListSection, SkeletonRow, type ContextPart } from '../../design/components';
import { ConfirmDialog } from '../../design/Dialog';
import { Icon, type IconName } from '../../design/Icon';
import { commonCopy } from '../../shared/copy';
import { agoAge, parseInstant } from '../../shared/format';
import { useNow } from '../../shared/hooks';
import { useToast } from '../../shared/toast';
import { AssistantProblem, assistantErrorText } from '../settings/AssistantParts';
import { watchesCopy as copy } from './copy';
import { WatchDetailPane } from './WatchDetail';
import { WatchEditorDialog } from './WatchEditorDialog';
import { changeText, money, statusLine } from './watchesModel';
import './watches.css';

const KIND_ICONS: Record<string, IconName> = {
  object: 'tag',
  property: 'house',
  car: 'pin',
  trip: 'paperplane',
  hotel: 'house',
};

type Prompt = { kind: 'new' } | { kind: 'edit'; watch: WatchDetail } | { kind: 'delete'; watch: WatchSummary } | null;

export function WatchesScreen() {
  const { id } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const toast = useToast();
  const now = useNow(30_000);
  const list = useQuery(watchesQuery(hub));
  const single = useQuery({ ...watchQuery(hub, id ?? ''), enabled: Boolean(id) });
  const [prompt, setPrompt] = useState<Prompt>(null);
  const [busy, setBusy] = useState(false);
  const seen = useRef(new Set<string>());

  const selected = single.data?.watch ?? null;
  const catalog: CatalogSite[] = list.data?.sites ?? [];

  useEffect(() => {
    if (!selected || seen.current.has(selected.id)) return;
    seen.current.add(selected.id);
    markWatchSeen(hub, selected.id)
      .then(() => queryClient.invalidateQueries({ queryKey: watchesQuery(hub).queryKey, exact: true }))
      .catch(() => seen.current.delete(selected.id));
  }, [selected, queryClient]);

  const refresh = async (watchId?: string) => {
    await queryClient.invalidateQueries({ queryKey: watchesQuery(hub).queryKey, exact: true });
    if (watchId) await queryClient.invalidateQueries({ queryKey: watchQuery(hub, watchId).queryKey });
  };

  const failed = (error: unknown) => toast.show({ text: assistantErrorText(error, copy.off) });

  const setPaused = async (watch: WatchSummary, paused: boolean) => {
    setBusy(true);
    try {
      const { watch: changed } = await updateWatch(hub, watch.id, { paused });
      queryClient.setQueryData(watchQuery(hub, watch.id).queryKey, { watch: changed });
      toast.show({ text: paused ? copy.toast.paused : copy.toast.resumed });
      await refresh();
    } catch (error) {
      failed(error);
    } finally {
      setBusy(false);
    }
  };

  const remove = async (watch: WatchSummary) => {
    setBusy(true);
    try {
      await deleteWatch(hub, watch.id);
      toast.show({ text: copy.toast.deleted });
      queryClient.removeQueries({ queryKey: watchQuery(hub, watch.id).queryKey });
      await refresh();
      if (id === watch.id) void navigate(paths.watches());
    } catch (error) {
      failed(error);
    } finally {
      setBusy(false);
    }
  };

  const key = useRef<string | null>(null);
  const save = async (input: WatchInput): Promise<string | null> => {
    try {
      if (prompt?.kind === 'edit') {
        const { watch } = await updateWatch(hub, prompt.watch.id, input);
        queryClient.setQueryData(watchQuery(hub, watch.id).queryKey, { watch });
        toast.show({ text: copy.toast.saved });
        await refresh();
        return null;
      }
      key.current ??= newIdempotencyKey();
      const { watch } = await createWatch(hub, input, key.current);
      key.current = null;
      queryClient.setQueryData(watchQuery(hub, watch.id).queryKey, { watch });
      toast.show({ text: copy.toast.created });
      await refresh();
      void navigate(paths.watch(watch.id));
      return null;
    } catch (error) {
      return assistantErrorText(error, copy.off);
    }
  };

  const watches = list.data?.watches ?? [];
  const listPane = (
    <div className="watches" data-list>
      <header className="watches__header">
        <div>
          <h1 className="t-title2">{copy.title}</h1>
          <p className="t-footnote t-secondary">{copy.subtitle}</p>
        </div>
        <button
          type="button"
          className="button button--icon"
          aria-label={copy.new}
          title={copy.new}
          disabled={!list.data}
          onClick={() => {
            key.current = null;
            setPrompt({ kind: 'new' });
          }}
        >
          <Icon name="plus" size={18} />
        </button>
      </header>
      {list.error ? <AssistantProblem text={assistantErrorText(list.error, copy.off)} onRetry={() => void list.refetch()} /> : null}
      {list.isPending ? (
        <ListSection>
          {Array.from({ length: 4 }, (_, index) => (
            <SkeletonRow key={index} seed={index} />
          ))}
        </ListSection>
      ) : null}
      {list.data && watches.length === 0 ? (
        <EmptyState action={{ label: copy.new, onClick: () => setPrompt({ kind: 'new' }) }}>
          {copy.empty} {copy.emptyDetail}
        </EmptyState>
      ) : null}
      {watches.length > 0 ? (
        <ListSection>
          {watches.map((watch) => (
            <WatchRow key={watch.id} watch={watch} now={now} selected={watch.id === id} />
          ))}
        </ListSection>
      ) : null}
    </div>
  );

  const detail = selected ? (
    <WatchDetailPane
      watch={selected}
      now={now}
      busy={busy}
      callsPerMonth={list.data?.limits.calls_per_month ?? null}
      onEdit={() => setPrompt({ kind: 'edit', watch: selected })}
      onPause={(paused) => void setPaused(selected, paused)}
      onDelete={() => setPrompt({ kind: 'delete', watch: selected })}
    />
  ) : id && single.error ? (
    <AssistantProblem text={assistantErrorText(single.error, copy.off)} onRetry={() => void single.refetch()} />
  ) : id ? (
    <div aria-busy="true">
      <ListSection>
        {Array.from({ length: 4 }, (_, index) => (
          <SkeletonRow key={index} seed={index + 2} />
        ))}
      </ListSection>
    </div>
  ) : (
    <EmptyState>{commonCopy.nothingSelected}</EmptyState>
  );

  return (
    <>
      <ListDetail list={listPane} detail={detail} hasSelection={Boolean(id)} backTo={paths.watches()} backLabel={copy.title} />
      {prompt?.kind === 'new' || prompt?.kind === 'edit' ? (
        <WatchEditorDialog
          watch={prompt.kind === 'edit' ? prompt.watch : null}
          catalog={catalog}
          onClose={() => setPrompt(null)}
          onSave={save}
        />
      ) : null}
      {prompt?.kind === 'delete' ? (
        <ConfirmDialog
          title={copy.action.deleteTitle}
          message={copy.action.deleteMessage(prompt.watch.name)}
          confirm={copy.action.delete}
          cancel={commonCopy.cancel}
          onCancel={() => setPrompt(null)}
          onConfirm={() => {
            const watch = prompt.watch;
            setPrompt(null);
            void remove(watch);
          }}
        />
      ) : null}
    </>
  );
}

function WatchRow({ watch, now, selected }: { watch: WatchSummary; now: Date; selected: boolean }) {
  const context: ContextPart[] = [];
  if (watch.best) {
    context.push({ text: money(watch.best.price, watch.best.currency) });
    const change = changeText(watch.change, watch.best.currency);
    if (change) context.push({ text: change.text, tone: change.tone });
  } else {
    context.push({ text: copy.noPrice });
  }
  const status = statusLine(watch.status);
  const last = parseInstant(watch.last_run);
  const where = [watch.best ? copy.bestOn(watch.best.site) : null, last ? copy.lastRun(agoAge(last, now)) : null]
    .filter(Boolean)
    .join(' · ');
  return (
    <ItemRow
      title={watch.name}
      to={paths.watch(watch.id)}
      selected={selected}
      symbol={{ icon: KIND_ICONS[watch.kind] ?? 'tag', color: watch.paused ? 'var(--label-secondary)' : 'var(--tint)' }}
      unread={watch.new_count > 0}
      context={context}
      capsules={watch.new_count > 0 ? [copy.newCount(watch.new_count)] : []}
      trailing={copy.offers(watch.offer_count)}
    >
      {status ? (
        <span className={`watch-row__status watch-status--${watch.status}`} data-testid={`status-${watch.id}`}>
          {status}
        </span>
      ) : where ? (
        <span className="watch-row__status t-secondary">{where}</span>
      ) : null}
    </ItemRow>
  );
}
