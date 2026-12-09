/**
 * Réglages › Followed repositories (docs/hub-api.md §29): the accounts on GitHub, GitLab and
 * Azure DevOps the dev activity reads, each paused, allowed to act or following everything on
 * its own, then the repositories of the chosen account: the ones followed with what for, and the
 * account's others to tick, found with a search. An account read through the computers cannot
 * be listed: its repositories are typed. Shown on a server of API level 4 only.
 */

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useId, useState, type FormEvent, type ReactNode } from 'react';
import { Link, useLocation } from 'react-router';
import { hub } from '../../api/hub';
import {
  accountsKey,
  accountsQuery,
  followedKey,
  followedQuery,
  followRepo,
  followsOf,
  providerReposQuery,
  removeAccount,
  startDevice,
  unfollowRepo,
  updateAccount,
  updateRepo,
  onLocalNetwork as isOnLocalNetwork,
  REPOS_LEVEL,
  type Account,
  type AccountChange,
  type AccountsAnswer,
  type Device,
  type FollowKind,
  type Provider,
  type ProviderRepo,
  type Repo,
} from '../../api/repos';
import { DEV_KEY } from '../../api/dev';
import { paths } from '../../app/links';
import { isHubError } from '../../api/errors';
import { ConfirmDialog, FieldProblem } from '../../design/Dialog';
import { Icon } from '../../design/Icon';
import { aboutStore, apiLevel } from '../../shared/assistant';
import { commonCopy } from '../../shared/copy';
import { useToast } from '../../shared/toast';
import { AssistantPage, AssistantProblem } from '../settings/AssistantParts';
import { reposCopy as copy } from './copy';
import {
  accountPlace,
  accountWho,
  codeOf,
  deviceFlowFor,
  followWith,
  httpsUrl,
  leftOut,
  needsSignIn,
  NOTHING,
  offersLocalNetwork,
  reposErrorText,
} from './model';
import { AddAccountSheet, DeviceSheet, TokenSheet } from './sheets';
import './repos.css';

export function FollowedReposScreen() {
  aboutStore.use();
  if (apiLevel() < REPOS_LEVEL) {
    return (
      <AssistantPage title={copy.title}>
        <p className="t-secondary">{copy.notHere}</p>
      </AssistantPage>
    );
  }
  return <FollowedRepos />;
}

type Signing = { account: Account; device: Device; write?: boolean };

/** What a `hub://repos…` link asked for (`routes.tsx`). */
export interface ReposIntent {
  add?: boolean;
  provider?: string | null;
  signIn?: boolean;
  account?: string;
  q?: string | null;
}

