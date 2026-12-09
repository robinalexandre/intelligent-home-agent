/**
 * Réglages › Travail confidentiel: the sites, repositories and computers whose items the hub
 * files as Pro (`HUB_PRO_HOSTS`, `HUB_PRO_REPOS`, `HUB_PRO_MACHINES`), edited here and kept by
 * the hub (`PUT /settings`). Hidden from a hub that does not answer the lists.
 */

import { useId, useState, type FormEvent } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { hub } from '../../api/hub';
import { isHubError } from '../../api/errors';
import { hasConfidential, setConfidentialList, settingsQuery, type ConfidentialKey } from '../../api/confidential';
import { Icon } from '../../design/Icon';
import { useToast } from '../../shared/toast';
import { assistantErrorText, FormSection } from './AssistantParts';
import { confidentialCopy as copy } from './copy';

const LISTS: { key: ConfidentialKey; text: 'hosts' | 'repos' | 'machines' }[] = [
  { key: 'pro_hosts', text: 'hosts' },
  { key: 'pro_repos', text: 'repos' },
  { key: 'pro_machines', text: 'machines' },
];

export function ConfidentialSection() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const query = settingsQuery(hub);
  const state = useQuery({ ...query, retry: false });

  if (!hasConfidential(state.data)) return null;
  const settings = state.data;

  const save = async (key: ConfidentialKey, names: string[]): Promise<boolean> => {
    try {
      queryClient.setQueryData(query.queryKey, await setConfidentialList(hub, key, names));
      return true;
    } catch (error) {
      toast.show({ text: isHubError(error, 'invalid') ? copy.refused : assistantErrorText(error, copy.off) });
      return false;
    }
  };

  return (
    <FormSection title={copy.title} footer={copy.footer}>
      {LISTS.map(({ key, text }) => (
        <NameList
          key={key}
          title={copy[text].title}
          help={copy[text].help}
          placeholder={copy[text].placeholder}
          names={settings[key]}
          onSave={(names) => save(key, names)}
        />
      ))}
    </FormSection>
  );
}

function NameList({
  title,
  help,
  placeholder,
  names,
  onSave,
}: {
  title: string;
  help: string;
  placeholder: string;
  names: string[];
  onSave: (names: string[]) => Promise<boolean>;
}) {
  const inputId = useId();
  const helpId = useId();
  const [draft, setDraft] = useState('');

  const add = async (event: FormEvent) => {
    event.preventDefault();
    const name = draft.trim();
    if (!name) return;
    if (await onSave([...names, name])) setDraft('');
  };

  return (
    <div className="confidential">
      <label className="t-headline" htmlFor={inputId}>
        {title}
      </label>
      <p className="t-footnote t-secondary" id={helpId}>
        {help}
      </p>
      {names.length === 0 ? (
        <p className="t-subheadline t-secondary">{copy.empty}</p>
      ) : (
        <ul className="confidential__names">
          {names.map((name) => (
            <li key={name} className="confidential__name">
              <span className="t-subheadline">{name}</span>
              <button
                type="button"
                className="button button--icon"
                aria-label={copy.remove(name)}
                onClick={() => void onSave(names.filter((other) => other !== name))}
              >
                <Icon name="close" size={14} />
              </button>
            </li>
          ))}
        </ul>
      )}
      <form className="confidential__add" onSubmit={(event) => void add(event)}>
        <input
          id={inputId}
          className="form-input"
          value={draft}
          placeholder={placeholder}
          aria-describedby={helpId}
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          onChange={(event) => setDraft(event.target.value)}
        />
        <button type="submit" className="button" disabled={!draft.trim()}>
          {copy.add}
        </button>
      </form>
    </div>
  );
}
