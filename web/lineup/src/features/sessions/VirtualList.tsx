/**
 * A scrolling list that mounts only the rows near the viewport, for transcripts of tens of
 * thousands of messages. Rows have their own heights: each is estimated until it is drawn,
 * then measured. Two things keep the reading still while heights change and pages arrive
 * above: the first visible row is the anchor, and after each layout the scroll offset is
 * corrected so that row stays where it was. A jump (`scrollToKey`) is re-applied while the
 * rows around its target get measured, until the reader scrolls.
 */

import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';

export type RowKey = string | number;

export interface VirtualListHandle {
  scrollToKey: (key: RowKey, align?: 'start' | 'center') => void;
  /** Smooth to the last row, then holds the end while the rows around it get measured. */
  scrollToEnd: () => void;
  /** The key of the first row in view. */
  topKey: () => RowKey | null;
}

interface Props {
  keys: readonly RowKey[];
  estimate: (index: number) => number;
  render: (index: number) => ReactNode;
  /** Pixels drawn beyond each edge of the viewport. */
  overscan?: number;
  /** The first row in view changed (by scrolling or by a jump). */
  onTopChange?: (key: RowKey | null) => void;
  /** Whether the view shows the end of the list; told again when that changes. */
  onAtEndChange?: (atEnd: boolean) => void;
  className?: string;
  label?: string;
  /** Space kept above a row a jump lands on. */
  jumpMargin?: number;
}

/** jsdom draws nothing: a viewport of this height stands in, so tests see the first rows. */
const FALLBACK_VIEWPORT = 800;

function firstAtOrAfter(offsets: Float64Array, value: number): number {
  let low = 0;
  let high = offsets.length - 1;
  while (low < high) {
    const mid = (low + high) >> 1;
    if (offsets[mid + 1]! <= value) low = mid + 1;
    else high = mid;
  }
  return low;
}