function FollowedRepos() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const location = useLocation();
  const [intent] = useState<ReposIntent>(() => (location.state as { intent?: ReposIntent } | null)?.intent ?? {});
  const accounts = useQuery(accountsQuery(hub));
  const followed = useQuery(followedQuery(hub));
  const [selected, setSelected] = useState<string | null>(intent.account ?? null);
  const [adding, setAdding] = useState(Boolean(intent.add));
  const [signing, setSigning] = useState<Signing | null>(null);
  const [replacing, setReplacing] = useState<Account | null>(null);
  const [removing, setRemoving] = useState<Account | null>(null);
  const [busy, setBusy] = useState<ReadonlySet<string>>(new Set());

  const list = accounts.data?.accounts ?? [];
  const providers = accounts.data?.providers ?? [];
  const providerOf = (account: Account) => providers.find((p) => p.kind === account.provider);
  const current = list.find((a) => a.id === selected) ?? list[0] ?? null;

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: accountsKey }),
      queryClient.invalidateQueries({ queryKey: followedKey }),
      queryClient.invalidateQueries({ queryKey: ['dev-provider-repos'] }),
    ]);
    void queryClient.invalidateQueries({ queryKey: DEV_KEY });
  };

  const keep = (account: Account) =>
    queryClient.setQueryData<AccountsAnswer>(accountsKey, (old) =>
      old ? { ...old, accounts: old.accounts.map((a) => (a.id === account.id ? account : a)) } : old,
    );

  const working = async (id: string, work: () => Promise<void>) => {
    setBusy((now) => new Set(now).add(id));
    try {
      await work();
    } catch (error) {
      toast.show({ text: reposErrorText(error) });
    } finally {
      setBusy((now) => {
        const next = new Set(now);
        next.delete(id);
        return next;
      });
    }
  };

  const change = (account: Account, body: AccountChange, said: string) =>
    working(account.id, async () => {
      const answer = await updateAccount(hub, account.id, body);
      keep(answer.account);
      toast.show({ text: said });
      await refresh();
    });

  const [localRefused, setLocalRefused] = useState<Readonly<Record<string, string>>>({});
  const changeLocalNetwork = (account: Account, on: boolean) => {
    setLocalRefused(({ [account.id]: _, ...others }) => others);
    return working(account.id, async () => {
      try {
        const answer = await updateAccount(hub, account.id, { local_network: on });
        keep(answer.account);
        toast.show({ text: on ? copy.account.localNetworkOnToast : copy.account.localNetworkOffToast });
        await refresh();
      } catch (error) {
        if (codeOf(error) !== 'host_not_allowed') throw error;
        const detail = isHubError(error) ? error.detail.trim() : '';
        setLocalRefused((now) => ({ ...now, [account.id]: detail || copy.add.errors.localNetworkNotAllowed }));
      }
    });
  };

  const signIn = (account: Account, write?: boolean) =>
    working(account.id, async () => {
      const answer = await startDevice(hub, account.id, write);
      keep(answer.account);
      setSigning({ account: answer.account, device: answer.device, write });
    });

  const remove = (account: Account) =>
    working(account.id, async () => {
      await removeAccount(hub, account.id);
      toast.show({ text: copy.account.removed });
      if (selected === account.id) setSelected(null);
      await refresh();
    });

  const signedIn = (account: Account) => {
    setSigning(null);
    keep(account);
    setSelected(account.id);
    toast.show({ text: account.login ? copy.device.done(account.login) : copy.device.doneNoLogin });
    void refresh();
  };

  const added = (account: Account, device: Device | undefined) => {
    setAdding(false);
    setSelected(account.id);
    void refresh();
    if (device) setSigning({ account, device });
    else toast.show({ text: account.login ? copy.device.done(account.login) : copy.device.doneNoLogin });
  };

  const error = accounts.error;

  return (
    <AssistantPage title={copy.title}>
      <p className="t-subheadline t-secondary">{copy.subtitle}</p>
      {error ? <AssistantProblem text={reposErrorText(error)} onRetry={() => void accounts.refetch()} /> : null}
      {!error && accounts.isPending ? <p className="t-secondary">{copy.loading}</p> : null}
      {accounts.data ? (
        <section className="form-section repos-accounts" aria-labelledby="repos-accounts-title">
          <h2 className="form-section-title t-section-header" id="repos-accounts-title">
            {copy.accounts.title}
          </h2>
          {list.length === 0 ? <p className="t-secondary repos-empty">{copy.accounts.empty}</p> : null}
          {list.map((account) => (
            <AccountCard
              key={account.id}
              account={account}
              provider={providerOf(account)}
              selected={current?.id === account.id}
              busy={busy.has(account.id)}
              onSelect={() => setSelected(account.id)}
              onChange={(body, said) => void change(account, body, said)}
              localRefused={localRefused[account.id] ?? null}
              onLocalNetwork={(on) => void changeLocalNetwork(account, on)}
              onSignIn={(write) => void signIn(account, write)}
              onReplaceToken={() => setReplacing(account)}
              onRemove={() => setRemoving(account)}
            />
          ))}
          <div>
            <button type="button" className="button" onClick={() => setAdding(true)}>
              <Icon name="plus" size={14} />
              {copy.accounts.add}
            </button>
          </div>
          <p className="form-footnote t-footnote t-secondary">{copy.accounts.footer}</p>
        </section>
      ) : null}
      {current ? (
        <ReposPanel
          key={current.id}
          account={current}
          provider={providerOf(current)}
          repos={(followed.data?.repos ?? []).filter((repo) => repo.account === current.id)}
          initialQuery={current.id === intent.account ? (intent.q ?? '') : ''}
          onChanged={refresh}
          onSignIn={() => void signIn(current)}
        />
      ) : null}
      <p className="t-footnote t-secondary repos-features">
        {copy.featuresNote}{' '}
        <Link className="repos-link" to={paths.features()}>
          {copy.featuresLink}
        </Link>
      </p>
      {adding && accounts.data ? (
        <AddAccountSheet providers={providers} initialProvider={intent.provider} onClose={() => setAdding(false)} onAdded={added} />
      ) : null}
      {signing ? (
        <DeviceSheet
          account={signing.account}
          device={signing.device}
          write={signing.write}
          onClose={() => {
            setSigning(null);
            void refresh();
          }}
          onDone={signedIn}
        />
      ) : null}
      {replacing ? (
        <TokenSheet
          account={replacing}
          provider={providerOf(replacing)}
          onClose={() => setReplacing(null)}
          onSaved={(account) => {
            setReplacing(null);
            keep(account);
            toast.show({ text: copy.tokenSheet.saved });
            void refresh();
          }}
        />
      ) : null}
      {removing ? (
        <ConfirmDialog
          title={copy.account.removeTitle}
          message={copy.account.removeMessage(removing.followed)}
          confirm={copy.account.remove}
          cancel={commonCopy.cancel}
          onCancel={() => setRemoving(null)}
          onConfirm={() => {
            const account = removing;
            setRemoving(null);
            void remove(account);
          }}
        />
      ) : null}
    </AssistantPage>
  );
}

