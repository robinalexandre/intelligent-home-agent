/**
 * Sending emails (feature `mail_send`): which mailboxes the assistant may send a draft from,
 * each off until the user turns it on, the limits the hub keeps, and the recent sends.
 * Addresses, subjects and errors come from the hub and the emails: text only.
 */

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useId } from 'react';
import { hub } from '../../api/hub';
import {
  refusalCode,
  sendAccountsQuery,
  sendActivityQuery,
  setAccountSend,
  type SendAccount,
  type SendAccounts,
  type SendActivity,
} from '../../api/mailSend';
import { agoAge, parseInstant } from '../../shared/format';
import { useNow } from '../../shared/hooks';
import { useToast } from '../../shared/toast';
import { AssistantPage, AssistantProblem, FormSection, assistantErrorText } from './AssistantParts';
import { assistantCopy, mailSendCopy as copy } from './copy';

const STATUSES = ['sent', 'failed', 'cancelled', 'held'] as const;
type KnownStatus = (typeof STATUSES)[number];
const known = (status: string): status is KnownStatus => (STATUSES as readonly string[]).includes(status);

function pick<T extends Record<string, string>>(table: T, value: string | null): string | null {
  return value !== null && Object.hasOwn(table, value) ? table[value as keyof T]! : null;
}

export function mailSendErrorText(error: unknown): string {
  if (refusalCode(error) === 'cannot_send') return copy.cannotSend;
  return assistantErrorText(error, copy.off);
}

export function MailSendScreen() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const accounts = useQuery({ ...sendAccountsQuery(hub), retry: false });
  const activity = useQuery({ ...sendActivityQuery(hub), retry: false });

  const change = async (account: SendAccount, send: boolean) => {
    const key = sendAccountsQuery(hub).queryKey;
    const before = queryClient.getQueryData(key);
    const replace = (state: SendAccounts | undefined, next: SendAccount) =>
      state ? { ...state, accounts: state.accounts.map((entry) => (entry.name === next.name ? next : entry)) } : state;
    queryClient.setQueryData(key, replace(before, { ...account, send }));
    try {
      const answer = await setAccountSend(hub, account.name, send);
      queryClient.setQueryData(key, (current) => replace(current, answer.account));
    } catch (error) {
      queryClient.setQueryData(key, before);
      toast.show({ text: mailSendErrorText(error) });
    }
  };

  const error = accounts.error ?? activity.error;
  return (
    <AssistantPage title={assistantCopy.mailSend}>
      <p className="mail-send__intro">{copy.intro}</p>
      {error ? (
        <AssistantProblem
          text={mailSendErrorText(error)}
          onRetry={() => {
            void accounts.refetch();
            void activity.refetch();
          }}
        />
      ) : null}
      {!error && (accounts.isPending || activity.isPending) ? <p className="t-secondary">{assistantCopy.loading}</p> : null}
      {accounts.data ? (
        <FormSection title={copy.mailboxes} footer={copy.limits(accounts.data.per_hour, accounts.data.undo_seconds)}>
          {accounts.data.accounts.length === 0 ? <p className="assistant-row t-secondary">{copy.noMailbox}</p> : null}
          {accounts.data.accounts.map((account) => (
            <MailboxSwitch key={account.name} account={account} onChange={(send) => void change(account, send)} />
          ))}
        </FormSection>
      ) : null}
      {activity.data ? (
        <FormSection title={copy.recent} footer={copy.recentFooter(activity.data.days)}>
          {activity.data.sends.length === 0 ? <p className="assistant-row t-secondary">{copy.recentEmpty}</p> : null}
          {activity.data.sends.map((entry) => (
            <SendRow key={entry.id} entry={entry} />
          ))}
        </FormSection>
      ) : null}
    </AssistantPage>
  );
}

function MailboxSwitch({ account, onChange }: { account: SendAccount; onChange: (send: boolean) => void }) {
  const id = useId();
  const detailId = useId();
  const blocked = !account.can_send;
  return (
    <div className={`mail-send__account${blocked ? ' mail-send__account--blocked' : ''}`} data-testid={`mailbox-${account.name}`}>
      <div className="form-row form-toggle">
        <label htmlFor={id} className="mail-send__name">
          <span className="t-headline" data-hub-content>
            {account.name}
          </span>
          {account.address ? (
            <span className="t-subheadline t-secondary" data-hub-content>
              {account.address}
            </span>
          ) : null}
        </label>
        <input
          id={id}
          type="checkbox"
          role="switch"
          checked={account.send && !blocked}
          disabled={blocked}
          aria-describedby={blocked ? detailId : undefined}
          onChange={(event) => onChange(event.target.checked)}
        />
      </div>
      {blocked ? (
        <p id={detailId} className="mail-send__why t-footnote t-secondary">
          {account.why ? <span data-hub-content>{account.why}</span> : copy.cannotSend}
        </p>
      ) : null}
    </div>
  );
}

function SendRow({ entry }: { entry: SendActivity }) {
  const now = useNow();
  const at = parseInstant(entry.at);
  const status = known(entry.status) ? entry.status : null;
  const details = [
    entry.attachments.length ? copy.attachments(entry.attachments.length) : null,
    pick(copy.sentCopy, entry.sent_copy),
    pick(copy.draft, entry.draft),
  ].filter((text): text is string => text !== null);
  return (
    <div className="assistant-row mail-send__row" data-testid={`send-${entry.id}`}>
      <div className="assistant-row__text">
        <p className="t-headline" data-hub-content>
          {entry.subject || copy.noSubject}
        </p>
        {entry.to.length ? <p className="t-subheadline t-secondary">{copy.to(entry.to.join(', '))}</p> : null}
        {entry.cc.length ? <p className="t-subheadline t-secondary">{copy.cc(entry.cc.join(', '))}</p> : null}
        <p className="t-footnote">
          <span className={`mail-send__status mail-send__status--${status ?? 'unknown'}`}>{copy.status[status ?? 'unknown']}</span>
          {at ? <span className="t-secondary"> · {agoAge(at, now)}</span> : null}
          <span className="t-secondary" data-hub-content>{` · ${entry.account}`}</span>
        </p>
        {entry.error ? (
          <p className="t-footnote mail-send__error" data-hub-content>
            {entry.error}
          </p>
        ) : null}
        {details.length ? <p className="t-footnote t-secondary">{details.join(' · ')}</p> : null}
      </div>
    </div>
  );
}
