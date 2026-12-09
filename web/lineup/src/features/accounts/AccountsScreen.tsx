/**
 * Réglages › Comptes (docs/hub-api.md §28): every account the assistant reads, what it uses of
 * each (mail, calendars, contacts), paused, changed or removed; and a sheet to add one. Labels,
 * addresses and calendar names come from the hub as text: React renders them, never as markup.
 *
 * Coming back from Google's page, the hub sends the browser here with `?flow=<id>`: the
 * sign-in is then read until it is done.
 */

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useId, useState } from 'react';
import { useSearchParams } from 'react-router';
import {
  accountsQuery,
  changeAccount,
  refreshCalendars,
  removeAccount,
  type Access,
  type Account,
  type AccountChange,
  type Calendar,
  type Provider,
} from '../../api/accounts';
import { hub } from '../../api/hub';
import { ConfirmDialog } from '../../design/Dialog';
import { commonCopy } from '../../shared/copy';
import { useToast } from '../../shared/toast';
import { AssistantPage, AssistantProblem, FormSection, SwitchRow } from '../settings/AssistantParts';
import { AddAccountDialog, FlowDialog } from './AddAccountDialog';
import { accountsErrorText } from './errors';
import { accountsCopy as copy } from './copy';
import './accounts.css';

export function AccountsScreen() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const list = useQuery(accountsQuery(hub));
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<Account | null>(null);
  const [params, setParams] = useSearchParams();
  const returning = params.get('flow');

  const failed = (error: unknown) => toast.show({ text: accountsErrorText(error) });

  const replace = (account: Account) =>
    queryClient.setQueryData(accountsQuery(hub).queryKey, (old) =>
      old ? { ...old, accounts: old.accounts.map((entry) => (entry.id === account.id ? account : entry)) } : old,
    );

  const added = (account: Account) => {
    queryClient.setQueryData(accountsQuery(hub).queryKey, (old) =>
      old ? { ...old, accounts: [...old.accounts.filter((entry) => entry.id !== account.id), account] } : old,
    );
    toast.show({ text: copy.added });
  };

  const change = async (account: Account, body: AccountChange) => {
    try {
      replace(await changeAccount(hub, account.id, body));
    } catch (error) {
      failed(error);
    }
  };

  const reread = async (account: Account) => {
    try {
      replace(await refreshCalendars(hub, account.id));
      toast.show({ text: copy.refreshed });
    } catch (error) {
      failed(error);
    }
  };

  const remove = async (account: Account) => {
    try {
      await removeAccount(hub, account.id);
      queryClient.setQueryData(accountsQuery(hub).queryKey, (old) =>
        old ? { ...old, accounts: old.accounts.filter((entry) => entry.id !== account.id) } : old,
      );
      toast.show({ text: copy.removed });
    } catch (error) {
      failed(error);
    }
  };

  const providers = list.data?.providers ?? [];
  const accounts = list.data?.accounts ?? [];

  return (
    <AssistantPage title={copy.title}>
      <p className="t-secondary">{copy.intro}</p>
      {list.error ? <AssistantProblem text={accountsErrorText(list.error, copy.off)} onRetry={() => void list.refetch()} /> : null}
      {!list.error && list.isPending ? <p className="t-secondary">{copy.loading}</p> : null}
      {list.data && accounts.length === 0 ? <p className="t-secondary">{copy.empty}</p> : null}
      {accounts.map((account) => (
        <AccountCard
          key={account.id}
          account={account}
          provider={providers.find((p) => p.id === account.provider)}
          onChange={(body) => void change(account, body)}
          onRefresh={() => void reread(account)}
          onRemove={() => setRemoving(account)}
        />
      ))}
      {list.data ? (
        <button type="button" className="button button--primary accounts__add" onClick={() => setAdding(true)}>
          {copy.add}
        </button>
      ) : null}
      {adding ? (
        <AddAccountDialog
          providers={providers}
          onClose={() => setAdding(false)}
          onAdded={(account) => {
            setAdding(false);
            added(account);
          }}
        />
      ) : null}
      {returning ? (
        <FlowDialog
          flowId={returning}
          onClose={() => {
            const next = new URLSearchParams(params);
            next.delete('flow');
            setParams(next, { replace: true });
          }}
          onDone={(account) => {
            const next = new URLSearchParams(params);
            next.delete('flow');
            setParams(next, { replace: true });
            added(account);
          }}
        />
      ) : null}
      {removing ? (
        <ConfirmDialog
          title={copy.removeTitle(nameOf(removing))}
          message={copy.removeMessage}
          confirm={copy.remove}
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

export const nameOf = (account: Account) => account.label || account.address || account.id;

function AccountCard({
  account,
  provider,
  onChange,
  onRefresh,
  onRemove,
}: {
  account: Account;
  provider: Provider | undefined;
  onChange: (body: AccountChange) => void;
  onRefresh: () => void;
  onRemove: () => void;
}) {
  const { mail, calendar, contacts } = account.services;
  const status = account.paused ? 'paused' : account.status;
  return (
    <section className="accounts__account" aria-label={nameOf(account)} data-testid={`account-${account.id}`}>
      <div className="accounts__head">
        <div className="assistant-row__text">
          <p className="t-headline">{nameOf(account)}</p>
          <p className="t-subheadline t-secondary">
            {[provider?.name ?? account.provider, account.label && account.address ? account.address : ''].filter(Boolean).join(' · ')}
          </p>
        </div>
        <span className={`chip accounts__status accounts__status--${status}`}>{copy.status[status]}</span>
      </div>
      {account.error ? <AssistantProblem text={account.error} /> : null}
      <FormSection footer={account.paused ? copy.accountFooterPaused : account.source === 'server' ? copy.fromServer : undefined}>
        <SwitchRow label={copy.accountOn} checked={!account.paused} onChange={(on) => onChange({ paused: !on })} />
      </FormSection>
      {mail ? (
        <FormSection title={copy.service.mail} footer={mail.on && mail.access === 'write' ? copy.accessFooter.mail : undefined}>
          <ServiceHead
            label={copy.service.mail}
            on={mail.on}
            paused={mail.paused}
            onOn={(on) => onChange({ services: { mail: { on } } })}
            onPaused={(paused) => onChange({ services: { mail: { paused } } })}
          />
          {mail.on ? (
            <>
              <AccessRow value={mail.access} onChange={(access) => onChange({ services: { mail: { access } } })} />
              <SwitchRow label={copy.realtime} checked={mail.realtime} onChange={(realtime) => onChange({ services: { mail: { realtime } } })} />
              {mail.send_available ? (
                <>
                  <SwitchRow label={copy.send} checked={mail.send} onChange={(send) => onChange({ services: { mail: { send } } })} />
                  {mail.send_why ? <p className="t-footnote t-secondary accounts__note">{mail.send_why}</p> : null}
                </>
              ) : null}
            </>
          ) : null}
        </FormSection>
      ) : null}
      {calendar ? (
        <FormSection title={copy.service.calendar} footer={calendar.on ? copy.calendarsFooter : undefined}>
          <ServiceHead
            label={copy.service.calendar}
            on={calendar.on}
            paused={calendar.paused}
            onOn={(on) => onChange({ services: { calendar: { on } } })}
            onPaused={(paused) => onChange({ services: { calendar: { paused } } })}
          />
          {calendar.on ? (
            <>
              <AccessRow value={calendar.access} onChange={(access) => onChange({ services: { calendar: { access } } })} />
              {calendar.calendars.length === 0 ? <p className="assistant-row t-secondary">{copy.calendarsEmpty}</p> : null}
              {calendar.calendars.map((entry) => (
                <CalendarRow
                  key={entry.id}
                  account={account}
                  calendar={entry}
                  writable={calendar.access === 'write' && entry.can_write}
                  onChange={(change) => onChange({ services: { calendar: { calendars: [{ id: entry.id, ...change }] } } })}
                />
              ))}
              <div className="form-row">
                <button type="button" className="button button--plain" onClick={onRefresh}>
                  {copy.refreshCalendars}
                </button>
              </div>
            </>
          ) : null}
        </FormSection>
      ) : null}
      {contacts ? (
        <FormSection title={copy.service.contacts}>
          <ServiceHead
            label={copy.service.contacts}
            on={contacts.on}
            paused={contacts.paused}
            onOn={(on) => onChange({ services: { contacts: { on } } })}
            onPaused={(paused) => onChange({ services: { contacts: { paused } } })}
          />
        </FormSection>
      ) : null}
      <div className="assistant-row__actions accounts__actions" role="group" aria-label={copy.actions(nameOf(account))}>
        <button type="button" className="button button--plain assistant-row__destructive" onClick={onRemove}>
          {copy.remove}
        </button>
      </div>
    </section>
  );
}

/** A service ticked or not, and paused while ticked. */
function ServiceHead({
  label,
  on,
  paused,
  onOn,
  onPaused,
}: {
  label: string;
  on: boolean;
  paused: boolean;
  onOn: (on: boolean) => void;
  onPaused: (paused: boolean) => void;
}) {
  return (
    <div className="form-row form-toggle accounts__service">
      <label>
        <input type="checkbox" role="switch" checked={on} onChange={(event) => onOn(event.target.checked)} aria-label={label} />
        <span>{label}</span>
        {on && paused ? <span className="chip accounts__status accounts__status--paused">{copy.servicePaused}</span> : null}
      </label>
      {on ? (
        <button type="button" className="button button--plain" onClick={() => onPaused(!paused)} aria-label={`${paused ? copy.resume : copy.pause} · ${label}`}>
          {paused ? copy.resume : copy.pause}
        </button>
      ) : null}
    </div>
  );
}

function AccessRow({ value, onChange }: { value: Access; onChange: (access: Access) => void }) {
  const id = useId();
  return (
    <div className="form-row">
      <label htmlFor={id}>{copy.accessLabel}</label>
      <select id={id} className="assistant__select" value={value} onChange={(event) => onChange(event.target.value as Access)}>
        <option value="read">{copy.access.read}</option>
        <option value="write">{copy.access.write}</option>
      </select>
    </div>
  );
}

function CalendarRow({
  account,
  calendar,
  writable,
  onChange,
}: {
  account: Account;
  calendar: Calendar;
  writable: boolean;
  onChange: (change: { show?: boolean; write?: boolean; default?: boolean }) => void;
}) {
  return (
    <div className="form-row accounts__calendar" data-testid={`calendar-${account.id}-${calendar.id}`}>
      <span className="accounts__calendar-name">
        <span className="accounts__dot" style={calendar.color ? { background: calendar.color } : undefined} aria-hidden />
        <span>{calendar.name}</span>
      </span>
      <span className="form-row__end accounts__calendar-choices">
        <label>
          <input type="checkbox" checked={calendar.show} onChange={(event) => onChange({ show: event.target.checked })} />
          {copy.calendarShow}
        </label>
        <label>
          <input
            type="checkbox"
            checked={writable && calendar.write}
            disabled={!writable}
            onChange={(event) => onChange({ write: event.target.checked })}
          />
          {copy.calendarWrite}
        </label>
        <label>
          <input
            type="radio"
            name="accounts-default-calendar"
            checked={calendar.default}
            disabled={!writable || !calendar.write}
            onChange={() => onChange({ default: true })}
          />
          {copy.calendarDefault}
        </label>
      </span>
    </div>
  );
}
