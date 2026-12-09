import type { PricePoint } from '../../api/watches';
import { sparkPath } from './watchesModel';

/** A price's line over time, drawn in a small inline SVG; its words are in `label`. */
export function Sparkline({
  points,
  label,
  width = 120,
  height = 32,
  className = '',
}: {
  points: PricePoint[];
  label: string;
  width?: number;
  height?: number;
  className?: string;
}) {
  const drawn = sparkPath(points, width, height);
  if (!drawn) return null;
  return (
    <svg
      className={`sparkline ${className}`.trim()}
      viewBox={`0 0 ${width} ${height}`}
      width={width}
      height={height}
      role="img"
      aria-label={label}
      data-testid="sparkline"
      preserveAspectRatio="none"
    >
      <path d={drawn.path} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
      <circle cx={drawn.last[0]} cy={drawn.last[1]} r="2.6" fill="currentColor" />
    </svg>
  );
}
