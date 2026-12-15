/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { cn } from "@plane/utils";

/** White glyphs on a coloured rounded square, as Jira draws work types. 16x16 viewBox. */
const GLYPHS: Record<string, React.ReactNode> = {
  epic: <path d="M9.2 2.5 4.5 9h3.1l-1 4.5L11.5 7H8.4l.8-4.5Z" fill="currentColor" />,
  story: <path d="M5 3.5h6v9l-3-2.2-3 2.2v-9Z" fill="currentColor" />,
  task: (
    <path
      d="m4.5 8.2 2.3 2.3 4.7-4.9"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  ),
  bug: <circle cx="8" cy="8" r="3.3" fill="currentColor" />,
  subtask: (
    <g fill="none" stroke="currentColor" strokeWidth="1.5">
      <rect x="3.6" y="3.6" width="5" height="5" rx="1" />
      <rect x="7.4" y="7.4" width="5" height="5" rx="1" fill="currentColor" />
    </g>
  ),
  change: (
    <g fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
      <path d="M4 6h7.5L9.5 4M12 10H4.5l2 2" />
    </g>
  ),
  feature: <path d="M8 4v8M4 8h8" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />,
  improvement: (
    <path
      d="M8 12.5v-8M4.8 7.5 8 4.3l3.2 3.2"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  ),
  research: (
    <g fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round">
      <circle cx="7.2" cy="7.2" r="2.8" />
      <path d="m9.3 9.3 2.6 2.6" />
    </g>
  ),
  summary: (
    <path d="M4.5 5h7M4.5 8h7M4.5 11h4.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
  ),
  incident: (
    <g fill="currentColor">
      <rect x="7.1" y="3.5" width="1.8" height="6" rx="0.9" />
      <circle cx="8" cy="11.8" r="1.1" />
    </g>
  ),
  service: (
    <path
      d="M4 5.2c0-.9.7-1.6 1.6-1.6h4.8c.9 0 1.6.7 1.6 1.6v3.6c0 .9-.7 1.6-1.6 1.6H7.5L5 12.4v-2H5.6C4.7 10.4 4 9.7 4 8.8V5.2Z"
      fill="currentColor"
    />
  ),
};

export const WORK_TYPE_ICON_KEYS = Object.keys(GLYPHS);

type Props = {
  icon?: string;
  color?: string;
  name?: string;
  size?: number;
  className?: string;
};

export function WorkTypeIcon({ icon = "task", color = "#4BADE8", name, size = 16, className }: Props) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      role="img"
      aria-label={name ?? icon}
      className={cn("shrink-0", className)}
    >
      {name && <title>{name}</title>}
      <rect width="16" height="16" rx="3" fill={color} />
      <g color="#fff">{GLYPHS[icon] ?? GLYPHS.task}</g>
    </svg>
  );
}
