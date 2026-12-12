/**
 * The remote browser's exits and the rule of each site (docs/hub-api.md §31): direct, a VPN in a
 * country, the home connection through one of the tailnet's exit nodes. Edited as a draft, sent
 * with one Save. Shown only where the hub answers `GET /browser/exits`; a `404` shows nothing.
 */

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useId, useState } from 'react';
import { isHubError } from '../../api/errors';
import { hub } from '../../api/hub';
import {
  browserExitsQuery,
  isUserspace,
  saveBrowserExits,
  type BrowserExit,
  type BrowserExits,
  type ExitNode,
  type SiteRule,
} from '../../api/browserExits';
import { Dialog, FieldProblem } from '../../design/Dialog';
import { commonCopy } from '../../shared/copy';
import { useToast } from '../../shared/toast';
import { assistantErrorText } from './AssistantParts';
import { browserExitsCopy as copy } from './copy';

/** The button under the browser's row: nothing until the hub says it has the exits. */
export function BrowserExitsRow() {
  const exits = useQuery({ ...browserExitsQuery(hub), retry: false });
  const [open, setOpen] = useState(false);
  if (!exits.data) return null;
  return (
    <div className="assistant-row">
      <button type="button" className="button button--plain" onClick={() => setOpen(true)}>
        {copy.open}
      </button>
      <p className="t-footnote t-secondary">{copy.footer}</p>
      {open ? <BrowserExitsSheet data={exits.data} onClose={() => setOpen(false)} /> : null}
    </div>
  );
}

function exitLabel(exit: BrowserExit): string {
  return copy.exitName[exit.kind] ?? exit.id;
}

function nodeLine(node: ExitNode): string {
  const kind = isUserspace(node) ? copy.nodeUserspace : node.type === 'kernel' ? copy.nodeKernel : copy.nodeUnknown;
  return node.online === false ? `${kind} ${copy.nodeOffline}` : kind;
}

