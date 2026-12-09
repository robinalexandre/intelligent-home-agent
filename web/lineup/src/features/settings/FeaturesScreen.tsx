/**
 * Réglages › Fonctionnalités (docs/hub-api.md §2.5 and §2.6): a search, what is still to connect,
 * then every feature in the setup's groups, folded until opened (this device remembers which),
 * each with its own line and one clear state (on, off, to connect, set on each phone). A switch holds for every device; the app reads `/about` again
 * right after, so what was turned off leaves the sidebar, Aujourd’hui and the palette at once.
 * Where the server's warden runs WhatsApp and the remote browser (deploy/hostinger.yml), their
 * rows also link WhatsApp (its QR code) and open the browser's page; the browser's row also fills
 * a login there from the user's passwords (PasswordFillDialog). Where root's supervisor adds
 * a container or a part of the image (§2.9), the row offers "Add to the server": confirmed first,
 * then its progress under the row until the server answers again.
 */

import { useEffect, useId, useState, type ReactNode } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  addServerPart,
  featuresQuery,
  restartServer,
  serverPartsQuery,
  switchFeature,
  toConnectQuery,
  type FeatureState,
  type ServerJob,
  type ToConnect,
} from '../../api/features';
import { commonCopy } from '../../shared/copy';
import { hub } from '../../api/hub';
import { isHubError } from '../../api/errors';
import { unlockWithPasskey } from '../../auth/passkey';
import { browserDoor, loginField, whatsappLink, type LoginField } from '../../api/services';
import { offers } from '../../shared/assistant';
import { PasswordFillDialog } from './PasswordFillDialog';
import { Icon } from '../../design/Icon';
import { refreshAbout } from '../../shared/AboutProvider';
import { localValue } from '../../shared/localValue';
import { useToast } from '../../shared/toast';
import { AssistantPage, AssistantProblem, FormSection, assistantErrorText } from './AssistantParts';
import { assistantCopy, featuresCopy as copy } from './copy';
import {
  configurable,
  docUrl,
  featureKind,
  fold,
  groupCounts,
  groupFeatures,
  hasSwitch,
  needsSetUp,
  searchGroups,
  setIn,
  type FeatureGroup,
  type FeatureKind,
} from './featureList';
import { ConfigureSheet } from './ConfigureSheet';
import { HandoffTrustSheet } from './HandoffTrustSheet';
import { ConfirmDialog } from '../../design/Dialog';
import { TRUST_LEVEL } from '../../api/handoffTrust';
import { apiLevel } from '../../shared/assistant';

export function featureErrorText(error: unknown): string {
  if (isHubError(error) && error.body?.code === 'not_set_up') return copy.notSetUp;
  return assistantErrorText(error, copy.off);
}

/** What waits for the server's next start, if anything. */
export function restartNote(feature: FeatureState): string | null {
  if (!feature.restart_needed) return null;
  if (!feature.on) return copy.restartOff;
  return feature.served ? copy.restartAssistant : copy.restartOn;
}

/** WhatsApp on and running: the QR code that links it, read again until it is linked. */
function WhatsAppLinkRow() {
  const link = useQuery({
    queryKey: ['whatsapp-link'],
    queryFn: () => whatsappLink(hub),
    refetchInterval: (query) => (query.state.data?.state === 'linked' ? false : 5000),
  });
  const data = link.data;
  if (link.error || data?.state === 'failed') {
    return <p className="assistant-row t-footnote t-secondary">{copy.whatsappFailed}</p>;
  }
  if (!data || data.state === 'starting') {
    return <p className="assistant-row t-footnote t-secondary">{copy.whatsappStarting}</p>;
  }
  if (data.state === 'linked') {
    return <p className="assistant-row t-footnote t-secondary">{copy.whatsappLinked}</p>;
  }
  return (
    <div className="assistant-row feature-qr">
      {data.qr ? <img src={data.qr} alt={copy.whatsappQr} width={240} height={240} /> : null}
      <p className="t-footnote t-secondary">{copy.whatsappScan}</p>
    </div>
  );
}

