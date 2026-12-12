/**
 * « Nouvelle session »: a computer piloted from Lineup, a folder it allows, a branch if any,
 * the mode and the first message (`POST /sessions/remote/start`). The hub lists the session
 * at once; the dialog opens it.
 */

import { useQueryClient } from '@tanstack/react-query';
import { useId, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { paths } from '../../../app/links';
import { newIdempotencyKey } from '../../../api/client';
import { hub } from '../../../api/hub';
import { startSession, type RemoteStatus } from '../../../api/sessionsRemote';
import { Dialog, FieldProblem } from '../../../design/Dialog';
import { commonCopy } from '../../../shared/copy';
import { useToast } from '../../../shared/toast';
import { remoteCopy } from './copy';
import { defaultRepo, machineName, modeLabel, plainBranch, remoteErrorText, sendBlocker } from './model';
import { COMMANDS_KEY, trusted } from './queries';

export function NewSessionDialog({ status, onClose }: { status: RemoteStatus; onClose: () => void }) {
  const copy = remoteCopy.start;
  const toast = useToast();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const ids = { computer: useId(), repo: useId(), branch: useId(), mode: useId(), prompt: useId(), help: useId() };
  const ready = status.machines.filter((machine) => machine.enabled && sendBlocker(machine) === null);
  const [machineId, setMachineId] = useState(ready[0]?.machine ?? '');
  const machine = ready.find((m) => m.machine === machineId);
  const [repo, setRepo] = useState(defaultRepo(machine));
  const [branch, setBranch] = useState('');
  const modes = status.permission_modes;
  const [mode, setMode] = useState(modes.includes('default') ? 'default' : (modes[0] ?? 'default'));
  const [text, setText] = useState('');
  const [key] = useState(newIdempotencyKey);
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const branchOk = plainBranch(branch);
  const canStart = Boolean(machine) && Boolean(repo) && branchOk && text.trim() !== '' && !working;

  const start = async () => {
    if (!machine || !canStart) return;
    setWorking(true);
    setProblem(null);
    try {
      const command = await trusted(() =>
        startSession(
          hub,
          {
            machine: machine.machine,
            repo,
            ...(branch.trim() ? { branch: branch.trim() } : {}),
            text: text.trim(),
            permission_mode: mode,
          },
          key,
        ),
      );
      toast.show({ text: copy.started(machine.machine) });
      void queryClient.invalidateQueries({ queryKey: ['sessions', 'list'] });
      void queryClient.invalidateQueries({ queryKey: COMMANDS_KEY });
      onClose();
      if (command.session_id) navigate(paths.session(command.session_id));
    } catch (error) {
      setProblem(remoteErrorText(error));
    } finally {
      setWorking(false);
    }
  };

  const footer = (
    <>
      <button type="button" className="button" onClick={onClose}>
        {commonCopy.cancel}
      </button>
      <button type="button" className="button button--primary" disabled={!canStart} onClick={() => void start()}>
        {working ? copy.starting : copy.start}
      </button>
    </>
  );

  if (ready.length === 0) {
    return (
      <Dialog title={copy.title} onClose={onClose} footer={<button type="button" className="button" onClick={onClose}>{commonCopy.close}</button>}>
        <p className="t-secondary">{copy.none}</p>
        <Link to={paths.sessionsSettings()} onClick={onClose}>
          {remoteCopy.settings.title}
        </Link>
      </Dialog>
    );
  }

  return (
    <Dialog title={copy.title} onClose={onClose} footer={footer}>
      <div className="dialog__fields remote-start">
        <label className="field" htmlFor={ids.computer}>
          <span className="field__label">{copy.computer}</span>
          <select
            id={ids.computer}
            className="assistant__select"
            value={machineId}
            onChange={(event) => {
              setMachineId(event.target.value);
              setRepo(defaultRepo(ready.find((m) => m.machine === event.target.value)));
            }}
          >
            {ready.map((m) => (
              <option key={m.machine} value={m.machine}>
                {machineName(m)}
              </option>
            ))}
          </select>
        </label>
        <label className="field" htmlFor={ids.repo}>
          <span className="field__label">{copy.repo}</span>
          {machine && machine.repos.length > 0 ? (
            <select id={ids.repo} className="assistant__select" value={repo} onChange={(event) => setRepo(event.target.value)}>
              {machine.repos.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.default ? copy.repoDefault(item.id) : item.id}
                </option>
              ))}
            </select>
          ) : (
            <span id={ids.repo} className="t-secondary">
              {copy.noRepos}
            </span>
          )}
        </label>
        <div className="field">
          <label className="field__label" htmlFor={ids.branch}>
            {copy.branch}
          </label>
          <input
            id={ids.branch}
            className="field__input t-mono"
            value={branch}
            onChange={(event) => setBranch(event.target.value)}
            aria-describedby={ids.help}
            aria-invalid={!branchOk || undefined}
            autoComplete="off"
            spellCheck={false}
            placeholder="feat/export/csv"
          />
          <span className="field__help" id={ids.help}>
            {branchOk ? copy.branchHelp : remoteCopy.error.branch}
          </span>
        </div>
        <label className="field" htmlFor={ids.mode}>
          <span className="field__label">{remoteCopy.mode.label}</span>
          <select id={ids.mode} className="assistant__select" value={mode} onChange={(event) => setMode(event.target.value)}>
            {modes.map((value) => (
              <option key={value} value={value}>
                {modeLabel(value)}
              </option>
            ))}
          </select>
        </label>
        <label className="field" htmlFor={ids.prompt}>
          <span className="field__label">{copy.prompt}</span>
          <textarea
            id={ids.prompt}
            className="field__input field__input--area"
            rows={5}
            value={text}
            onChange={(event) => setText(event.target.value)}
            maxLength={20000}
            data-autofocus
          />
        </label>
        <FieldProblem text={problem} />
      </div>
    </Dialog>
  );
}
