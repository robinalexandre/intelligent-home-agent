/**
 * A feature's Configure sheet (docs/hub-api.md §2.8), drawn from what the hub describes: the app
 * knows no feature's settings by itself. Only what the user changed is sent; a secret already
 * set shows "•••• set" with Replace and Remove and is never sent back. A 422 lands under the
 * field it names; a secret whose address changed asks for the key again.
 */

import { useId, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  featureSettingsQuery,
  featuresQuery,
  saveFeatureSettings,
  testFeatureSettings,
  type FeatureSheet,
  type FeatureState,
  type SettingField,
  type SettingSubField,
} from '../../api/features';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { PAGES } from '../../app/links';
import { ConfirmDialog, Dialog, FieldProblem } from '../../design/Dialog';
import { commonCopy } from '../../shared/copy';
import { disconnectConnector, signedInOf } from '../../api/connectors';
import { useToast } from '../../shared/toast';
import { assistantErrorText } from './AssistantParts';
import { SignInForm, SignedInLine, useSignInNews } from './ConnectorSignIn';
import { featuresCopy } from './copy';

type Edits = Record<string, unknown>;
type Problem = { field?: string | undefined; text: string };

function copy() {
  return featuresCopy.configure;
}

/** What the sheet sends: the edits, numbers as numbers, and what the user removed. */
export function changesOf(sheet: FeatureSheet, edits: Edits, removed: Set<string>): { values: Edits; remove: string[] } {
  const values: Edits = {};
  for (const field of sheet.fields) {
    if (!(field.key in edits) || removed.has(field.key)) continue;
    const value = edits[field.key];
    if (field.kind === 'secret' && (value === '' || value === undefined)) continue;
    if (field.kind === 'objects' && Array.isArray(value)) {
      // A sign-in stays on the hub: what the sheet shows of it never goes back.
      values[field.key] = (value as Item[]).map(({ signed_in: _, ...rest }) => rest);
      continue;
    }
    values[field.key] = field.kind === 'number' && value !== '' ? Number(value) : value;
  }
  return { values, remove: [...removed] };
}

/** What the app checks before sending: a required field left empty, a number out of range. */
export function localProblem(sheet: FeatureSheet, edits: Edits, removed: Set<string>): Problem | null {
  for (const field of sheet.fields) {
    const edited = field.key in edits;
    const value = edited ? edits[field.key] : field.value;
    if (field.kind === 'secret') {
      const set = (field.set && !removed.has(field.key)) || (typeof value === 'string' && value.trim() !== '');
      if (field.required && !set) return { field: field.key, text: copy().required };
      continue;
    }
    if (field.kind === 'number' && edited && value !== '') {
      const number = Number(value);
      if (!Number.isInteger(number)) return { field: field.key, text: copy().number };
      const { minimum, maximum } = field;
      if ((minimum != null && number < minimum) || (maximum != null && number > maximum)) {
        return { field: field.key, text: copy().range(minimum ?? number, maximum ?? number) };
      }
    }
    if (!field.required || field.kind === 'sign_in' || field.kind === 'toggle') continue;
    const empty = value === undefined || value === null || value === '' || (Array.isArray(value) && value.length === 0);
    if (empty && (edited || removed.has(field.key))) return { field: field.key, text: copy().required };
  }
  return null;
}

function problemOf(error: unknown): Problem {
  if (isHubError(error) && error.detail.trim()) return { field: error.field, text: error.detail.trim() };
  return { text: assistantErrorText(error, copy().failed) };
}

function FieldLabel({ field, htmlFor }: { field: SettingField; htmlFor?: string }) {
  return (
    <label className="field__label" htmlFor={htmlFor}>
      {field.label}
      {!field.required && field.kind !== 'toggle' && field.kind !== 'sign_in' ? (
        <span className="t-secondary"> · {copy().optional}</span>
      ) : null}
    </label>
  );
}

