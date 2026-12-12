/**
 * The pieces the Dev details share (the native `DevComponents.swift`): state card, sections,
 * info rows, chips, change lines, the action bar with its menu, dialogs and sheets.
 */

import {
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from 'react';
import { Link } from 'react-router';
import type { Host } from '../../api/types';
import { SkeletonRow, StatusGlyph, statusTone, type ItemStatus } from '../../design/components';
import { commonCopy } from '../../shared/copy';
import { devCopy } from './copy';
import { DevIcon, type DevIconName } from './DevIcon';
import { hostLabel } from '../../shared/hosts';
import type { ChangeLine } from './model';

// --- Detail layout --------------------------------------------------------------------------

export function DetailHeader({
  title,
  titleLang = 'en',
  subtitle,
  children,
}: {
  title: string;
  titleLang?: string | undefined;
  subtitle?: string | null;
  children?: ReactNode;
}) {
  return (
    <header className="dev-header">
      <h1 className="dev-header__title t-title2" lang={titleLang}>
        {title}
      </h1>
      {subtitle ? <p className="dev-header__subtitle t-mono">{subtitle}</p> : null}
      {children ? <div className="dev-chips">{children}</div> : null}
    </header>
  );
}

export function Chip({
  children,
  icon,
  tone = 'neutral',
  to,
  linkState,
}: {
  children: ReactNode;
  icon?: DevIconName;
  tone?: 'neutral' | 'tint' | 'ok' | 'pending';
  to?: string;
  linkState?: unknown;
}) {
  const body = (
    <>
      {icon ? <DevIcon name={icon} size={12} /> : null}
      <span>{children}</span>
    </>
  );
  const className = `dev-chip dev-chip--${tone}`;
  return to ? (
    <Link to={to} state={linkState} className={className}>
      {body}
    </Link>
  ) : (
    <span className={className}>{body}</span>
  );
}

export function HostChip({ host }: { host: Host }) {
  return <Chip icon={host === 'ado' ? 'building' : 'code'}>{hostLabel(host)}</Chip>;
}

/** The largest text of a detail: the state sentence with its glyph, then the lines that apply. */
export function StateCard({
  status,
  sentence,
  asLastSeen = false,
  children,
}: {
  status: ItemStatus;
  sentence: string;
  asLastSeen?: boolean;
  children?: ReactNode;
}) {
  const accent = !(status === 'quiet' || status === 'parked' || status === 'acknowledged') && !asLastSeen;
  return (
    <section className={`dev-state${accent ? ` dev-state--${statusTone(status)}` : ''}`}>
      <p className="dev-state__sentence">
        <StatusGlyph status={status} asLastSeen={asLastSeen} />
        <span>{sentence}</span>
      </p>
      {children}
    </section>
  );
}

export function StateLine({
  icon,
  children,
  action,
}: {
  icon: DevIconName;
  children: ReactNode;
  action?: { label: string; onClick: () => void } | undefined;
}) {
  return (
    <div className="dev-state__line">
      <DevIcon name={icon} size={14} />
      <span className="dev-state__text">{children}</span>
      {action ? (
        <button type="button" className="button button--plain" onClick={action.onClick}>
          {action.label}
        </button>
      ) : null}
    </div>
  );
}

export function DetailSection({
  title,
  count,
  accessory,
  children,
  bare = false,
}: {
  title: string;
  count?: number | undefined;
  accessory?: ReactNode;
  children: ReactNode;
  bare?: boolean;
}) {
  const id = useId();
  return (
    <section className="dev-section" aria-labelledby={id}>
      <div className="dev-section__head">
        <h2 className="t-section-header" id={id}>
          {count === undefined ? title : devCopy.detail.count(title, count)}
        </h2>
        {accessory}
      </div>
      <div className={bare ? 'dev-section__bare' : 'dev-card'}>{children}</div>
    </section>
  );
}

export function InfoRows({ rows }: { rows: { label: string; value: string; mono?: boolean }[] }) {
  return (
    <dl className="dev-infos">
      {rows.map((row) => (
        <div key={row.label} className="dev-infos__row">
          <dt>{row.label}</dt>
          <dd className={row.mono ? 't-mono' : undefined}>{row.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Caption({ icon, children }: { icon: DevIconName; children: ReactNode }) {
  return (
    <p className="dev-caption">
      <DevIcon name={icon} size={13} />
      <span>{children}</span>
    </p>
  );
}

/** Someone else's words: plain text behind a quote bar, never markdown nor live links. */
export function QuotedText({ text }: { text: string }) {
  return <blockquote className="dev-quote">{text}</blockquote>;
}

const CHANGE_ICON: Record<ChangeLine['kind'], DevIconName> = {
  comment: 'comment',
  vote: 'vote',
  status: 'arrow',
  check: 'seal',
  ciGreen: 'seal',
  conflict: 'merge',
  other: 'dot',
};

export function ChangeRows({
  lines,
  action,
}: {
  lines: ChangeLine[];
  /** A button under a row (the line, its index in `lines`), or nothing. */
  action?: (line: ChangeLine, index: number) => ReactNode;
}) {
  return (
    <ul className="dev-rows">
      {lines.map((line, index) => (
        <li key={index} className="dev-change">
          <span className="dev-change__icon">
            <DevIcon name={CHANGE_ICON[line.kind]} size={15} />
          </span>
          <div className="dev-change__body">
            <p className="dev-change__headline">
              <span className={line.kind === 'comment' ? 'is-strong' : undefined}>{line.headline}</span>
              {line.bot ? <span className="t-secondary"> {devCopy.change.bot}</span> : null}
            </p>
            {line.file ? <p className="dev-change__file t-mono">{line.file}</p> : null}
            {line.detail ? <p className="dev-change__detail t-mono">{line.detail}</p> : null}
            {line.quote ? <QuotedText text={line.quote} /> : null}
            {action?.(line, index)}
          </div>
        </li>
      ))}
    </ul>
  );
}

export function DetailSkeleton() {
  return (
    <div className="dev-detail" aria-busy="true">
      <ul className="list-section__rows">
        {[0, 1, 2, 3].map((seed) => (
          <SkeletonRow key={seed} seed={seed} />
        ))}
      </ul>
    </div>
  );
}

export function IndeterminateBar() {
  return (
    <span className="dev-progress" aria-hidden="true">
      <span className="dev-progress__segment" />
    </span>
  );
}

// --- Menu -----------------------------------------------------------------------------------

export type MenuEntry =
  | {
      label: string;
      onSelect: () => void;
      disabled?: boolean;
      destructive?: boolean;
      hint?: string;
      /** A choice: drawn with its check mark, read as checked or not. */
      checked?: boolean;
    }
  | 'separator';

/** "Plus": a button and its menu, keyboard driven (↑ ↓, Entrée, Échap). */
export function Menu({
  label,
  entries,
  icon = 'more',
  value,
  iconOnly = false,
}: {
  label: string;
  entries: MenuEntry[];
  icon?: DevIconName;
  /** A word after the label ("filtres actifs"). */
  value?: string | undefined;
  iconOnly?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const id = useId();

  useEffect(() => {
    if (!open) return;
    list.current?.querySelector<HTMLButtonElement>('[role^="menuitem"]:not(:disabled)')?.focus();
    const close = (event: MouseEvent) => {
      if (!list.current?.contains(event.target as Node) && !button.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [open]);

  const onKey = (event: ReactKeyboardEvent<HTMLUListElement>) => {
    const items = Array.from(list.current?.querySelectorAll<HTMLButtonElement>('[role^="menuitem"]:not(:disabled)') ?? []);
    const index = items.indexOf(document.activeElement as HTMLButtonElement);
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const next = (index + (event.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length;
      items[next]?.focus();
    } else if (event.key === 'Escape' || event.key === 'Tab') {
      event.preventDefault();
      event.stopPropagation();
      setOpen(false);
      button.current?.focus();
    }
    // The list's own keys never reach the Dev shortcuts.
    event.stopPropagation();
  };

  return (
    <div className="dev-menu">
      <button
        ref={button}
        type="button"
        className={iconOnly ? 'button button--icon' : `button${value ? ' is-active' : ''}`}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        aria-label={value ? `${label}, ${value}` : iconOnly ? label : undefined}
        title={iconOnly ? label : undefined}
        onClick={() => setOpen((shown) => !shown)}
      >
        <DevIcon name={icon} size={16} />
        {iconOnly ? null : <span>{label}</span>}
        {value ? <span className="dev-menu__dot" aria-hidden="true" /> : null}
      </button>
      {open ? (
        <ul ref={list} id={id} className="dev-menu__list" role="menu" aria-label={label} onKeyDown={onKey}>
          {entries.map((entry, index) =>
            entry === 'separator' ? (
              <li key={`sep-${index}`} role="separator" className="dev-menu__separator" />
            ) : (
              <li key={entry.label} role="none">
                <button
                  type="button"
                  role={entry.checked === undefined ? 'menuitem' : 'menuitemcheckbox'}
                  aria-checked={entry.checked}
                  className={`dev-menu__item${entry.destructive ? ' is-destructive' : ''}`}
                  disabled={entry.disabled}
                  onClick={() => {
                    setOpen(false);
                    button.current?.focus();
                    entry.onSelect();
                  }}
                >
                  {entry.checked !== undefined ? (
                    <span className="dev-menu__check" aria-hidden="true">
                      {entry.checked ? <DevIcon name="passed" size={12} /> : null}
                    </span>
                  ) : null}
                  <span className="dev-menu__label">{entry.label}</span>
                  {entry.hint ? <kbd className="dev-menu__hint">{entry.hint}</kbd> : null}
                </button>
              </li>
            ),
          )}
        </ul>
      ) : null}
    </div>
  );
}

/** Drops leading and doubled separators, and the one at the end. */
export function tidy(entries: MenuEntry[]): MenuEntry[] {
  const out: MenuEntry[] = [];
  for (const entry of entries) {
    if (entry === 'separator' && (out.length === 0 || out[out.length - 1] === 'separator')) continue;
    out.push(entry);
  }
  if (out[out.length - 1] === 'separator') out.pop();
  return out;
}

export interface BarButton {
  label: string;
  onClick: () => void;
  disabled?: boolean;
  title?: string;
  prominent?: boolean;
}

/** A detail's action bar (the Mac toolbar): its title, the primary action, then "Plus". */
export function ActionBar({ title, primary, entries }: { title: string; primary?: BarButton | null; entries: MenuEntry[] }) {
  return (
    <div className="dev-bar" role="toolbar" aria-label={devCopy.detail.actions}>
      <span className="dev-bar__title t-mono">{title}</span>
      <span className="dev-bar__actions">
        {primary ? (
          <button
            type="button"
            className={`button${primary.prominent ? ' button--primary' : ''}`}
            onClick={primary.onClick}
            disabled={primary.disabled}
            title={primary.title}
          >
            {primary.label}
          </button>
        ) : null}
        {entries.length > 0 ? <Menu label={devCopy.more} entries={tidy(entries)} /> : null}
      </span>
    </div>
  );
}

// --- Modal dialogs ----------------------------------------------------------------------------

/**
 * A modal sheet or dialog: focus moves in and is trapped, Échap cancels, focus returns where it
 * was on close.
 */
export function Modal({
  title,
  onCancel,
  children,
  footer,
  role = 'dialog',
  wide = false,
}: {
  title: string;
  onCancel: () => void;
  children?: ReactNode;
  footer: ReactNode;
  role?: 'dialog' | 'alertdialog';
  wide?: boolean;
}) {
  const panel = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const cancel = useRef(onCancel);
  cancel.current = onCancel;

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const first =
      panel.current?.querySelector<HTMLElement>('[data-autofocus]') ??
      panel.current?.querySelector<HTMLElement>('input, textarea, select, button:not([data-dismiss])');
    (first ?? panel.current)?.focus();
    return () => previous?.focus?.();
  }, []);

  const onKey = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    event.stopPropagation();
    if (event.key === 'Escape') {
      event.preventDefault();
      cancel.current();
      return;
    }
    if (event.key !== 'Tab' || !panel.current) return;
    const focusable = Array.from(
      panel.current.querySelectorAll<HTMLElement>('button:not(:disabled), input, textarea, select, a[href], [tabindex="0"]'),
    );
    if (focusable.length === 0) return;
    const first = focusable[0]!;
    const last = focusable[focusable.length - 1]!;
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };

  return (
    <div className="dev-modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onCancel()}>
      <div
        ref={panel}
        className={`dev-modal${wide ? ' dev-modal--wide' : ''}`}
        role={role}
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        onKeyDown={onKey}
      >
        <h2 className="dev-modal__title t-headline" id={titleId}>
          {title}
        </h2>
        {children ? <div className="dev-modal__body">{children}</div> : null}
        <div className="dev-modal__footer">{footer}</div>
      </div>
    </div>
  );
}

export function ConfirmDialog({
  title,
  message,
  button,
  destructive = false,
  cancelLabel = commonCopy.cancel,
  onConfirm,
  onCancel,
}: {
  title: string;
  message?: string;
  button: string;
  destructive?: boolean;
  cancelLabel?: string;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <Modal
      title={title}
      onCancel={onCancel}
      role="alertdialog"
      footer={
        <>
          <button type="button" className="button" onClick={onCancel} data-dismiss>
            {cancelLabel}
          </button>
          <button
            type="button"
            className={`button ${destructive ? 'button--destructive' : 'button--primary'}`}
            onClick={onConfirm}
            data-autofocus
          >
            {button}
          </button>
        </>
      }
    >
      {message ? <p className="t-secondary">{message}</p> : null}
    </Modal>
  );
}
