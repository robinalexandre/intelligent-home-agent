/**
 * Which computers run by themselves the handoffs the hub signs (docs/hub-api.md §6.2, level 7).
 * The app can only ask: each request shows up in its computer's handoff list, and that computer
 * alone approves it. There is no Approve button anywhere in the app, on purpose, and no shell
 * line from the server is ever shown (`trustCommands`).
 */

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useId, useState } from 'react';
import { askComputer, handoffTrustQuery, withdrawRequest, type TrustComputer } from '../../api/handoffTrust';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import { Dialog, FieldProblem } from '../../design/Dialog';
import { commonCopy } from '../../shared/copy';
import { useToast } from '../../shared/toast';
import { copyText } from '../sessions/queries';
import { assistantErrorText } from './AssistantParts';
import { featuresCopy } from './copy';
import { SIGNER, trustCommands, validFingerprint } from './trustCommands';

const ASKABLE = new Set(['none', 'refused', 'withdrawn', 'outdated']);

export function trustStatusText(computer: TrustComputer): string {
  const copy = featuresCopy.trust;
  const say = copy.status[computer.status];
  return say ? say(computer.computer) : copy.unknown(computer.computer);
}

function CommandLine({ label, command }: { label: string; command: string }) {
  const copy = featuresCopy.trust;
  const toast = useToast();
  return (
    <div className="trust-command">
      <span className="t-footnote t-secondary">{label}</span>
      <div className="configure-secret">
        <code className="trust-command__line">{command}</code>
        <button
          type="button"
          className="button button--plain"
          onClick={() => void copyText(command).then((ok) => toast.show({ text: ok ? copy.copied : copy.copyFailed }))}
        >
          {copy.copy}
        </button>
      </div>
    </div>
  );
}

/**
 * What a waiting computer is told: approve it there, from its handoff list. The lines are a
 * convenience under it, built here from the request's id and the hub's fingerprint
 * (`trustCommands`), never from text the server sends; either malformed, no line at all.
 */
function WaitingHelp({ computer, id, fingerprint }: { computer: string; id: string; fingerprint: string }) {
  const copy = featuresCopy.trust;
  const commands = trustCommands(id, fingerprint);
  if (!commands) return <span className="t-footnote trust-computer__help">{copy.openHandoff(computer)}</span>;
  return (
    <>
      <span className="t-footnote trust-computer__help">{copy.approveThere(computer)}</span>
      <CommandLine label={copy.approveOn(computer)} command={commands.approve} />
      <CommandLine label={copy.refuseOn} command={commands.refuse} />
    </>
  );
}

function ComputerRow({
  computer,
  fingerprint,
  busy,
  onAsk,
  onWithdraw,
}: {
  computer: TrustComputer;
  fingerprint: string;
  busy: boolean;
  onAsk: () => void;
  onWithdraw: (id: string) => void;
}) {
  const copy = featuresCopy.trust;
  const request = computer.request;
  return (
    <div className={`configure-object trust-computer trust-computer--${computer.status}`} data-testid={`trust-${computer.computer}`}>
      <span className="configure-object__text">
        <span>{computer.computer}</span>
        <span className="t-footnote t-secondary trust-computer__status">{trustStatusText(computer)}</span>
        {!computer.published ? <span className="t-footnote t-secondary">{copy.noKey}</span> : null}
        {computer.status === 'waiting' && request ? (
          <WaitingHelp computer={computer.computer} id={request.id} fingerprint={fingerprint} />
        ) : null}
      </span>
      <span className="trust-computer__actions">
        {ASKABLE.has(computer.status) ? (
          <button type="button" className="button" disabled={busy} onClick={onAsk}>
            {copy.ask(computer.computer)}
          </button>
        ) : null}
        {computer.status === 'waiting' && request ? (
          <button type="button" className="button button--plain button--destructive-text" disabled={busy} onClick={() => onWithdraw(request.id)}>
            {copy.withdraw}
          </button>
        ) : null}
      </span>
    </div>
  );
}

export function HandoffTrustSheet({ onClose }: { onClose: () => void }) {
  const copy = featuresCopy.trust;
  const queryClient = useQueryClient();
  const toast = useToast();
  const query = handoffTrustQuery(hub);
  const trust = useQuery(query);
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const introId = useId();

  const put = (after: TrustComputer) =>
    queryClient.setQueryData(query.queryKey, (old) =>
      old ? { ...old, computers: old.computers.map((c) => (c.computer === after.computer ? after : c)) } : old,
    );

  const act = async (name: string, work: () => Promise<TrustComputer>, said: (computer: string) => string) => {
    setBusy(name);
    setProblem(null);
    try {
      put(await work());
      toast.show({ text: said(name) });
    } catch (error) {
      setProblem(isHubError(error) && error.detail.trim() ? error.detail.trim() : assistantErrorText(error, copy.failed));
      void trust.refetch();
    } finally {
      setBusy(null);
    }
  };

  const data = trust.data;
  return (
    <Dialog
      title={copy.title}
      onClose={onClose}
      describedBy={introId}
      footer={
        <button type="button" className="button" onClick={onClose}>
          {commonCopy.close}
        </button>
      }
    >
      <p className="t-subheadline t-secondary" id={introId}>
        {copy.intro}
      </p>
      {trust.error ? <FieldProblem text={isHubError(trust.error) && trust.error.detail.trim() ? trust.error.detail : copy.failed} /> : null}
      {data ? (
        <>
          {validFingerprint(data.fingerprint) ? (
            <p className="t-footnote t-secondary trust-fingerprint">{copy.fingerprint(SIGNER, data.fingerprint)}</p>
          ) : null}
          {data.computers.length === 0 ? <p className="t-footnote t-secondary">{copy.empty}</p> : null}
          <div className="trust-computers">
            {data.computers.map((computer) => (
              <ComputerRow
                key={computer.computer}
                computer={computer}
                fingerprint={data.fingerprint}
                busy={busy !== null}
                onAsk={() => void act(computer.computer, () => askComputer(hub, computer.computer), copy.asked)}
                onWithdraw={(id) => void act(computer.computer, () => withdrawRequest(hub, id), copy.withdrawn)}
              />
            ))}
          </div>
        </>
      ) : null}
      <FieldProblem text={problem} />
    </Dialog>
  );
}