export const VirtualList = forwardRef<VirtualListHandle, Props>(function VirtualList(
  { keys, estimate, render, overscan = 600, onTopChange, onAtEndChange, className, label, jumpMargin = 12 },
  ref,
) {
  const container = useRef<HTMLDivElement>(null);
  const heights = useRef(new Map<RowKey, number>());
  const [measured, setMeasured] = useState(0);
  const [scrollTop, setScrollTop] = useState(0);
  const [viewport, setViewport] = useState(FALLBACK_VIEWPORT);
  const anchor = useRef<{ key: RowKey; delta: number } | null>(null);
  const pending = useRef<{ key: RowKey; align: 'start' | 'center' | 'end'; until: number } | null>(null);
  const lastTop = useRef<RowKey | null>(null);
  const atEnd = useRef<boolean | null>(null);
  const frame = useRef(0);

  const indexOf = useMemo(() => {
    const map = new Map<RowKey, number>();
    keys.forEach((key, index) => map.set(key, index));
    return map;
  }, [keys]);

  // offsets[i] is the top of row i; offsets[count] the total height.
  const offsets = useMemo(() => {
    const result = new Float64Array(keys.length + 1);
    for (let i = 0; i < keys.length; i += 1) {
      result[i + 1] = result[i]! + (heights.current.get(keys[i]!) ?? estimate(i));
    }
    return result;
    // `measured` changes when a row's height is known.
  }, [keys, estimate, measured]);

  const total = offsets[keys.length] ?? 0;

  const topIndexAt = useCallback(
    (top: number) => (keys.length === 0 ? -1 : Math.min(firstAtOrAfter(offsets, top + 1), keys.length - 1)),
    [keys.length, offsets],
  );

  // The anchor is the first numbered row in view (a message), not the header or a loading
  // edge: content arriving above those must push them away, not stay under them.
  const noteTop = useCallback(
    (top: number) => {
      const index = topIndexAt(top);
      const key = index >= 0 ? keys[index]! : null;
      let anchorIndex = index;
      while (anchorIndex >= 0 && anchorIndex < keys.length && typeof keys[anchorIndex] !== 'number' && anchorIndex < index + 4) {
        anchorIndex += 1;
      }
      if (anchorIndex < 0 || anchorIndex >= keys.length || typeof keys[anchorIndex] !== 'number') anchorIndex = index;
      anchor.current = anchorIndex < 0 ? null : { key: keys[anchorIndex]!, delta: offsets[anchorIndex]! - top };
      if (key !== lastTop.current) {
        lastTop.current = key;
        onTopChange?.(key);
      }
    },
    [keys, offsets, onTopChange, topIndexAt],
  );

  const onScroll = useCallback(() => {
    const element = container.current;
    if (!element) return;
    setScrollTop(element.scrollTop);
    noteTop(element.scrollTop);
  }, [noteTop]);

  const release = useCallback(() => {
    pending.current = null;
  }, []);

  /** Scrolls to `top`; where the browser draws no layout (jsdom) the intended offset stands. */
  const scrollTo = useCallback((element: HTMLDivElement, top: number) => {
    if (Math.abs(element.scrollTop - top) > 1) element.scrollTop = top;
    const actual = element.scrollTop;
    const shown = actual > 0 || top <= 0 || element.clientHeight > 0 ? actual : top;
    setScrollTop(shown);
    return shown;
  }, []);

  useLayoutEffect(() => {
    const element = container.current;
    if (!element) return;
    const update = () => setViewport(element.clientHeight > 0 ? element.clientHeight : FALLBACK_VIEWPORT);
    update();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  /**
   * Where the list should be scrolled to now: a pending jump's target, else the anchor row at
   * the place it had. The render draws the rows around it, so a page arriving above never
   * draws once at the old offset; the layout effect then scrolls there.
   */
  const intendedTop = (): { top: number; jump: boolean } | null => {
    const height = container.current?.clientHeight || viewport;
    const jump = pending.current;
    if (jump) {
      const index = indexOf.get(jump.key);
      if (index === undefined) return null;
      const rowTop = offsets[index]!;
      const rowHeight = offsets[index + 1]! - rowTop;
      const target =
        jump.align === 'end'
          ? total - height
          : jump.align === 'center'
            ? rowTop - Math.max(jumpMargin, (height - rowHeight) / 2)
            : rowTop - jumpMargin;
      return { top: Math.max(0, Math.min(target, total - height)), jump: true };
    }
    const kept = anchor.current;
    const index = kept ? indexOf.get(kept.key) : undefined;
    if (!kept || index === undefined) return null;
    return { top: Math.max(0, offsets[index]! - kept.delta), jump: false };
  };

  useLayoutEffect(() => {
    const element = container.current;
    if (!element) return;
    const intended = intendedTop();
    if (!intended) {
      noteTop(scrollTop);
    } else if (intended.jump) {
      noteTop(scrollTo(element, intended.top));
      const jump = pending.current;
      if (jump && Date.now() > jump.until) pending.current = null;
    } else if (Math.abs(scrollTop - intended.top) > 1) {
      scrollTo(element, intended.top);
    }
    if (onAtEndChange) {
      const now = total - element.scrollTop - (element.clientHeight || viewport) < 48;
      if (now !== atEnd.current) {
        atEnd.current = now;
        onAtEndChange(now);
      }
    }
  });

  useImperativeHandle(
    ref,
    () => ({
      scrollToKey: (key, align = 'start') => {
        pending.current = { key, align, until: Date.now() + 1500 };
        setMeasured((n) => n + 1);
      },
      scrollToEnd: () => {
        const element = container.current;
        if (!element || keys.length === 0) return;
        const last = keys[keys.length - 1]!;
        let settled = false;
        const timer = window.setTimeout(() => hold(), 1000);
        const hold = () => {
          if (settled) return;
          settled = true;
          window.clearTimeout(timer);
          element.removeEventListener('scrollend', hold);
          pending.current = { key: last, align: 'end', until: Date.now() + 1500 };
          setMeasured((n) => n + 1);
        };
        element.addEventListener('scrollend', hold);
        element.scrollTo({ top: element.scrollHeight, behavior: 'smooth' });
      },
      topKey: () => lastTop.current,
    }),
    [keys],
  );

  useEffect(() => () => cancelAnimationFrame(frame.current), []);

  const observer = useMemo(() => {
    if (typeof ResizeObserver === 'undefined') return null;
    return new ResizeObserver((entries) => {
      let changed = false;
      for (const entry of entries) {
        const element = entry.target as HTMLElement;
        const key = element.dataset.rowKey;
        if (key === undefined) continue;
        const rowKey: RowKey = element.dataset.rowNumeric === '1' ? Number(key) : key;
        const height = element.offsetHeight;
        if (height > 0 && heights.current.get(rowKey) !== height) {
          heights.current.set(rowKey, height);
          changed = true;
        }
      }
      if (changed) {
        cancelAnimationFrame(frame.current);
        frame.current = requestAnimationFrame(() => setMeasured((n) => n + 1));
      }
    });
  }, []);

  useEffect(() => () => observer?.disconnect(), [observer]);

  const measure = useCallback(
    (element: HTMLDivElement | null) => {
      if (!element || !observer) return;
      observer.observe(element);
    },
    [observer],
  );

  const viewTop = intendedTop()?.top ?? scrollTop;
  const start = keys.length === 0 ? 0 : firstAtOrAfter(offsets, Math.max(0, viewTop - overscan));
  const endTop = viewTop + viewport + overscan;
  let end = start;
  while (end < keys.length && offsets[end]! < endTop) end += 1;

  const rows: ReactNode[] = [];
  for (let index = start; index < end; index += 1) {
    const key = keys[index]!;
    rows.push(
      <div
        key={key}
        ref={measure}
        className="vlist__row"
        data-row-key={String(key)}
        data-row-numeric={typeof key === 'number' ? '1' : undefined}
        style={{ transform: `translateY(${offsets[index]}px)` }}
      >
        {render(index)}
      </div>,
    );
  }

  return (
    <div
      ref={container}
      className={['vlist', className].filter(Boolean).join(' ')}
      onScroll={onScroll}
      onWheel={release}
      onTouchStart={release}
      onKeyDown={release}
      onMouseDown={release}
      aria-label={label}
      role={label ? 'region' : undefined}
    >
      <div className="vlist__body" style={{ height: total }}>
        {rows}
      </div>
    </div>
  );
});