/** The remote browser on and running: its page, through a link that opens it once. */
function BrowserDoorRow() {
  const toast = useToast();
  const open = async () => {
    // Opened at once, filled once the link is there: a window opened later is blocked.
    const opened = window.open('', '_blank');
    try {
      const link = await browserDoor(hub);
      if (opened) {
        opened.opener = null;
        opened.location.href = link;
      } else {
        window.location.href = link;
      }
    } catch {
      opened?.close();
      toast.show({ text: copy.browserFailed });
    }
  };
  return (
    <div className="assistant-row">
      <button type="button" className="button button--plain" onClick={() => void open()}>
        {copy.browserOpen}
      </button>
      {offers('password_fill') ? <FillLoginButton /> : null}
      <p className="t-footnote t-secondary">{copy.browserFooter}</p>
    </div>
  );
}

/** The steps a part goes through on the server, in order, for the progress bar. */
const SERVER_STEPS = ['preparing', 'pulling', 'starting', 'checking', 'done'];

/** A part being added: its step from the supervisor, or that the server is restarting. */
export function ServerJobRow({ job, restarting }: { job: ServerJob | null; restarting: boolean }) {
  const step = job ? Math.max(0, SERVER_STEPS.indexOf(job.state === 'building' ? 'pulling' : job.state)) : 0;
  const failed = job?.final && job.state !== 'done';
  const text = restarting && !job?.final ? copy.serverAdd.restarting : (job?.state_label ?? copy.serverAdd.restarting);
  return (
    <div className={`assistant-row feature-server-job${failed ? ' feature-server-job--failed' : ''}`} role="status" data-testid="server-job">
      <span className="t-footnote t-secondary">{copy.serverAdd.progress}</span>
      <span className="t-footnote feature-server-job__state">{text}</span>
      {job?.final ? null : <progress className="feature-server-job__bar" max={SERVER_STEPS.length - 1} value={step} aria-label={text} />}
      {failed && job?.reason_text ? <p className="t-footnote t-secondary">{job.reason_text}</p> : null}
    </div>
  );
}

/**
 * Asks the hub which field the remote page has focused; a login field opens the sheet on that
 * page's site, anything else says to tap the field first. A hub without the route hides it.
 */
function FillLoginButton() {
  const toast = useToast();
  const [hidden, setHidden] = useState(false);
  const [field, setField] = useState<(LoginField & { origin: string }) | null>(null);
  if (hidden) return null;
  const start = async (unlocked = false): Promise<void> => {
    try {
      const found = await loginField(hub);
      if (found.in_frame) toast.show({ text: copy.fill.inFrame });
      else if (found.field && found.origin) setField({ ...found, origin: found.origin });
      else toast.show({ text: copy.fill.tapField });
    } catch (error) {
      if (isHubError(error, 'not_found')) setHidden(true);
      else if (isHubError(error, 'passkey_required') && !unlocked) {
        // Logins, like past positions, need this browser's passkey check of the last minutes.
        try {
          await unlockWithPasskey(hub);
        } catch {
          toast.show({ text: copy.fill.untrusted });
          return;
        }
        await start(true);
      } else if (
        isHubError(error, 'passkey_required') ||
        isHubError(error, 'no_passkey') ||
        isHubError(error, 'untrusted_pairing')
      ) {
        toast.show({ text: copy.fill.untrusted });
      } else toast.show({ text: copy.browserFailed });
    }
  };
  return (
    <>
      <button type="button" className="button button--plain" onClick={() => void start()}>
        {copy.fill.action}
      </button>
      {field ? (
        <PasswordFillDialog
          field={field}
          onClose={() => setField(null)}
          onFilled={() => {
            setField(null);
            toast.show({ text: copy.fill.filled });
          }}
        />
      ) : null}
    </>
  );
}

