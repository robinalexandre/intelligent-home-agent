/** A goal's progress ring: its fill is the share reached, its colour the status. */

import type { GoalStatus } from '../../api/goals';

export function GoalRing({
  fraction,
  status,
  size = 56,
  stroke = 6,
  label,
}: {
  /** 0 to 1. */
  fraction: number;
  status: GoalStatus;
  size?: number;
  stroke?: number;
  label?: string;
}) {
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const centre = size / 2;
  return (
    <svg
      className={`goal-ring goal-ring--${status}`}
      width={size}
      height={size}
      viewBox={`0 0 ${size} ${size}`}
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      data-fraction={fraction.toFixed(3)}
    >
      <circle className="goal-ring__track" cx={centre} cy={centre} r={radius} strokeWidth={stroke} fill="none" />
      <circle
        className="goal-ring__fill"
        cx={centre}
        cy={centre}
        r={radius}
        strokeWidth={stroke}
        fill="none"
        strokeLinecap="round"
        strokeDasharray={circumference}
        strokeDashoffset={circumference * (1 - fraction)}
        transform={`rotate(-90 ${centre} ${centre})`}
      />
    </svg>
  );
}