function ToggleRow({
  label,
  help,
  checked,
  disabled,
  onChange,
  children,
}: {
  label: string;
  help?: string;
  checked: boolean;
  disabled: boolean;
  onChange: (on: boolean) => void;
  children?: ReactNode;
}) {
  const id = useId();
  const helpId = useId();
  return (
    <div className="repos-toggle">
      <div className="form-row form-toggle">
        <label htmlFor={id}>{label}</label>
        <input
          id={id}
          type="checkbox"
          role="switch"
          checked={checked}
          disabled={disabled}
          aria-describedby={help ? helpId : undefined}
          onChange={(event) => onChange(event.target.checked)}
        />
      </div>
      {help ? (
        <p className="repos-toggle__help t-footnote t-secondary" id={helpId}>
          {help}
        </p>
      ) : null}
      {children}
    </div>
  );
}

function AccountCard({
  account,
  provider,
  selected,
  busy,
  onSelect,
  onChange,
  localRefused,
  onLocalNetwork,
  onSignIn,
  onReplaceToken,
  onRemove,
}: {
  account: Account;
  provider: Provider | undefined;
  selected: boolean;
  busy: boolean;
  onSelect: () => void;
  onChange: (body: AccountChange, said: string) => void;
  /** The server's refusal of the local-network switch, shown under it. */
  localRefused: string | null;
  onLocalNetwork: (on: boolean) => void;
  onSignIn: (write?: boolean) => void;
  onReplaceToken: () => void;
  onRemove: () => void;
}) {
  const canDevice = deviceFlowFor(provider, account.host);
  const signIn = needsSignIn(account);
  const facts = [accountWho(account), account.everything ? copy.account.everything : copy.account.followed(account.followed)];
  const problem =
    account.error === 'token_refused' ? copy.account.tokenRefused : account.error === 'signed_out' ? copy.account.signedOut : null;
  const readsItself = account.auth !== 'computers';
  return (
    <div className={`form-card repos-account${selected ? ' is-selected' : ''}${account.paused ? ' is-paused' : ''}`} data-testid={`account-${account.id}`}>
      <div className="assistant-row repos-account__head">
        <span className="repos-account__symbol" aria-hidden="true">
          <Icon name={account.provider === 'ado' ? 'folder' : 'branch'} size={16} />
        </span>
        <div className="assistant-row__text">
          <p className="t-headline">
            {accountPlace(account)}
            {account.paused ? <span className="capsule">{copy.account.paused}</span> : null}
          </p>
          <p className="t-footnote t-secondary">{facts.join(' · ')}</p>
        </div>
        <div className="assistant-row__actions">
          <button
            type="button"
            className="button"
            disabled={busy}
            onClick={() =>
              onChange(
                { paused: !account.paused },
                account.paused ? copy.account.resumedToast : copy.account.pausedToast,
              )
            }
          >
            <Icon name={account.paused ? 'play' : 'pause'} size={13} />
            {account.paused ? copy.account.resume : copy.account.pause}
          </button>
          <button type="button" className="button button--plain assistant-row__destructive" disabled={busy} onClick={onRemove}>
            {copy.account.remove}
          </button>
        </div>
      </div>
      {signIn ? (
        <div className="assistant-row repos-account__sign-in" role="status">
          <span className="assistant-row__text t-footnote">{problem ?? copy.account.notSignedIn}</span>
          <div className="assistant-row__actions">
            {canDevice ? (
              <button type="button" className="button button--primary" disabled={busy} onClick={() => onSignIn()}>
                {account.has_token ? copy.account.signInAgain : copy.account.signIn}
              </button>
            ) : null}
            <button type="button" className="button" disabled={busy} onClick={onReplaceToken}>
              {copy.account.replaceToken}
            </button>
          </div>
        </div>
      ) : null}
      <ToggleRow
        label={copy.account.followEverything}
        checked={account.everything}
        disabled={busy}
        onChange={(on) => onChange({ everything: on }, on ? copy.account.everythingOnToast : copy.account.everythingOffToast)}
      />
      {readsItself ? (
        <ToggleRow
          label={copy.account.write}
          help={copy.account.writeHelp}
          checked={account.write}
          disabled={busy}
          onChange={(on) => onChange({ write: on }, on ? copy.account.writeOnToast : copy.account.writeOffToast)}
        >
          {account.write_needs_sign_in ? (
            <div className="assistant-row repos-account__sign-in" role="status">
              <span className="assistant-row__text t-footnote">{copy.account.writeNeedsSignIn}</span>
              <button type="button" className="button button--primary" disabled={busy || !canDevice} onClick={() => onSignIn(true)}>
                {copy.account.signInAgain}
              </button>
            </div>
          ) : account.write && account.auth === 'token' && provider?.token_write ? (
            <p className="repos-toggle__help t-footnote t-secondary">{copy.account.writeToken(provider.token_write)}</p>
          ) : null}
        </ToggleRow>
      ) : null}
      {offersLocalNetwork(account, provider) ? (
        <ToggleRow
          label={copy.account.localNetwork}
          help={copy.account.localNetworkHelp}
          checked={isOnLocalNetwork(account)}
          disabled={busy}
          onChange={onLocalNetwork}
        >
          {localRefused ? <FieldProblem text={localRefused} /> : null}
        </ToggleRow>
      ) : null}
      <div className="assistant-row repos-account__pick">
        <button type="button" className="button button--plain" aria-pressed={selected} onClick={onSelect}>
          {copy.account.repositories}
          <Icon name={selected ? 'chevronDown' : 'chevronRight'} size={12} />
        </button>
      </div>
    </div>
  );
}