function GuideLink({ doc, label }: { doc: string | null | undefined; label: string }) {
  const url = docUrl(doc);
  if (!url) return null;
  return (
    <a className="feature-row__guide t-footnote" href={url} target="_blank" rel="noreferrer" aria-label={copy.guideFor(label)}>
      {copy.guide}
    </a>
  );
}

function ToConnectSection({ items, query }: { items: ToConnect[]; query: string }) {
  const words = fold(query).split(/\s+/).filter(Boolean);
  items = items.filter((item) => words.every((word) => fold(`${item.label} ${item.group_label}`).includes(word)));
  if (items.length === 0) return null;
  return (
    <FormSection title={copy.toConnect(items.length)} footer={copy.toConnectFooter}>
      {items.map((item) => (
        <div key={item.key} className="feature-row">
          <div className="feature-row__text">
            <span>{item.label}</span>
            <span className="t-footnote t-secondary">{item.group_label}</span>
          </div>
          <div className="feature-row__end">
            <GuideLink doc={item.doc} label={item.label} />
          </div>
        </div>
      ))}
    </FormSection>
  );
}

/**
 * One row of the list: a name, its lines, and at the end a control. `trailing` is that control
 * (the row's switch or its state); `actions` sit under the lines (a "Configure" button later);
 * `children` come under the row (WhatsApp's QR code).
 */
export function FeatureRowFrame({
  testId,
  kind,
  title,
  lines,
  trailing,
  actions,
  children,
}: {
  testId: string;
  kind: FeatureKind;
  title: string;
  lines: { text: string; detail?: boolean }[];
  trailing?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="feature-item">
      <div className={`feature-row feature-row--${kind}`} data-testid={testId}>
        <div className="feature-row__text">
          <span>{title}</span>
          {lines.map((line) => (
            <span key={line.text} className={line.detail ? 'feature-row__detail t-footnote' : 't-footnote t-secondary'}>
              {line.text}
            </span>
          ))}
          {actions ? <div className="feature-row__actions">{actions}</div> : null}
        </div>
        {trailing ? <div className="feature-row__end">{trailing}</div> : null}
      </div>
      {children}
    </div>
  );
}

/** A feature's state at the end of its row: a switch where the app may change it, else a chip. */
function FeatureControl({ feature, onTurn }: { feature: FeatureState; onTurn: (on: boolean) => void }) {
  const kind = featureKind(feature);
  return (
    <>
      {kind === 'connect' ? <GuideLink doc={feature.doc} label={feature.label} /> : null}
      {hasSwitch(feature) ? (
        <label className="feature-row__switch">
          <span className="t-footnote t-secondary" aria-hidden="true">
            {copy.state[kind]}
          </span>
          <input type="checkbox" role="switch" aria-label={feature.label} checked={feature.on} onChange={(event) => onTurn(event.target.checked)} />
        </label>
      ) : (
        <span className={`chip feature-state feature-state--${kind}`}>{copy.state[kind]}</span>
      )}
    </>
  );
}

/** Level 7, signing on: the computers asked to run what the hub signs (only they approve). */
function hasComputers(feature: FeatureState): boolean {
  return feature.name === 'handoff_signing' && feature.on && apiLevel() >= TRUST_LEVEL;
}

