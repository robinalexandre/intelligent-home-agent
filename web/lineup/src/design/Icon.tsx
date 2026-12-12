/**
 * The app's symbols: simple line icons drawn to stand in for the SF Symbols the native app
 * uses (DESIGN §12.3), on a 24 × 24 grid, stroked with `currentColor`. Add a symbol here
 * rather than importing an icon library.
 */

import type { CSSProperties, ReactElement, SVGProps } from 'react';

const FILLED = new Set<string>(['attention', 'waiting', 'ready', 'dot']);

const PATHS = {
  today: (
    <>
      <path d="M3 13h5l1.5 3h5L16 13h5" />
      <path d="M5.5 5h13L21 13v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-5z" />
    </>
  ),
  search: (
    <>
      <circle cx="11" cy="11" r="6.5" />
      <path d="m16 16 4.5 4.5" />
    </>
  ),
  settings: (
    <>
      <circle cx="12" cy="12" r="3" />
      <path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1" />
    </>
  ),
  refresh: (
    <>
      <path d="M20 11a8 8 0 0 0-14.3-4.9L4 8" />
      <path d="M4 4v4h4" />
      <path d="M4 13a8 8 0 0 0 14.3 4.9L20 16" />
      <path d="M20 20v-4h-4" />
    </>
  ),
  sidebar: (
    <>
      <rect x="3" y="4.5" width="18" height="15" rx="2.5" />
      <path d="M9 4.5v15" />
    </>
  ),
  back: <path d="m15 5-7 7 7 7" />,
  chevronRight: <path d="m9 5 7 7-7 7" />,
  chevronDown: <path d="m5 9 7 7 7-7" />,
  pullRequests: (
    <>
      <circle cx="6" cy="5.5" r="2.5" />
      <circle cx="6" cy="18.5" r="2.5" />
      <circle cx="18" cy="18.5" r="2.5" />
      <path d="M6 8v8M18 16V9a3 3 0 0 0-3-3h-4" />
      <path d="m13 3.5-2.5 2.5L13 8.5" />
    </>
  ),
  reviews: (
    <>
      <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z" />
      <circle cx="12" cy="12" r="3" />
    </>
  ),
  pipelines: <path d="M13.5 2.5 5 13.5h6.5l-1 8 8.5-11h-6.5z" />,
  issues: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <circle cx="12" cy="12" r="2" />
    </>
  ),
  reminders: (
    <>
      <path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z" />
      <path d="M10 20.5a2 2 0 0 0 4 0" />
    </>
  ),
  handoffs: (
    <>
      <path d="M4 8h15M15 4l4 4-4 4" />
      <path d="M20 16H5M9 12l-4 4 4 4" />
    </>
  ),
  // Rappels and Handoffs actions
  check: <path d="m5 12.5 4.5 4.5L19 7.5" />,
  // envelope.open: « Marquer comme lu »
  envelopeOpen: (
    <>
      <path d="M3.5 10 12 4l8.5 6v9a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 19z" />
      <path d="m3.5 10 8.5 6 8.5-6" />
    </>
  ),
  plus: <path d="M12 5v14M5 12h14" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  trash: (
    <>
      <path d="M4.5 6.5h15M9.5 6.5V4.5h5v2" />
      <path d="M6.5 6.5 7.5 20h9l1-13.5M10 10.5v6M14 10.5v6" />
    </>
  ),
  pencil: (
    <>
      <path d="M15.5 4.5 19.5 8.5 8.5 19.5H4.5v-4z" />
      <path d="m13 7 4 4" />
    </>
  ),
  snooze: (
    <>
      <circle cx="12" cy="13" r="7.5" />
      <path d="M12 9.5V13l2.5 2M4.5 4.5 7 2.5M19.5 4.5 17 2.5" />
    </>
  ),
  restore: (
    <>
      <path d="M9 14 4.5 9.5 9 5" />
      <path d="M4.5 9.5h10a5 5 0 0 1 0 10H11" />
    </>
  ),
  stop: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <rect x="9" y="9" width="6" height="6" rx="1" />
    </>
  ),
  more: (
    <>
      <circle cx="6" cy="12" r="0.9" />
      <circle cx="12" cy="12" r="0.9" />
      <circle cx="18" cy="12" r="0.9" />
    </>
  ),
  paperplane: (
    <>
      <path d="M21 3.5 3.5 10.5l7 3 3 7z" />
      <path d="m10.5 13.5 4.5-4.5" />
    </>
  ),
  reply: (
    <>
      <path d="M9.5 6 4.5 11l5 5" />
      <path d="M4.5 11h9a6 6 0 0 1 6 6v1.5" />
    </>
  ),
  folder: <path d="M3.5 6.5a1 1 0 0 1 1-1h5l2 2.5h8a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1z" />,
  laptop: (
    <>
      <rect x="5" y="5.5" width="14" height="10" rx="1.2" />
      <path d="M2.5 18.5h19" />
    </>
  ),
  branch: (
    <>
      <circle cx="7" cy="5.5" r="2" />
      <circle cx="7" cy="18.5" r="2" />
      <circle cx="17" cy="8" r="2" />
      <path d="M7 7.5v9M17 10c0 4-6 3-9.5 7" />
    </>
  ),
  tag: (
    <>
      <path d="M3.5 12V4.5a1 1 0 0 1 1-1H12l8.5 8.5-8.5 8.5z" />
      <circle cx="8" cy="8" r="1.3" />
    </>
  ),
  tray: <path d="M3.5 13.5h5l1.5 2.5h4l1.5-2.5h5M5.5 5.5h13l2 8v5a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1v-5z" />,
  calendar: (
    <>
      <rect x="3.5" y="5" width="17" height="15" rx="2" />
      <path d="M3.5 9.5h17M8 3v4M16 3v4" />
    </>
  ),
  repeat: (
    <>
      <path d="M4.5 11V9a3 3 0 0 1 3-3h12M16.5 3l3 3-3 3" />
      <path d="M19.5 13v2a3 3 0 0 1-3 3h-12M7.5 21l-3-3 3-3" />
    </>
  ),
  lock: (
    <>
      <rect x="5" y="10.5" width="14" height="10" rx="2" />
      <path d="M8 10.5V7.5a4 4 0 0 1 8 0v3" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 11v5.5M12 7.8v.2" />
    </>
  ),
  terminal: (
    <>
      <rect x="3" y="4.5" width="18" height="15" rx="2" />
      <path d="m7 9.5 3 2.5-3 2.5M12.5 15h4.5" />
    </>
  ),
  report: (
    <>
      <rect x="3.5" y="4.5" width="17" height="12" rx="1.5" />
      <path d="M9 20h6M12 16.5V20" />
    </>
  ),
  copy: (
    <>
      <rect x="8.5" y="8.5" width="11" height="11" rx="2" />
      <path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5" />
    </>
  ),
  seal: (
    <>
      <path d="M12 3.5 14.2 5l2.6-.2.9 2.5 2.2 1.4-.8 2.5.8 2.5-2.2 1.4-.9 2.5-2.6-.2L12 18.5 9.8 17l-2.6.2-.9-2.5L4.1 13.3l.8-2.5-.8-2.5 2.2-1.4.9-2.5 2.6.2z" />
      <path d="m9 11 2 2 4-4" />
    </>
  ),
  sessions: (
    <>
      <path d="M4 5.5h16a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-9l-5 4v-4H4a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1z" />
      <path d="M7.5 10h9M7.5 13h6" />
    </>
  ),
  sport: (
    <>
      <path d="M6.5 7v10M17.5 7v10M3.5 9.5v5M20.5 9.5v5M6.5 12h11" />
    </>
  ),
  goals: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <circle cx="12" cy="12" r="4.5" />
      <path d="M12 12h.01" />
    </>
  ),
  projects: (
    <>
      <path d="M5.5 21V4M5.5 4.5h12l-2.5 4 2.5 4h-12" />
    </>
  ),
  meals: (
    <>
      <path d="M7 3v8M4.5 3v5a2.5 2.5 0 0 0 5 0V3M7 11v10" />
      <path d="M17 21V3c-2.2 1-3.5 3.5-3.5 7v3H17" />
    </>
  ),
  recipes: (
    <>
      <path d="M3 12h13a0 0 0 0 1 0 0 6 6 0 0 1-6 6h-1a6 6 0 0 1-6-6z" />
      <path d="M16 13.5h5" />
      <path d="M8 5c0 1.5 1 1.5 1 3M12 5c0 1.5 1 1.5 1 3" />
    </>
  ),
  guides: (
    <>
      <rect x="5" y="4" width="14" height="17" rx="2" />
      <path d="M9 3h6v2.5H9zM8.5 10h1M11.5 10h4M8.5 14h1M11.5 14h4M8.5 18h1M11.5 18h4" />
    </>
  ),
  tasks: (
    <>
      <path d="M12 3.5 13.8 9 19.5 11 13.8 13 12 18.5 10.2 13 4.5 11 10.2 9z" />
      <path d="M19 16.5v4M17 18.5h4" />
    </>
  ),
  knowledge: (
    <>
      <circle cx="6" cy="17" r="2.5" />
      <circle cx="18" cy="17" r="2.5" />
      <circle cx="12" cy="6" r="2.5" />
      <path d="m7.3 14.8 3.4-6.6M16.7 14.8l-3.4-6.6M8.5 17h7" strokeDasharray="1.5 2" />
    </>
  ),
  timers: (
    <>
      <circle cx="12" cy="13.5" r="7.5" />
      <path d="M12 13.5V9.5M10 2.5h4" />
    </>
  ),
  camera: (
    <>
      <path d="M4 7.5h3.5L9 5h6l1.5 2.5H20a1 1 0 0 1 1 1V18a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8.5a1 1 0 0 1 1-1z" />
      <circle cx="12" cy="13" r="3.5" />
    </>
  ),
  offline: (
    <>
      <path d="M2.5 9a14 14 0 0 1 5.2-3M21.5 9a14 14 0 0 0-8.9-3.5M5.5 12.5a9 9 0 0 1 3.3-2.2M18.5 12.5a9 9 0 0 0-3-2M9 16a4.5 4.5 0 0 1 6 0" />
      <circle cx="12" cy="19.5" r="0.6" />
      <path d="m3 3 18 18" />
    </>
  ),
  warning: (
    <>
      <path d="M12 3.5 21.5 20h-19z" />
      <path d="M12 10v4.5M12 17.2v.3" />
    </>
  ),
  signOut: (
    <>
      <path d="M14 4.5H6a1 1 0 0 0-1 1v13a1 1 0 0 0 1 1h8" />
      <path d="M10 12h10.5M17 8.5l3.5 3.5-3.5 3.5" />
    </>
  ),
  command: (
    <>
      <path d="M9 9h6v6H9z" />
      <path d="M9 9H6.5A2.5 2.5 0 1 1 9 6.5zM15 9V6.5A2.5 2.5 0 1 1 17.5 9zM15 15h2.5a2.5 2.5 0 1 1-2.5 2.5zM9 15v2.5A2.5 2.5 0 1 1 6.5 15z" />
    </>
  ),
  // Perso: Sport, runner, recipes, meals, timers
  play: <path d="M7.5 4.5v15l12-7.5z" />,
  pause: <path d="M8 5v14M16 5v14" />,
  previous: <path d="M6 5v14M19 5 9 12l10 7z" />,
  next: <path d="M18 5v14M5 5l10 7-10 7z" />,
  list: <path d="M8.5 6.5h11M8.5 12h11M8.5 17.5h11M4.5 6.5h.5M4.5 12h.5M4.5 17.5h.5" />,
  speaker: (
    <>
      <path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" />
      <path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11" />
    </>
  ),
  speakerOff: (
    <>
      <path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" />
      <path d="m16 9.5 5 5M21 9.5l-5 5" />
    </>
  ),
  dumbbell: <path d="M3 10v4M6 7.5v9M18 7.5v9M21 10v4M6 12h12" />,
  timer: (
    <>
      <circle cx="12" cy="13.5" r="7.5" />
      <path d="M12 13.5 15 10.5M10 2.5h4M12 2.5V6" />
    </>
  ),
  history: (
    <>
      <path d="M3.5 19.5h17" />
      <path d="m4.5 15.5 5-5 3.5 3.5 6.5-7" />
      <path d="M15.5 7h4v4" />
    </>
  ),
  minus: <path d="M5 12h14" />,
  arrowUp: <path d="M12 19.5v-15M6 10.5l6-6 6 6" />,
  arrowDown: <path d="M12 4.5v15M6 13.5l6 6 6-6" />,
  photo: (
    <>
      <rect x="3.5" y="5" width="17" height="14" rx="2" />
      <circle cx="9" cy="10" r="1.6" />
      <path d="m4 17 5-4.5 3.5 3 3-2.5 4.5 4" />
    </>
  ),
  cup: (
    <>
      <path d="M4.5 9.5h12v4a5 5 0 0 1-5 5h-2a5 5 0 0 1-5-5z" />
      <path d="M16.5 11h1.5a2.2 2.2 0 0 1 0 4.4h-1.8M3.5 21h15M9 3.5c0 1.5 1 1.5 1 3M13 3.5c0 1.5 1 1.5 1 3" />
    </>
  ),
  carrot: (
    <>
      <path d="M14.5 9.5 4 20c4.5-.5 9.5-3 11.5-6.5a3 3 0 0 0-1-4z" />
      <path d="M15 9c1-2.5 3-4 5.5-4M15 9c2.5-1 4.5-.5 5.5 1M15 9c-.5-2.5 0-4.5 1.5-5.5" />
    </>
  ),
  wine: (
    <>
      <path d="M7.5 3.5h9l-.5 5a4 4 0 0 1-8 0z" />
      <path d="M12 12.5v8M8.5 20.5h7" />
    </>
  ),
  moon: <path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z" />,
  portrait: (
    <>
      <circle cx="12" cy="8.5" r="4" />
      <path d="M4.5 20.5a7.5 7.5 0 0 1 15 0" />
    </>
  ),
  places: (
    <>
      <path d="M12 16.5s-5-4.4-5-8.3a5 5 0 0 1 10 0c0 3.9-5 8.3-5 8.3z" />
      <circle cx="12" cy="8.2" r="1.8" />
      <path d="M7.5 15c-2.4.5-4 1.4-4 2.5 0 1.7 3.8 3 8.5 3s8.5-1.3 8.5-3c0-1.1-1.6-2-4-2.5" />
    </>
  ),
  pin: (
    <>
      <path d="M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11z" />
      <circle cx="12" cy="10" r="2.5" />
    </>
  ),
  house: (
    <>
      <path d="M3.5 11.5 12 4.5l8.5 7" />
      <path d="M6 9.5v10h12v-10M10 19.5v-5h4v5" />
    </>
  ),
  wind: <path d="M3.5 9h11a2.5 2.5 0 1 0-2.5-2.5M3.5 13h15a2.5 2.5 0 1 1-2.5 2.5M3.5 17h7" />,
  sparkles: (
    <>
      <path d="M10 3.5 11.6 8.4 16.5 10 11.6 11.6 10 16.5 8.4 11.6 3.5 10 8.4 8.4z" />
      <path d="M18 14.5 18.8 16.7 21 17.5 18.8 18.3 18 20.5 17.2 18.3 15 17.5 17.2 16.7z" />
    </>
  ),
  bell: (
    <>
      <path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z" />
      <path d="M10 20.5a2 2 0 0 0 4 0" />
    </>
  ),
  expand: <path d="M14.5 4.5h5v5M9.5 19.5h-5v-5M19.5 4.5l-6 6M4.5 19.5l6-6" />,
  grip: <path d="M9 6.5h.01M15 6.5h.01M9 12h.01M15 12h.01M9 17.5h.01M15 17.5h.01" strokeWidth="2.6" />,
  // Status glyphs (DESIGN §4.2)
  attention: (
    <>
      <circle cx="12" cy="12" r="9.5" />
      <path d="M12 7v6.5M12 16.5v.5" stroke="var(--glyph-mark, #fff)" strokeWidth="2.4" />
    </>
  ),
  waiting: (
    <>
      <circle cx="12" cy="12" r="9.5" />
      <path d="M12 7v5.5l3.5 2" stroke="var(--glyph-mark, #fff)" strokeWidth="2.2" fill="none" />
    </>
  ),
  running: (
    <>
      <path d="M19.5 10a8 8 0 0 0-14.6-2.5" />
      <path d="M4.5 4v4h4" />
      <path d="M4.5 14a8 8 0 0 0 14.6 2.5" />
      <path d="M19.5 20v-4h-4" />
    </>
  ),
  ready: (
    <>
      <circle cx="12" cy="12" r="9.5" />
      <path d="m7.5 12.5 3 3 6-6.5" stroke="var(--glyph-mark, #fff)" strokeWidth="2.4" fill="none" />
    </>
  ),
  quiet: <circle cx="12" cy="12" r="8.5" />,
  acknowledged: (
    <>
      <path d="M6 16V11a6 6 0 0 1 10.2-4.3M18 11v5l1.5 2H8" />
      <path d="M10 20.5a2 2 0 0 0 4 0M3.5 3.5l17 17" />
    </>
  ),
  parked: <path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z" />,
  dot: <circle cx="12" cy="12" r="12" />,
  chat: <path d="M4.5 6.5a2 2 0 0 1 2-2h11a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H10l-4.5 3.5v-3.5h0a1 1 0 0 1-1-1z" />,
  paperclip: <path d="M19.5 11.5 12 19a4.6 4.6 0 0 1-6.5-6.5l8-8a3 3 0 0 1 4.3 4.3l-8 8a1.5 1.5 0 0 1-2.1-2.1l7.3-7.3" />,
  mic: (
    <>
      <rect x="9" y="3.5" width="6" height="11" rx="3" />
      <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5" />
    </>
  ),
} satisfies Record<string, ReactElement>;

export type IconName = keyof typeof PATHS;

export interface IconProps extends Omit<SVGProps<SVGSVGElement>, 'name'> {
  name: IconName;
  size?: number;
  /** Draw a filled glyph as its outline ("as last seen", DESIGN §4.2). */
  outline?: boolean;
  label?: string;
}

export function Icon({ name, size = 16, outline = false, label, className, style, ...rest }: IconProps) {
  const filled = FILLED.has(name) && !outline;
  const markStyle = outline ? ({ '--glyph-mark': 'currentColor' } as CSSProperties) : undefined;
  return (
    <svg
      style={markStyle || style ? { ...markStyle, ...style } : undefined}
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill={filled ? 'currentColor' : 'none'}
      stroke={filled ? 'none' : 'currentColor'}
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={['icon', className].filter(Boolean).join(' ')}
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      focusable="false"
      {...rest}
    >
      {PATHS[name]}
    </svg>
  );
}