function ReposPanel({
  account,
  provider,
  repos,
  initialQuery,
  onChanged,
  onSignIn,
}: {
  account: Account;
  provider: Provider | undefined;
  repos: Repo[];
  initialQuery: string;
  onChanged: () => Promise<void>;
  onSignIn: () => void;
}) {
  const toast = useToast();
  const kinds = followsOf(provider);
  const [busy, setBusy] = useState<ReadonlySet<string>>(new Set());
  const titleId = useId();

  const working = async (key: string, work: () => Promise<void>) => {
    setBusy((now) => new Set(now).add(key));
    try {
      await work();
      await onChanged();
    } catch (error) {
      toast.show({ text: codeOf(error) === 'invalid' ? copy.repos.invalidPath : reposErrorText(error) });
    } finally {
      setBusy((now) => {
        const next = new Set(now);
        next.delete(key);
        return next;
      });
    }
  };

  const setKind = (repo: Repo, kind: FollowKind, on: boolean) =>
    working(repo.id, async () => {
      await updateRepo(hub, repo.id, { follow: followWith(repo, kind, on) });
    });

  const setPaused = (repo: Repo, paused: boolean) =>
    working(repo.id, async () => {
      await updateRepo(hub, repo.id, { paused });
    });

  const stop = (repo: Repo) =>
    working(repo.id, async () => {
      await unfollowRepo(hub, repo.id);
      toast.show({ text: copy.repos.unfollowedToast(repo.path) });
    });

  /** A tick in the account's list: what it means depends on whether the account follows everything. */
  const tick = (row: ProviderRepo, on: boolean) =>
    working(row.path, async () => {
      const listed = row.followed;
      if (account.everything) {
        if (on && listed) await unfollowRepo(hub, listed.id);
        if (!on) await followRepo(hub, { account: account.id, path: row.path, url: row.url, follow: NOTHING });
        toast.show({ text: on ? copy.repos.followedToast(row.path) : copy.repos.leftOutToast(row.path) });
        return;
      }
      if (on) await followRepo(hub, { account: account.id, path: row.path, url: row.url });
      else if (listed) await unfollowRepo(hub, listed.id);
      toast.show({ text: on ? copy.repos.followedToast(row.path) : copy.repos.unfollowedToast(row.path) });
    });

  const typed = (path: string) =>
    working(`typed:${path}`, async () => {
      await followRepo(hub, { account: account.id, path });
      toast.show({ text: copy.repos.followedToast(path) });
    });

  return (
    <section className="form-section repos-panel" aria-labelledby={titleId} data-testid="repos-panel">
      <h2 className="form-section-title t-section-header" id={titleId}>
        {copy.repos.title(account.login ? `${accountPlace(account)} (${account.login})` : accountPlace(account))}
      </h2>
      <div className="form-card">
        <p className="repos-subtitle t-footnote t-secondary">{copy.repos.followedTitle}</p>
        {repos.length === 0 ? (
          <p className="assistant-row t-secondary">{account.everything ? copy.repos.noneEverything : copy.repos.none}</p>
        ) : null}
        {repos.map((repo) => (
          <FollowedRow
            key={repo.id}
            repo={repo}
            kinds={kinds}
            busy={busy.has(repo.id)}
            accountPaused={account.paused}
            onKind={(kind, on) => void setKind(repo, kind, on)}
            onPaused={(paused) => void setPaused(repo, paused)}
            onStop={() => void stop(repo)}
          />
        ))}
      </div>
      <h3 className="form-section-title t-section-header repos-pick-title">{account.auth === 'computers' ? copy.repos.typeTitle : copy.repos.pickTitle}</h3>
      {account.paused ? (
        <p className="t-footnote t-secondary repos-empty">{copy.repos.pausedAccount}</p>
      ) : account.auth === 'computers' ? (
        <TypePath account={account} busy={[...busy].some((key) => key.startsWith('typed:'))} onAdd={(path) => void typed(path)} />
      ) : (
        <ProviderList account={account} initialQuery={initialQuery} busy={busy} onTick={(row, on) => void tick(row, on)} onSignIn={onSignIn} onType={(path) => void typed(path)} />
      )}
    </section>
  );
}