function FeatureRow({
  feature,
  onTurn,
  onConfigure,
  onAdd,
  serverJob,
  onComputers,
}: {
  feature: FeatureState;
  onTurn: (on: boolean) => void;
  onConfigure: () => void;
  onAdd: () => void;
  /** This row's part being added on the server, if it is. */
  serverJob?: ReactNode;
  onComputers: () => void;
}) {
  const kind = featureKind(feature);
  const note = restartNote(feature);
  const detail =
    kind === 'connect'
      ? (feature.not_in_app ?? feature.missing)
      : kind === 'device'
        ? copy.perDevice
        : needsSetUp(feature)
          ? (feature.configure?.what ?? null)
          : !hasSwitch(feature) && setIn(feature) === 'server'
            ? (feature.not_in_app ?? copy.serverOnly)
            : null;
  const running = feature.on && feature.served;
  const lines = [
    ...(feature.description ? [{ text: feature.description }] : []),
    ...(detail ? [{ text: detail, detail: true }] : []),
    ...(note ? [{ text: note, detail: true }] : []),
  ];
  return (
    <FeatureRowFrame
      testId={`feature-${feature.name}`}
      kind={kind}
      title={feature.label}
      lines={lines}
      trailing={<FeatureControl feature={feature} onTurn={onTurn} />}
      actions={
        configurable(feature) || (feature.server_add && !serverJob) || hasComputers(feature) ? (
          <>
            {feature.server_add && !serverJob ? (
              <button
                type="button"
                className="button button--plain feature-row__add"
                aria-label={copy.serverAdd.actionFor(feature.label)}
                onClick={onAdd}
              >
                {copy.serverAdd.action}
              </button>
            ) : null}
            {configurable(feature) ? (
              <button type="button" className="button button--plain feature-row__configure" aria-label={copy.configure.actionFor(feature.label)} onClick={onConfigure}>
                {copy.configure.action}
              </button>
            ) : hasComputers(feature) ? (
              <button type="button" className="button button--plain feature-row__configure" aria-label={copy.trust.actionFor(feature.label)} onClick={onComputers}>
                {copy.trust.action}
              </button>
            ) : null}
          </>
        ) : undefined
      }
    >
      {serverJob}
      {feature.name === 'whatsapp' && running ? <WhatsAppLinkRow /> : null}
      {feature.name === 'browser' && running ? <BrowserDoorRow /> : null}
    </FeatureRowFrame>
  );
}

/** Which groups this device keeps open; all start folded. */
export const openGroupsStore = localValue<string[]>('lineup.features.open-groups.v1', [], (raw) =>
  Array.isArray(raw) ? raw.filter((key): key is string => typeof key === 'string') : null,
);

/**
 * A group of the setup, folded under its heading: its name, how many it holds and how many are
 * on. Open, its rows; a group with no name (an older hub's one list) is never folded.
 */
function FeatureGroupSection({
  group,
  open,
  onToggle,
  footer,
  children,
}: {
  group: FeatureGroup;
  open: boolean;
  onToggle: () => void;
  footer?: string;
  children: ReactNode;
}) {
  const id = useId();
  const labelId = useId();
  if (group.label === null) {
    return <FormSection footer={footer}>{children}</FormSection>;
  }
  const { total, on } = groupCounts(group);
  return (
    <section className="form-section feature-group" aria-labelledby={labelId} data-testid={`group-${group.key || 'other'}`}>
      <h2 className="form-section-title t-section-header feature-group__title">
        <button type="button" className="feature-group__toggle" aria-expanded={open} aria-controls={open ? id : undefined} onClick={onToggle}>
          <Icon name={open ? 'chevronDown' : 'chevronRight'} size={12} />
          <span className="feature-group__label" id={labelId}>
            {group.label}
          </span>
          <span className="feature-group__count t-footnote t-secondary">{copy.groupCount(total, on)}</span>
        </button>
      </h2>
      {open ? (
        <div className="form-card" id={id}>
          {children}
        </div>
      ) : null}
      {footer && open ? <p className="form-footnote t-footnote t-secondary">{footer}</p> : null}
    </section>
  );
}

function SearchField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <div className="feature-search">
      <Icon name="search" size={14} />
      <input
        type="search"
        value={value}
        placeholder={copy.search}
        aria-label={copy.search}
        autoComplete="off"
        spellCheck={false}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Escape' && value) {
            event.preventDefault();
            onChange('');
          }
        }}
      />
      {value ? (
        <button type="button" className="feature-search__clear" aria-label={copy.clearSearch} onClick={() => onChange('')}>
          <Icon name="close" size={12} />
        </button>
      ) : null}
    </div>
  );
}