function Help({ field, id }: { field: SettingField; id: string }) {
  const parts = [field.help, field.from === 'server' ? copy().fromServer : null].filter(Boolean);
  if (parts.length === 0) return null;
  return (
    <span className="field__help" id={id}>
      {parts.join(' · ')}
    </span>
  );
}

function SecretField({
  field,
  value,
  removed,
  replacing,
  onChange,
  onReplace,
  onRemove,
  problem,
}: {
  field: SettingField;
  value: string;
  removed: boolean;
  replacing: boolean;
  onChange: (value: string) => void;
  onReplace: (on: boolean) => void;
  onRemove: (on: boolean) => void;
  problem: string | null;
}) {
  const id = useId();
  const helpId = useId();
  const typing = !field.set || replacing;
  return (
    <div className="field configure-field" data-testid={`setting-${field.key}`}>
      <FieldLabel field={field} htmlFor={typing && !removed ? id : undefined} />
      {removed ? (
        <div className="configure-secret">
          <span className="t-secondary">{copy().removed}</span>
          <button type="button" className="button button--plain" onClick={() => onRemove(false)}>
            {copy().undo}
          </button>
        </div>
      ) : typing ? (
        <div className="configure-secret">
          <input
            id={id}
            className="field__input"
            type="password"
            value={value}
            placeholder={field.placeholder ?? copy().secretPlaceholder}
            autoComplete="off"
            spellCheck={false}
            aria-invalid={Boolean(problem)}
            aria-describedby={helpId}
            onChange={(event) => onChange(event.target.value)}
          />
          {field.set ? (
            <button type="button" className="button button--plain" onClick={() => onReplace(false)}>
              {copy().keep}
            </button>
          ) : null}
        </div>
      ) : (
        <div className="configure-secret">
          <span className="chip configure-secret__set">{copy().secretSet}</span>
          <button type="button" className="button button--plain" onClick={() => onReplace(true)}>
            {copy().replace}
          </button>
          {!field.required ? (
            <button type="button" className="button button--plain button--destructive-text" onClick={() => onRemove(true)}>
              {copy().remove}
            </button>
          ) : null}
        </div>
      )}
      <Help field={field} id={helpId} />
      <FieldProblem text={problem} />
    </div>
  );
}