function FollowedRow({
  repo,
  kinds,
  busy,
  accountPaused,
  onKind,
  onPaused,
  onStop,
}: {
  repo: Repo;
  kinds: FollowKind[];
  busy: boolean;
  accountPaused: boolean;
  onKind: (kind: FollowKind, on: boolean) => void;
  onPaused: (paused: boolean) => void;
  onStop: () => void;
}) {
  const link = httpsUrl(repo.url);
  const out = leftOut(repo);
  return (
    <div className={`assistant-row repos-repo${repo.paused || out ? ' is-paused' : ''}`} data-testid={`repo-${repo.path}`}>
      <div className="assistant-row__text">
        <p className="t-headline t-mono repos-repo__path">
          {link ? (
            <a href={link} target="_blank" rel="noreferrer noopener">
              {repo.path}
            </a>
          ) : (
            repo.path
          )}
          {repo.paused ? <span className="capsule">{copy.repos.paused}</span> : null}
          {out ? <span className="capsule">{copy.repos.leftOut}</span> : null}
        </p>
        <div className="repos-kinds" role="group" aria-label={copy.repos.kindsLabel(repo.path)}>
          {kinds.map((kind) => (
            <label key={kind} className={`repos-kind${repo.follow[kind] ? ' is-on' : ''}`}>
              <input type="checkbox" checked={Boolean(repo.follow[kind])} disabled={busy} onChange={(event) => onKind(kind, event.target.checked)} />
              {copy.repos.kinds[kind]}
            </label>
          ))}
        </div>
      </div>
      <div className="assistant-row__actions">
        {accountPaused ? null : (
          <button type="button" className="button" disabled={busy} onClick={() => onPaused(!repo.paused)}>
            {repo.paused ? copy.repos.resume : copy.repos.pause}
          </button>
        )}
        <button type="button" className="button button--plain assistant-row__destructive" disabled={busy} onClick={onStop}>
          {copy.repos.remove}
        </button>
      </div>
    </div>
  );
}