export function FeaturesScreen() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const list = useQuery(featuresQuery(hub));
  const toConnect = useQuery(toConnectQuery(hub));
  const key = featuresQuery(hub).queryKey;

  const put = (after: FeatureState) =>
    queryClient.setQueryData(key, (old) =>
      old ? { ...old, features: old.features.map((entry) => (entry.name === after.name ? { ...entry, ...after } : entry)) } : old,
    );

  const change = async (feature: FeatureState, on: boolean) => {
    const before = queryClient.getQueryData(key);
    put({ ...feature, on });
    try {
      const after = await switchFeature(hub, feature.name, on);
      put(after);
      toast.show({ text: on ? copy.turnedOn(after.label) : copy.turnedOff(after.label) });
      await refreshAbout(queryClient);
      // Whether something now waits for a restart.
      void queryClient.invalidateQueries({ queryKey: key });
    } catch (error) {
      queryClient.setQueryData(key, before);
      toast.show({ text: featureErrorText(error) });
    }
  };

  // The sheet open, and whether saving it turns the feature on (the switch opened it).
  const [configuring, setConfiguring] = useState<{ feature: FeatureState; turnOn: boolean } | null>(null);
  const turn = (feature: FeatureState, on: boolean) => {
    if (on && needsSetUp(feature)) setConfiguring({ feature, turnOn: true });
    else void change(feature, on);
  };
  const saved = async (after: FeatureState) => {
    const turnOn = configuring?.turnOn ?? false;
    setConfiguring(null);
    put(after);
    toast.show({
      text: after.restart_needed && !turnOn ? copy.configure.savedRestart(after.label) : copy.configure.saved(after.label),
    });
    if (turnOn && !after.on && after.switchable) await change(after, true);
    else {
      await refreshAbout(queryClient);
      void queryClient.invalidateQueries({ queryKey: key });
    }
  };

  const [computers, setComputers] = useState(false);
  const [confirmRestart, setConfirmRestart] = useState(false);
  const restart = async () => {
    setConfirmRestart(false);
    try {
      await restartServer(hub);
      toast.show({ text: copy.restart.started });
    } catch (error) {
      toast.show({ text: assistantErrorText(error, copy.restart.failed) });
    }
  };
  const restartState = list.data?.restart;

  // "Add to the server" (§2.9): the row confirmed, then its job followed until it ends.
  const [adding, setAdding] = useState<FeatureState | null>(null);
  const [following, setFollowing] = useState<string | null>(null);
  // The row whose job ended while this page was open: how it ended stays said under it.
  const [ended, setEnded] = useState<string | null>(null);
  const offered = (list.data?.features ?? []).some((f) => f.server_add);
  const parts = useQuery({ ...serverPartsQuery(hub, following !== null), enabled: offered || following !== null });
  const job = parts.data?.job ?? null;
  // A job still under way when the page opens (a reload mid-way) is followed too.
  const jobFeature =
    following ??
    (job && !job.final ? (list.data?.features.find((f) => f.server_add?.kind === job.kind && f.server_add?.name === job.name)?.name ?? null) : null);
  useEffect(() => {
    if (following === null || !job?.final || !job.name) return;
    setEnded(following);
    setFollowing(null);
    const label = list.data?.features.find((f) => f.name === following)?.label ?? job.label ?? job.name;
    toast.show({ text: job.state === 'done' ? copy.serverAdd.done(label) : `${job.state_label}. ${job.reason_text ?? ''}`.trim() });
    void refreshAbout(queryClient);
    void queryClient.invalidateQueries({ queryKey: key });
  }, [following, job?.final, job?.id]);
  const add = async (feature: FeatureState) => {
    setAdding(null);
    if (!feature.server_add) return;
    try {
      const started = await addServerPart(hub, feature.server_add);
      queryClient.setQueryData(serverPartsQuery(hub, true).queryKey, (old) => (old ? { ...old, job: started } : old));
      setEnded(null);
      setFollowing(feature.name);
    } catch (error) {
      toast.show({ text: assistantErrorText(error, copy.serverAdd.failed) });
    }
  };

  const [query, setQuery] = useState('');
  // Folded while searching: reset by each new search, which opens every group it finds in.
  const [foldedInSearch, setFoldedInSearch] = useState<string[]>([]);
  const openGroups = openGroupsStore.use();
  const searching = query.trim() !== '';
  const all = groupFeatures(list.data?.features ?? [], copy.other);
  const groups = searchGroups(all, query);
  const found = groups.reduce((sum, group) => sum + group.features.length, 0);

  const search = (value: string) => {
    setQuery(value);
    setFoldedInSearch([]);
  };
  const isOpen = (key: string) => (searching ? !foldedInSearch.includes(key) : openGroups.includes(key));
  const toggle = (key: string) => {
    if (searching) {
      setFoldedInSearch((folded) => (folded.includes(key) ? folded.filter((k) => k !== key) : [...folded, key]));
    } else {
      openGroupsStore.set((open) => (open.includes(key) ? open.filter((k) => k !== key) : [...open, key]));
    }
  };

  return (
    <AssistantPage title={copy.title}>
      {list.data ? <p className="t-subheadline t-secondary">{copy.intro}</p> : null}
      {list.error ? <AssistantProblem text={featureErrorText(list.error)} onRetry={() => void list.refetch()} /> : null}
      {!list.error && list.isPending ? <p className="t-secondary">{assistantCopy.loading}</p> : null}
      {restartState?.needed ? (
        <div className="feature-restart" role="status" data-testid="restart-banner">
          <Icon name="info" size={14} />
          <span className="t-footnote">{restartState.available ? copy.restart.needed : `${copy.restart.needed} ${copy.restart.manual}`}</span>
          {restartState.available ? (
            <button type="button" className="button button--plain" onClick={() => setConfirmRestart(true)}>
              {copy.restart.action}
            </button>
          ) : null}
        </div>
      ) : null}
      {list.data ? <SearchField value={query} onChange={search} /> : null}
      <p className={searching ? 't-footnote t-secondary feature-search__status' : 'visually-hidden'} role="status">
        {searching ? (found > 0 ? copy.matches(found) : copy.noMatch(query.trim())) : ''}
      </p>
      <ToConnectSection items={toConnect.data?.items ?? []} query={query} />
      {groups.map((group, index) => (
        <FeatureGroupSection
          key={group.key || 'other'}
          group={group}
          open={isOpen(group.key)}
          onToggle={() => toggle(group.key)}
          footer={index === groups.length - 1 && !searching ? copy.footer : undefined}
        >
          {group.features.map((feature) => (
            <FeatureRow
              key={feature.name}
              feature={feature}
              onTurn={(on) => turn(feature, on)}
              onConfigure={() => setConfiguring({ feature, turnOn: false })}
              onAdd={() => setAdding(feature)}
              serverJob={jobFeature === feature.name || ended === feature.name ? <ServerJobRow job={job} restarting={parts.isError} /> : undefined}
              onComputers={() => setComputers(true)}
            />
          ))}
        </FeatureGroupSection>
      ))}
      {computers ? <HandoffTrustSheet onClose={() => setComputers(false)} /> : null}
      {configuring ? (
        <ConfigureSheet feature={configuring.feature} onClose={() => setConfiguring(null)} onSaved={saved} />
      ) : null}
      {adding?.server_add ? (
        <ConfirmDialog
          title={copy.serverAdd.confirmTitle}
          message={adding.server_add.confirm}
          confirm={copy.serverAdd.confirm}
          cancel={commonCopy.cancel}
          destructive={false}
          onConfirm={() => void add(adding)}
          onCancel={() => setAdding(null)}
        />
      ) : null}
      {confirmRestart ? (
        <ConfirmDialog
          title={copy.restart.confirmTitle}
          message={copy.restart.confirmMessage}
          confirm={copy.restart.action}
          cancel={commonCopy.cancel}
          destructive={false}
          onConfirm={() => void restart()}
          onCancel={() => setConfirmRestart(false)}
        />
      ) : null}
    </AssistantPage>
  );
}
