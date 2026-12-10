/**
 * The links of the chat go through the link check (`linkCheck.ts`): clean ones open at once,
 * `hub://` ones open their screen here, the others ask first, naming the site they really
 * lead to (apple/DESIGN.md §7.13).
 */

import { useCallback, useId, useMemo, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router';
import { readOf, type ChatMessage } from '../../api/chat';
import { BASE_PATH, DEEP_LINKS, webPathOf } from '../../app/links';
import { Dialog } from '../../design/Dialog';
import type { LinkGuard } from '../handoffs/Markdown';
import { chatCopy } from './copy';
import { checkLink, normalized, userHosts, type LinkVerdict } from './linkCheck';

function href(url: string): string | null {
  const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(url.trim())?.[1]?.toLowerCase();
  if (scheme === 'hub') {
    // Pairing never starts from a chat: the link stays text.
    if (checkLink(url, { read: 'none' }).action === 'block') return null;
    const path = webPathOf(url);
    return path === null ? null : `${BASE_PATH}${path}`;
  }
  if (scheme === 'mailto' || scheme === 'tel') return url;
  if (scheme !== 'http' && scheme !== 'https') return null;
  try {
    return new URL(url).href;
  } catch {
    return null;
  }
}

/** `hub://fill`: not a screen, the fill dialog over the chat. */
const FILL_PATH = `/${DEEP_LINKS.fill}`;

export function useChatLinks(
  messages: ChatMessage[],
  { onFill }: { onFill?: () => void } = {},
): { guardFor: (message: ChatMessage) => LinkGuard; dialog: ReactNode } {
  const navigate = useNavigate();
  const [opened, setOpened] = useState<ReadonlySet<string>>(new Set());
  const [asking, setAsking] = useState<{ url: string; verdict: LinkVerdict } | null>(null);

  const known = useMemo(() => {
    const hosts = new Set(opened);
    for (const message of messages) {
      if (message.role !== 'user') continue;
      for (const host of userHosts(`${message.text} ${message.transcript ?? ''}`)) hosts.add(host);
    }
    return hosts;
  }, [messages, opened]);

  const remember = useCallback((host: string | null) => {
    if (host) setOpened((current) => new Set(current).add(normalized(host)));
  }, []);

  const guardFor = useCallback(
    (message: ChatMessage): LinkGuard => ({
      href,
      click: (url, text, event) => {
        const verdict = checkLink(url, { text, read: readOf(message), known });
        switch (verdict.action) {
          case 'open':
            remember(verdict.host);
            return;
          case 'app': {
            event.preventDefault();
            const path = webPathOf(url);
            if (path === FILL_PATH && onFill) onFill();
            else if (path) navigate(path);
            return;
          }
          case 'ask':
            event.preventDefault();
            setAsking({ url, verdict });
            return;
          case 'block':
            event.preventDefault();
        }
      },
    }),
    [known, navigate, onFill, remember],
  );

  const dialog = asking ? (
    <LinkWarning
      verdict={asking.verdict}
      onOpen={() => {
        const inApp = asking.url.trim().toLowerCase().startsWith('hub:') ? webPathOf(asking.url) : null;
        const target = href(asking.url);
        if (inApp === FILL_PATH && onFill) onFill();
        else if (inApp) navigate(inApp);
        else if (target) window.open(target, '_blank', 'noopener,noreferrer');
        remember(asking.verdict.host);
        setAsking(null);
      }}
      onCancel={() => setAsking(null)}
    />
  ) : null;

  return { guardFor, dialog };
}

/** The small warning before a link that may be phishing: the real site, big, and why. */
export function LinkWarning({ verdict, onOpen, onCancel }: { verdict: LinkVerdict; onOpen: () => void; onCancel: () => void }) {
  const bodyId = useId();
  return (
    <Dialog
      title={verdict.host ? chatCopy.link.leads : chatCopy.link.elsewhere}
      onClose={onCancel}
      size="alert"
      role="alertdialog"
      describedBy={bodyId}
      footer={
        <>
          <button type="button" className="button button--primary" onClick={onCancel} data-autofocus>
            {chatCopy.link.cancel}
          </button>
          <button type="button" className="button" onClick={onOpen}>
            {chatCopy.link.open}
          </button>
        </>
      }
    >
      <div id={bodyId} className="link-warning">
        {verdict.host ? <p className="link-warning__host">{verdict.host}</p> : null}
        <ul className="link-warning__reasons t-secondary">
          {verdict.reasons.map((reason) => (
            <li key={reason}>{chatCopy.link.reasons[reason]}</li>
          ))}
        </ul>
        <p className="link-warning__check">{chatCopy.link.check}</p>
      </div>
    </Dialog>
  );
}
