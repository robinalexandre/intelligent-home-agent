/** A watch's form: what to look for, its criteria, where, how often and when to tell. */

import { useId, useState } from 'react';
import { CONDITIONS, WATCH_EVERY, WATCH_KINDS, type CatalogSite, type WatchDetail, type WatchInput } from '../../api/watches';
import { Dialog } from '../../design/Dialog';
import { commonCopy } from '../../shared/copy';
import { AssistantProblem, SwitchRow } from '../settings/AssistantParts';
import { watchesCopy as copy } from './copy';
import { draftOf, emptyDraft, inputOf, type WatchDraft } from './watchesModel';

export function WatchEditorDialog({
  watch,
  catalog,
  onClose,
  onSave,
}: {
  watch: WatchDetail | null;
  catalog: CatalogSite[];
  onClose: () => void;
  /** The failure in words, or null once saved. */
  onSave: (input: WatchInput) => Promise<string | null>;
}) {
  const ids = useId();
  const [draft, setDraft] = useState<WatchDraft>(() => (watch ? draftOf(watch, catalog) : emptyDraft()));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const named = catalog.filter((site) => site.key !== 'any');
  const update = (change: Partial<WatchDraft>) => setDraft((current) => ({ ...current, ...change }));
  const daily = draft.every === 'day' || draft.every === '3 days' || draft.every === 'week';

  const submit = async () => {
    const checked = inputOf(draft, catalog);
    if ('error' in checked) {
      setProblem(checked.error);
      return;
    }
    setBusy(true);
    const failed = await onSave(checked.input);
    setBusy(false);
    if (failed) setProblem(failed);
    else onClose();
  };

  const row = (label: string, field: keyof WatchDraft, props: Record<string, unknown> = {}) => (
    <div className="form-row">
      <label htmlFor={`${ids}-${field}`}>{label}</label>
      <input
        id={`${ids}-${field}`}
        className="field__input form-input--end watch-form__input"
        value={String(draft[field])}
        onChange={(event) => update({ [field]: event.target.value } as Partial<WatchDraft>)}
        {...props}
      />
    </div>
  );

  return (
    <Dialog
      title={watch ? copy.form.editTitle : copy.form.newTitle}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="button" onClick={onClose}>
            {commonCopy.cancel}
          </button>
          <button type="submit" form={`${ids}-form`} className="button button--primary" disabled={busy || !draft.query.trim()}>
            {watch ? copy.form.save : copy.form.create}
          </button>
        </>
      }
    >
      <form
        id={`${ids}-form`}
        className="dialog-form watch-form"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        {problem ? <AssistantProblem text={problem} /> : null}
        <div className="form-card">
          <div className="form-field">
            <label className="visually-hidden" htmlFor={`${ids}-query`}>
              {copy.form.query}
            </label>
            <input
              id={`${ids}-query`}
              className="form-input form-input--title"
              placeholder={copy.form.query}
              value={draft.query}
              maxLength={200}
              onChange={(event) => update({ query: event.target.value.replace(/[\r\n]/g, '') })}
              data-autofocus
            />
          </div>
          <div className="form-field">
            <label className="visually-hidden" htmlFor={`${ids}-name`}>
              {copy.form.name}
            </label>
            <input
              id={`${ids}-name`}
              className="form-input"
              placeholder={copy.form.name}
              value={draft.name}
              maxLength={80}
              onChange={(event) => update({ name: event.target.value.replace(/[\r\n]/g, '') })}
            />
          </div>
          <div className="form-row">
            <label htmlFor={`${ids}-kind`}>{copy.form.kind}</label>
            <select id={`${ids}-kind`} className="assistant__select" value={draft.kind} onChange={(event) => update({ kind: event.target.value as WatchDraft['kind'] })}>
              {WATCH_KINDS.map((kind) => (
                <option key={kind} value={kind}>
                  {copy.kind[kind]}
                </option>
              ))}
            </select>
          </div>
        </div>

        <section className="form-section" aria-labelledby={`${ids}-criteria`}>
          <h3 className="form-section-title t-section-header" id={`${ids}-criteria`}>
            {copy.form.criteria}
          </h3>
          <div className="form-card">
            {row(copy.form.maxPrice, 'maxPrice', { inputMode: 'decimal' })}
            {row(copy.form.currency, 'currency', { maxLength: 3 })}
            {row(copy.form.place, 'place', { maxLength: 80 })}
            {row(copy.form.radius, 'radius', { inputMode: 'numeric' })}
            {row(copy.form.from, 'from', { type: 'date' })}
            {row(copy.form.to, 'to', { type: 'date' })}
            <div className="form-row">
              <label htmlFor={`${ids}-condition`}>{copy.form.condition}</label>
              <select
                id={`${ids}-condition`}
                className="assistant__select"
                value={draft.condition}
                onChange={(event) => update({ condition: event.target.value as WatchDraft['condition'] })}
              >
                {CONDITIONS.map((condition) => (
                  <option key={condition} value={condition}>
                    {copy.conditions[condition]}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </section>

        <section className="form-section" aria-labelledby={`${ids}-sites`}>
          <h3 className="form-section-title t-section-header" id={`${ids}-sites`}>
            {copy.form.sites}
          </h3>
          <div className="form-card">
            <SwitchRow label={copy.form.anySite} checked={draft.any} onChange={(any) => update({ any })} />
            {named.map((site) => {
              const note = site.status === 'needs_computer' ? copy.form.needsComputer : site.status === 'needs_setup' ? copy.form.needsSetup : '';
              return (
                <div key={site.key} className="form-row form-toggle">
                  <label htmlFor={`${ids}-site-${site.key}`}>
                    {site.label}
                    {note ? <span className="t-footnote t-secondary">{note}</span> : null}
                  </label>
                  <input
                    id={`${ids}-site-${site.key}`}
                    type="checkbox"
                    checked={draft.catalog.includes(site.key)}
                    onChange={(event) =>
                      update({
                        catalog: event.target.checked ? [...draft.catalog, site.key] : draft.catalog.filter((key) => key !== site.key),
                      })
                    }
                  />
                </div>
              );
            })}
            <div className="form-field">
              <label className="t-subheadline" htmlFor={`${ids}-other`}>
                {copy.form.otherSites}
              </label>
              <textarea
                id={`${ids}-other`}
                className="form-input form-textarea watch-form__other"
                rows={3}
                placeholder={copy.form.otherSitesPlaceholder}
                value={draft.other}
                onChange={(event) => update({ other: event.target.value })}
              />
            </div>
          </div>
          <p className="form-footnote t-footnote t-secondary">{copy.form.sitesFooter}</p>
        </section>

        <section className="form-section" aria-labelledby={`${ids}-when`}>
          <h3 className="form-section-title t-section-header" id={`${ids}-when`}>
            {copy.form.when}
          </h3>
          <div className="form-card">
            <div className="form-row">
              <label htmlFor={`${ids}-every`}>{copy.form.every}</label>
              <select
                id={`${ids}-every`}
                className="assistant__select"
                value={draft.every}
                onChange={(event) => update({ every: event.target.value as WatchDraft['every'] })}
              >
                {WATCH_EVERY.map((every) => (
                  <option key={every} value={every}>
                    {copy.every[every]}
                  </option>
                ))}
              </select>
            </div>
            {daily ? row(copy.form.at, 'at', { type: 'time' }) : null}
          </div>
        </section>

        <section className="form-section" aria-labelledby={`${ids}-alerts`}>
          <h3 className="form-section-title t-section-header" id={`${ids}-alerts`}>
            {copy.form.alerts}
          </h3>
          <div className="form-card">
            <SwitchRow label={copy.form.alertNew} checked={draft.alertNew} onChange={(alertNew) => update({ alertNew })} />
            {row(copy.form.alertDrop, 'drop', { inputMode: 'decimal' })}
            {row(copy.form.alertBelow, 'below', { inputMode: 'decimal' })}
            <SwitchRow label={copy.form.alertStock} checked={draft.stock} onChange={(stock) => update({ stock })} />
          </div>
          <p className="form-footnote t-footnote t-secondary">
            {copy.form.alertsFooter} {copy.detail.readOnly}
          </p>
        </section>
      </form>
    </Dialog>
  );
}