function ListField({
  field,
  value,
  onChange,
  problem,
}: {
  field: SettingField;
  value: unknown[];
  onChange: (value: unknown[]) => void;
  problem: string | null;
}) {
  const id = useId();
  const helpId = useId();
  const [draft, setDraft] = useState('');
  const add = () => {
    const text = draft.trim();
    if (!text) return;
    const item = field.item === 'number' ? Number(text) : text;
    if (!value.includes(item)) onChange([...value, item]);
    setDraft('');
  };
  const choices = field.item === 'choice' ? (field.choices ?? []).filter((c) => !value.includes(c.value)) : [];
  const labelOf = (item: unknown) => field.choices?.find((c) => c.value === item)?.label ?? String(item);
  return (
    <div className="field configure-field" data-testid={`setting-${field.key}`}>
      <FieldLabel field={field} htmlFor={id} />
      {value.length > 0 ? (
        <ul className="configure-tokens">
          {value.map((item) => (
            <li key={String(item)} className="chip configure-token">
              {labelOf(item)}
              <button
                type="button"
                className="configure-token__remove"
                aria-label={copy().removeItem(labelOf(item))}
                onClick={() => onChange(value.filter((other) => other !== item))}
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      <div className="configure-secret">
        {field.item === 'choice' ? (
          <select id={id} className="field__input" value="" onChange={(event) => event.target.value && onChange([...value, event.target.value])}>
            <option value="">{copy().addItem}</option>
            {choices.map((choice) => (
              <option key={choice.value} value={choice.value}>
                {choice.label}
              </option>
            ))}
          </select>
        ) : (
          <>
            <input
              id={id}
              className="field__input"
              value={draft}
              inputMode={field.item === 'number' ? 'numeric' : undefined}
              placeholder={field.placeholder}
              aria-invalid={Boolean(problem)}
              aria-describedby={helpId}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  event.preventDefault();
                  add();
                }
              }}
            />
            <button type="button" className="button" onClick={add} disabled={!draft.trim()}>
              {copy().add}
            </button>
          </>
        )}
      </div>
      <Help field={field} id={helpId} />
      <FieldProblem text={problem} />
    </div>
  );
}

type Item = Record<string, unknown>;

/**
 * A list of small forms (connectors, drives): each one named, removed, or a new one added. Where
 * the hub signs items in (`sign_in`, the connectors), a signed-in one shows who and a
 * Disconnect in place of Remove, and a form opens a service's sign-in.
 */
function ObjectsField({
  field,
  value,
  onChange,
  problem,
  onDisconnect,
}: {
  field: SettingField;
  value: Item[];
  onChange: (value: Item[]) => void;
  problem: string | null;
  onDisconnect?: (name: string, title: string) => void;
}) {
  const helpId = useId();
  const [draft, setDraft] = useState<Item | null>(null);
  const [signingIn, setSigningIn] = useState(false);
  const subs = field.fields ?? [];
  const keyField = field.key_field ?? 'name';
  const title = (item: Item) => String(item.label || item[keyField] || '');
  const complete = draft !== null && subs.every((sub) => !sub.required || String(draft[sub.key] ?? '').trim() !== '');
  const sub = (s: SettingSubField) => {
    const id = `${field.key}-${s.key}`;
    const current = draft?.[s.key];
    return (
      <div key={s.key} className="field">
        <label className="field__label" htmlFor={id}>
          {s.label}
        </label>
        {s.kind === 'choice' ? (
          <select id={id} className="field__input" value={String(current ?? s.choices?.[0]?.value ?? '')} onChange={(e) => setDraft({ ...draft, [s.key]: e.target.value })}>
            {(s.choices ?? []).map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
        ) : s.kind === 'toggle' ? (
          <input id={id} type="checkbox" role="switch" checked={Boolean(current)} onChange={(e) => setDraft({ ...draft, [s.key]: e.target.checked })} />
        ) : (
          <input
            id={id}
            className="field__input"
            type={s.kind === 'secret' ? 'password' : 'text'}
            autoComplete="off"
            spellCheck={false}
            value={String(current ?? '')}
            placeholder={s.placeholder}
            onChange={(e) => setDraft({ ...draft, [s.key]: e.target.value })}
          />
        )}
      </div>
    );
  };
  return (
    <div className="field configure-field" data-testid={`setting-${field.key}`}>
      <span className="field__label">{field.label}</span>
      {value.length === 0 ? <p className="t-footnote t-secondary">{copy().empty}</p> : null}
      {value.map((item) => (
        <div key={String(item[keyField])} className="configure-object">
          <span className="configure-object__text">
            <span>{title(item)}</span>
            {typeof item.url === 'string' || typeof item.remote === 'string' ? (
              <span className="t-footnote t-secondary">{String(item.url ?? item.remote)}</span>
            ) : null}
            {field.sign_in ? <SignedInLine item={item} /> : null}
          </span>
          {field.sign_in && onDisconnect && signedInOf(item) ? (
            <button
              type="button"
              className="button button--plain button--destructive-text"
              aria-label={featuresCopy.connectors.disconnectFor(title(item))}
              onClick={() => onDisconnect(String(item[keyField]), title(item))}
            >
              {featuresCopy.connectors.disconnect}
            </button>
          ) : (
            <button
              type="button"
              className="button button--plain button--destructive-text"
              aria-label={copy().removeItem(title(item))}
              onClick={() => onChange(value.filter((other) => other !== item))}
            >
              {copy().remove}
            </button>
          )}
        </div>
      ))}
      {draft ? (
        <div className="configure-object-form">
          {subs.map(sub)}
          <div className="configure-secret">
            <button type="button" className="button" onClick={() => setDraft(null)}>
              {commonCopy.cancel}
            </button>
            <button
              type="button"
              className="button button--primary"
              disabled={!complete}
              onClick={() => {
                onChange([...value, Object.fromEntries(Object.entries(draft).filter(([, v]) => v !== ''))]);
                setDraft(null);
              }}
            >
              {copy().add}
            </button>
          </div>
        </div>
      ) : signingIn ? null : (
        <button type="button" className="button button--plain" onClick={() => setDraft({})}>
          {copy().addItem}
        </button>
      )}
      {field.sign_in && !draft ? (
        signingIn ? (
          <SignInForm onCancel={() => setSigningIn(false)} />
        ) : (
          <button type="button" className="button button--plain" onClick={() => setSigningIn(true)}>
            {featuresCopy.connectors.signIn}
          </button>
        )
      ) : null}
      <Help field={field} id={helpId} />
      <FieldProblem text={problem} />
    </div>
  );
}

/** The value an `objects` list is edited from: its items without their secrets (kept on the hub). */
function itemsOf(field: SettingField): Item[] {
  const raw = Array.isArray(field.value) ? (field.value as Item[]) : [];
  return raw.map((item) => Object.fromEntries(Object.entries(item).filter(([, v]) => !(v && typeof v === 'object' && 'set' in v))));
}

function SettingRow({
  field,
  edits,
  setEdit,
  problem,
  onDisconnect,
}: {
  field: SettingField;
  edits: Edits;
  setEdit: (key: string, value: unknown) => void;
  problem: string | null;
  onDisconnect?: (name: string, title: string) => void;
}) {
  const id = useId();
  const helpId = useId();
  const navigate = useNavigate();
  const value = field.key in edits ? edits[field.key] : field.value;
  switch (field.kind) {
    case 'sign_in':
      return (
        <div className="field configure-field" data-testid={`setting-${field.key}`}>
          <span className="field__label">{field.label}</span>
          {field.set ? <span className="t-footnote t-secondary">{copy().signedIn}</span> : null}
          <button type="button" className="button" onClick={() => navigate(PAGES.accounts)}>
            {copy().openAccounts}
          </button>
          <Help field={field} id={helpId} />
        </div>
      );
    case 'toggle':
      return (
        <div className="field configure-field" data-testid={`setting-${field.key}`}>
          <label className="repos-method" htmlFor={id}>
            <input id={id} type="checkbox" role="switch" checked={Boolean(value)} onChange={(e) => setEdit(field.key, e.target.checked)} />
            <span className="repos-method__text">
              <span>{field.label}</span>
              {field.help ? <span className="t-footnote t-secondary">{field.help}</span> : null}
            </span>
          </label>
          <FieldProblem text={problem} />
        </div>
      );
    case 'choice':
      return (
        <div className="field configure-field" data-testid={`setting-${field.key}`}>
          <FieldLabel field={field} htmlFor={id} />
          <select id={id} className="field__input" value={String(value ?? '')} aria-describedby={helpId} onChange={(e) => setEdit(field.key, e.target.value)}>
            {value == null || value === '' ? (field.choices ?? []).some((c) => c.value === '') ? null : <option value="" /> : null}
            {(field.choices ?? []).map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
          <Help field={field} id={helpId} />
          <FieldProblem text={problem} />
        </div>
      );
    case 'list':
      return <ListField field={field} value={Array.isArray(value) ? value : []} onChange={(v) => setEdit(field.key, v)} problem={problem} />;
    case 'objects':
      return (
        <ObjectsField
          field={field}
          value={field.key in edits ? (edits[field.key] as Item[]) : itemsOf(field)}
          onChange={(v) => setEdit(field.key, v)}
          problem={problem}
          {...(onDisconnect ? { onDisconnect } : {})}
        />
      );
    case 'text':
    case 'url':
    case 'host':
    case 'number':
      return (
        <div className="field configure-field" data-testid={`setting-${field.key}`}>
          <FieldLabel field={field} htmlFor={id} />
          <input
            id={id}
            className="field__input"
            type={field.kind === 'number' ? 'number' : 'text'}
            inputMode={field.kind === 'url' ? 'url' : field.kind === 'number' ? 'numeric' : undefined}
            min={field.minimum ?? undefined}
            max={field.maximum ?? undefined}
            autoCapitalize="off"
            spellCheck={false}
            value={value == null ? '' : String(value)}
            placeholder={field.placeholder}
            aria-invalid={Boolean(problem)}
            aria-describedby={helpId}
            onChange={(e) => setEdit(field.key, e.target.value)}
          />
          <Help field={field} id={helpId} />
          <FieldProblem text={problem} />
        </div>
      );
    default:
      return (
        <div className="field configure-field">
          <span className="field__label">{field.label}</span>
          <span className="t-footnote t-secondary">{copy().unsupported}</span>
        </div>
      );
  }
}

export function ConfigureSheet({
  feature,
  onClose,
  onSaved,
}: {
  feature: FeatureState;
  onClose: () => void;
  /** After a save: the feature as the hub now says, and whether it waits for a restart. */
  onSaved: (feature: FeatureState) => void | Promise<void>;
}) {
  const queryClient = useQueryClient();
  const query = featureSettingsQuery(hub, feature.name);
  const sheet = useQuery(query);
  const [edits, setEdits] = useState<Edits>({});
  const [removed, setRemoved] = useState<Set<string>>(new Set());
  const [replacing, setReplacing] = useState<Set<string>>(new Set());
  const [problem, setProblem] = useState<Problem | null>(null);
  const [tested, setTested] = useState<{ ok: boolean; message: string } | null>(null);
  const [working, setWorking] = useState<'save' | 'test' | 'disconnect' | null>(null);
  const [disconnecting, setDisconnecting] = useState<{ name: string; title: string } | null>(null);
  const toast = useToast();

  /** A sign-in or a disconnection changed the list on the hub: the sheet reads it again. */
  const signInChanged = (key: string) => {
    setEdits(({ [key]: _, ...rest }) => rest);
    void queryClient.invalidateQueries({ queryKey: featuresQuery(hub).queryKey });
  };
  useSignInNews((news) => {
    const field = sheet.data?.fields.find((f) => f.sign_in);
    if (!field) return;
    if (news.status === 'connected') {
      signInChanged(field.key);
      setTested({ ok: true, message: featuresCopy.connectors.justConnected(news.name ?? '', news.account) });
    }
    void queryClient.invalidateQueries({ queryKey: query.queryKey });
  });

  const disconnect = async () => {
    const target = disconnecting;
    const field = sheet.data?.fields.find((f) => f.sign_in);
    setDisconnecting(null);
    if (!target || !field) return;
    setWorking('disconnect');
    setProblem(null);
    try {
      const answer = await disconnectConnector(hub, target.name);
      queryClient.setQueryData(query.queryKey, answer.settings);
      signInChanged(field.key);
      toast.show({ text: answer.revoked ? featuresCopy.connectors.revoked(target.title) : featuresCopy.connectors.notRevoked(target.title) });
    } catch (error) {
      setProblem(problemOf(error));
    } finally {
      setWorking(null);
    }
  };

  const setEdit = (key: string, value: unknown) => {
    setEdits((old) => ({ ...old, [key]: value }));
    setTested(null);
    if (problem?.field === key) setProblem(null);
  };
  const toggleIn = (set: Set<string>, key: string, on: boolean) => {
    const next = new Set(set);
    if (on) next.add(key);
    else next.delete(key);
    return next;
  };

  const data = sheet.data;
  const changed = data ? (() => {
    const { values, remove } = changesOf(data, edits, removed);
    return Object.keys(values).length > 0 || remove.length > 0;
  })() : false;

  const fail = (error: unknown) => {
    const found = problemOf(error);
    setProblem(found);
    // A secret whose address changed: ask for it again, in place.
    if (found.field && data?.fields.some((f) => f.key === found.field && f.kind === 'secret')) {
      setReplacing((old) => toggleIn(old, found.field!, true));
    }
  };

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!data || working) return;
    const local = localProblem(data, edits, removed);
    if (local) {
      setProblem(local);
      return;
    }
    const { values, remove } = changesOf(data, edits, removed);
    setWorking('save');
    setProblem(null);
    try {
      const answer = await saveFeatureSettings(hub, feature.name, values, remove);
      queryClient.setQueryData(query.queryKey, answer.settings);
      await onSaved(answer.feature);
    } catch (error) {
      fail(error);
    } finally {
      setWorking(null);
    }
  };

  const test = async () => {
    if (!data || working) return;
    const { values } = changesOf(data, edits, removed);
    setWorking('test');
    setProblem(null);
    setTested(null);
    try {
      setTested(await testFeatureSettings(hub, feature.name, values));
    } catch (error) {
      fail(error);
    } finally {
      setWorking(null);
    }
  };

  const whatId = useId();
  return (
    <Dialog
      title={feature.label}
      onClose={onClose}
      describedBy={whatId}
      footer={
        <>
          {data?.test ? (
            <button type="button" className="button configure-test" onClick={() => void test()} disabled={working !== null}>
              {working === 'test' ? copy().testing : copy().test}
            </button>
          ) : null}
          <button type="button" className="button" onClick={onClose}>
            {commonCopy.cancel}
          </button>
          <button type="submit" form={`configure-${feature.name}`} className="button button--primary" disabled={!changed || working !== null}>
            {working === 'save' ? copy().saving : copy().save}
          </button>
        </>
      }
    >
      <p className="t-subheadline t-secondary configure-what" id={whatId}>
        {data?.what ?? feature.configure?.what}
      </p>
      {sheet.error ? <FieldProblem text={problemOf(sheet.error).text} /> : null}
      {data ? (
        <form id={`configure-${feature.name}`} className="repos-form configure-form" onSubmit={(e) => void save(e)} noValidate>
          {data.fields.map((field) =>
            field.kind === 'secret' ? (
              <SecretField
                key={field.key}
                field={field}
                value={String(edits[field.key] ?? '')}
                removed={removed.has(field.key)}
                replacing={replacing.has(field.key)}
                onChange={(v) => setEdit(field.key, v)}
                onReplace={(on) => {
                  setReplacing((old) => toggleIn(old, field.key, on));
                  if (!on) setEdits(({ [field.key]: _, ...rest }) => rest);
                }}
                onRemove={(on) => {
                  setRemoved((old) => toggleIn(old, field.key, on));
                  setTested(null);
                }}
                problem={problem?.field === field.key ? problem.text : null}
              />
            ) : (
              <SettingRow
                key={field.key}
                field={field}
                edits={edits}
                setEdit={setEdit}
                problem={problem?.field === field.key ? problem.text : null}
                {...(field.sign_in ? { onDisconnect: (name: string, title: string) => setDisconnecting({ name, title }) } : {})}
              />
            ),
          )}
          {problem && !data.fields.some((f) => f.key === problem.field) ? <FieldProblem text={problem.text} /> : null}
          {tested ? (
            <p className={`configure-tested t-footnote ${tested.ok ? 'configure-tested--ok' : 'configure-tested--failed'}`} role="status">
              {tested.message}
            </p>
          ) : null}
        </form>
      ) : null}
      {disconnecting ? (
        <ConfirmDialog
          title={featuresCopy.connectors.disconnectTitle(disconnecting.title)}
          message={featuresCopy.connectors.disconnectMessage}
          confirm={featuresCopy.connectors.disconnect}
          cancel={commonCopy.cancel}
          onConfirm={() => void disconnect()}
          onCancel={() => setDisconnecting(null)}
        />
      ) : null}
    </Dialog>
  );
}