function BrowserExitsSheet({ data, onClose }: { data: BrowserExits; onClose: () => void }) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const introId = useId();
  const [exits, setExits] = useState<BrowserExit[]>(data.exits);
  const [rules, setRules] = useState<SiteRule[]>(data.rules);
  const [domain, setDomain] = useState('');
  const [target, setTarget] = useState('direct');
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const find = (kind: string) => exits.find((exit) => exit.kind === kind);
  const vpn = find('vpn');
  const home = find('home');
  const offered = (kind: string) => data.available.includes(kind) || find(kind) !== undefined;
  const nodes = data.nodes;

  const edit = (kind: string, change: Partial<BrowserExit>) =>
    setExits((list) => list.map((exit) => (exit.kind === kind ? { ...exit, ...change } : exit)));
  const toggle = (kind: 'vpn' | 'home', on: boolean) => {
    if (on) {
      setExits((list) => [...list, { id: kind, kind, ...(kind === 'vpn' ? { country: '' } : { node: '' }) }]);
    } else {
      setExits((list) => list.filter((exit) => exit.kind !== kind));
      setRules((list) => list.filter((rule) => rule.exit !== kind));
      if (target === kind) setTarget('direct');
    }
  };

  const addRule = () => {
    const site = domain.trim().toLowerCase().replace(/^\.+|\.+$/g, '');
    if (!site) return;
    setRules((list) => [...list.filter((rule) => rule.domain !== site), { domain: site, exit: target }]);
    setDomain('');
  };

  const save = async () => {
    setSaving(true);
    setProblem(null);
    try {
      const after = await saveBrowserExits(hub, exits, rules);
      queryClient.setQueryData(browserExitsQuery(hub).queryKey, after);
      toast.show({ text: copy.saved });
      onClose();
    } catch (error) {
      setProblem(isHubError(error) && error.detail.trim() ? error.detail.trim() : assistantErrorText(error, copy.failed));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      title={copy.title}
      onClose={onClose}
      describedBy={introId}
      footer={
        <>
          <button type="button" className="button button--plain" onClick={onClose}>
            {commonCopy.cancel}
          </button>
          <button type="button" className="button" disabled={saving} onClick={() => void save()}>
            {saving ? copy.saving : copy.save}
          </button>
        </>
      }
    >
      <p className="t-subheadline t-secondary" id={introId}>
        {copy.intro}
      </p>

      <h3 className="t-headline">{copy.exits}</h3>
      <div className="configure-object" data-testid="exit-direct">
        <span className="configure-object__text">
          <span>{copy.exitName.direct}</span>
          <span className="t-footnote t-secondary">{copy.directNote}</span>
        </span>
      </div>

      {offered('vpn') ? (
        <div className="configure-object exits-exit" data-testid="exit-vpn">
          <label className="exits-exit__switch">
            <input type="checkbox" role="switch" checked={vpn !== undefined} onChange={(event) => toggle('vpn', event.target.checked)} />
            <span>{copy.exitName.vpn}</span>
          </label>
          {vpn ? (
            <label className="field">
              <span className="field__label">{copy.country}</span>
              <input
                className="field__input"
                value={vpn.country ?? ''}
                maxLength={60}
                placeholder={copy.countryHint}
                onChange={(event) => edit('vpn', { country: event.target.value })}
              />
            </label>
          ) : null}
          {vpn?.unavailable ? <span className="t-footnote t-secondary">{copy.unavailable}</span> : null}
        </div>
      ) : null}

      {offered('home') ? (
        <div className="configure-object exits-exit" data-testid="exit-home">
          <label className="exits-exit__switch">
            <input type="checkbox" role="switch" checked={home !== undefined} onChange={(event) => toggle('home', event.target.checked)} />
            <span>{copy.exitName.home}</span>
          </label>
          {home?.unavailable ? <span className="t-footnote t-secondary">{copy.unavailable}</span> : null}
          {home && nodes === null ? <span className="t-footnote t-secondary">{copy.nodesUnreachable}</span> : null}
          {home && nodes !== null && nodes.length === 0 ? <span className="t-footnote t-secondary">{copy.noNodes}</span> : null}
          {home && nodes && nodes.length > 0 ? (
            <fieldset className="exits-nodes">
              <legend className="t-footnote t-secondary">{copy.node}</legend>
              {nodes.map((node) => (
                <label key={node.id} className="exits-node">
                  <input
                    type="radio"
                    name="exit-node"
                    checked={home.node === node.id}
                    onChange={() => edit('home', { node: node.id })}
                  />
                  <span className="configure-object__text">
                    <span>{node.name || node.id}</span>
                    <span className={isUserspace(node) ? 't-footnote exits-node__warn' : 't-footnote t-secondary'}>{nodeLine(node)}</span>
                  </span>
                </label>
              ))}
            </fieldset>
          ) : null}
        </div>
      ) : null}

      <h3 className="t-headline">{copy.rules}</h3>
      {rules.length === 0 ? <p className="t-footnote t-secondary">{copy.rulesEmpty}</p> : null}
      {rules.map((rule) => (
        <div key={rule.domain} className="configure-object" data-testid={`rule-${rule.domain}`}>
          <span className="configure-object__text">
            <span>{rule.domain}</span>
            {rule.unavailable ? <span className="t-footnote t-secondary">{copy.ruleUnavailable}</span> : null}
          </span>
          <span className="exits-rule__actions">
            <select
              className="assistant__select"
              aria-label={copy.exitFor(rule.domain)}
              value={rule.exit}
              onChange={(event) => setRules((list) => list.map((r) => (r.domain === rule.domain ? { ...r, exit: event.target.value } : r)))}
            >
              {exits.map((exit) => (
                <option key={exit.id} value={exit.id}>
                  {exitLabel(exit)}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="button button--plain button--destructive-text"
              aria-label={copy.remove(rule.domain)}
              onClick={() => setRules((list) => list.filter((r) => r.domain !== rule.domain))}
            >
              {copy.removeAction}
            </button>
          </span>
        </div>
      ))}
      <div className="configure-object-form">
        <label className="field">
          <span className="field__label">{copy.site}</span>
          <input
            className="field__input"
            value={domain}
            placeholder="shop.example"
            autoCapitalize="none"
            spellCheck={false}
            onChange={(event) => setDomain(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                event.preventDefault();
                addRule();
              }
            }}
          />
        </label>
        <label className="field">
          <span className="field__label">{copy.goesThrough}</span>
          <select className="field__input" value={target} onChange={(event) => setTarget(event.target.value)}>
            {exits.map((exit) => (
              <option key={exit.id} value={exit.id}>
                {exitLabel(exit)}
              </option>
            ))}
          </select>
        </label>
        <button type="button" className="button" disabled={domain.trim() === ''} onClick={addRule}>
          {copy.add}
        </button>
      </div>
      <p className="t-footnote t-secondary">{copy.rulesFooter}</p>
      <FieldProblem text={problem} />
    </Dialog>
  );
}
