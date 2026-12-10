import { Icon } from './Icon';

export interface JumpToBottomProps {
  /** Shown only while the reader is not at the newest message. */
  visible: boolean;
  /** Messages that arrived since the reader left the end. */
  unread: number;
  label: string;
  onClick: () => void;
  className?: string;
}

/** The round button that brings a scrolling conversation back to its newest message. */
export function JumpToBottom({ visible, unread, label, onClick, className }: JumpToBottomProps) {
  if (!visible) return null;
  return (
    <button type="button" className={['jump-to-bottom', className].filter(Boolean).join(' ')} onClick={onClick} aria-label={label} title={label}>
      <Icon name="arrowDown" size={18} />
      {unread > 0 ? (
        <span className="jump-to-bottom__badge" aria-hidden="true">
          {unread > 99 ? '99+' : unread}
        </span>
      ) : null}
    </button>
  );
}
