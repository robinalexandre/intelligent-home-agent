/**
 * Réglages › Sessions: "Piloter les sessions depuis Lineup", one switch per computer (`PUT
 * /sessions/remote/machines/<machine>`), with where its runner and its own switch stand. The
 * computer must also turn it on itself (`session_remote.py on`); the hub never writes that.
 */

import { useQueryClient } from '@tanstack/react-query';
import { useId, useState } from 'react';
import { hub } from '../../../api/hub';
import { setMachineEnabled, type RemoteMachine, type RemoteStatus } from '../../../api/sessionsRemote';
import { EmptyState } from '../../../design/components';
import { Icon } from '../../../design/Icon';
import { commonCopy } from '../../../shared/copy';
import { useNow } from '../../../shared/hooks';
import { useToast } from '../../../shared/toast';
import { AssistantPage, FormSection } from '../../settings/AssistantParts';
import { remoteCopy } from './copy';
import { computerLine, machineName, pollLine, remoteErrorText } from './model';
import { REMOTE_KEY, trusted, useRemoteStatus } from './queries';
import './remote.css';

export function RemoteSettingsScreen() {
  const copy = remoteCopy.settings;
  const status = useRemoteStatus(true);
  const now = useNow(30_000);
  const queryClient = useQueryClient();
  const toast = useToast();
  const [problem, setProblem] = useState<string | null>(null);

  const change = async (machine: RemoteMachine, enabled: boolean) => {
    const key = [...REMOTE_KEY, 'status'];
    const before = queryClient.getQueryData<RemoteStatus | null>(key);
    setProblem(null);
    if (before) {
      queryClient.setQueryData<RemoteStatus>(key, {
        ...before,
        machines: before.machines.map((m) => (m.machine === machine.machine ? { ...m, enabled } : m)),
      });
    }
    try {
      // Turning a computer off is any paired app's; turning it on, a trusted one's.
      const answer = await (enabled ? trusted(() => setMachineEnabled(hub, machine.machine, true)) : setMachineEnabled(hub, machine.machine, false));
      toast.show({ text: enabled ? copy.turnedOn(machine.machine) : copy.turnedOff(machine.machine) });
      if (answer && before) {
        queryClient.setQueryData<RemoteStatus>(key, {
          ...before,
          machines: before.machines.map((m) => (m.machine === answer.machine ? answer : m)),
        });
      }
    } catch (error) {
      if (before) queryClient.setQueryData(key, before);
      setProblem(remoteErrorText(error));
    } finally {
      void queryClient.invalidateQueries({ queryKey: REMOTE_KEY });
    }
  };

  let body;
  if (status.isPending) {
    body = <p className="t-secondary">{copy.loading}</p>;
  } else if (status.isError) {
    body = <EmptyState action={{ label: commonCopy.retry, onClick: () => void status.refetch() }}>{remoteErrorText(status.error)}</EmptyState>;
  } else if (!status.data) {
    body = <EmptyState>{commonCopy.error.notFound}</EmptyState>;
  } else if (status.data.machines.length === 0) {
    body = (
      <FormSection title={copy.section} footer={copy.footer}>
        <p className="t-secondary">{copy.empty}</p>
      </FormSection>
    );
  } else {
    body = (
      <FormSection title={copy.section} footer={copy.footer}>
        {status.data.machines.map((machine) => (
          <MachineSwitch key={machine.machine} machine={machine} now={now} onChange={(on) => void change(machine, on)} />
        ))}
      </FormSection>
    );
  }

  return (
    <AssistantPage title={copy.title}>
      {problem ? (
        <p className="assistant__problem" role="alert">
          <Icon name="attention" size={14} />
          <span>{problem}</span>
        </p>
      ) : null}
      {body}
    </AssistantPage>
  );
}

function MachineSwitch({ machine, now, onChange }: { machine: RemoteMachine; now: Date; onChange: (on: boolean) => void }) {
  const id = useId();
  const detailId = useId();
  const copy = remoteCopy.settings;
  const lines = [
    machine.enabled && machine.ready ? copy.ready : null,
    machine.runner ? pollLine(machine, now) : copy.noRunner,
    computerLine(machine),
    machine.runner ? (machine.repos.length > 0 ? copy.repos(machine.repos.map((repo) => repo.id).join(', ')) : copy.noRepos) : null,
  ].filter((line): line is string => line !== null);
  return (
    <div className="remote-machine">
      <div className="form-row form-toggle">
        <label htmlFor={id}>
          <span className={`remote-machine__dot${machine.online ? ' is-online' : ''}`} aria-hidden="true" />
          {machineName(machine)}
        </label>
        <input
          id={id}
          type="checkbox"
          role="switch"
          checked={machine.enabled}
          aria-describedby={detailId}
          onChange={(event) => onChange(event.target.checked)}
        />
      </div>
      <ul className="remote-machine__lines t-footnote t-secondary" id={detailId}>
        {lines.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </div>
  );
}