function useDebounced(value: string, ms: number): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return settled;
}

function ProviderList({
  account,
  initialQuery,
  busy,
  onTick,
  onSignIn,
  onType,
}: {
  account: Account;
  initialQuery: string;
  busy: ReadonlySet<string>;
  onTick: (row: ProviderRepo, on: boolean) => void;
  onSignIn: () => void;
  onType: (path: string) => void;
}) {
  const [text, setText] = useState(initialQuery);
  const q = useDebounced(text.trim(), 300);
  const searchId = useId();
  const signedIn = account.auth === 'server' || account.has_token;
  const list = useQuery({ ...providerReposQuery(hub, account.id, q), enabled: signedIn });
  const code = list.error ? codeOf(list.error) : null;

  if (!signedIn || code === 'signed_out') {
    return (
      <div className="assistant-row">
        <p className="assistant-row__text t-footnote t-secondary">{copy.repos.signedOut}</p>
        {account.auth === 'device' ? (
          <button type="button" className="button" onClick={onSignIn}>
            {copy.account.signIn}
          </button>
        ) : null}
      </div>
    );
  }
  if (code === 'host_unreachable') return <TypePath account={account} busy={false} onAdd={onType} />;

  const rows = list.data?.repos ?? [];
  return (
    <div className="form-card repos-list">
      <div className="form-field repos-search">
        <label className="visually-hidden" htmlFor={searchId}>
          {copy.repos.search}
        </label>
        <Icon name="search" size={13} />
        <input
          id={searchId}
          className="form-input"
          type="search"
          value={text}
          placeholder={copy.repos.searchPlaceholder}
          autoCapitalize="off"
          spellCheck={false}
          onChange={(event) => setText(event.target.value)}
        />
      </div>
      {account.everything ? <p className="assistant-row t-footnote t-secondary">{copy.repos.everythingNote}</p> : null}
      {list.error ? <AssistantProblem text={reposErrorText(list.error)} onRetry={() => void list.refetch()} /> : null}
      {list.isFetching && !list.data ? <p className="assistant-row t-secondary">{copy.repos.searching}</p> : null}
      {list.data && rows.length === 0 ? <p className="assistant-row t-secondary">{copy.repos.noMatch}</p> : null}
      {rows.map((row) => {
        const on = account.everything ? !leftOut(row.followed) : row.followed !== null;
        return (
          <label key={row.path} className="assistant-row repos-pick" data-testid={`pick-${row.path}`}>
            <input
              type="checkbox"
              checked={on}
              disabled={busy.has(row.path)}
              aria-label={copy.repos.follow(row.path)}
              onChange={(event) => onTick(row, event.target.checked)}
            />
            <span className="assistant-row__text">
              <span className="t-mono repos-repo__path">
                {row.path}
                {row.private ? <span className="capsule">{copy.repos.private}</span> : null}
                {row.archived ? <span className="capsule">{copy.repos.archived}</span> : null}
              </span>
              {row.description ? <span className="t-footnote t-secondary">{row.description}</span> : null}
            </span>
          </label>
        );
      })}
    </div>
  );
}

function TypePath({ account, busy, onAdd }: { account: Account; busy: boolean; onAdd: (path: string) => void }) {
  const [path, setPath] = useState('');
  const id = useId();
  const helpId = useId();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const clean = path.trim().replace(/^\/+|\/+$/g, '');
    if (!clean) return;
    onAdd(clean);
    setPath('');
  };
  return (
    <form className="form-card repos-type" onSubmit={submit}>
      <div className="form-field">
        <label className="t-subheadline" htmlFor={id}>
          {copy.repos.typeLabel}
        </label>
        <div className="repos-type__line">
          <input
            id={id}
            className="form-input t-mono"
            value={path}
            placeholder={copy.repos.typePlaceholder(account.org || copy.add.org.toLowerCase())}
            autoCapitalize="off"
            spellCheck={false}
            aria-describedby={helpId}
            onChange={(event) => setPath(event.target.value)}
          />
          <button type="submit" className="button button--primary" disabled={busy || !path.trim()}>
            {copy.repos.typeAdd}
          </button>
        </div>
        <p className="t-footnote t-secondary" id={helpId}>
          {copy.repos.typeHelp}
        </p>
      </div>
    </form>
  );
}
