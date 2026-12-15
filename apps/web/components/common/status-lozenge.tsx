/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { cn } from "@plane/utils";

/** Jira's three status categories, plus cancelled which Plane keeps apart (muted, struck through). */
export type TStatusCategory = "todo" | "in-progress" | "done" | "cancelled";

/**
 * Plane state group -> Jira status category.
 * backlog/unstarted (To Do, On hold, Blocked) are grey, started (In Progress, Peer review) blue,
 * completed green. Unknown groups fall back to grey.
 */
export function statusCategory(group?: string | null): TStatusCategory {
  switch (group) {
    case "started":
      return "in-progress";
    case "completed":
      return "done";
    case "cancelled":
      return "cancelled";
    default:
      return "todo";
  }
}

// Light colours are Jira's; the dark ones are Jira's dark-mode lozenges.
const DARK = "[[data-theme*=dark]_&]";
const CATEGORY_CLASSES: Record<TStatusCategory, string> = {
  todo: `bg-[#DFE1E6] text-[#42526E] ${DARK}:bg-[#A1BDD91F] ${DARK}:text-[#B6C2CF]`,
  "in-progress": `bg-[#DEEBFF] text-[#0747A6] ${DARK}:bg-[#1C2B41] ${DARK}:text-[#85B8FF]`,
  done: `bg-[#E3FCEF] text-[#006644] ${DARK}:bg-[#1C3329] ${DARK}:text-[#7EE2B8]`,
  cancelled: `bg-[#F1F2F4] text-[#7A869A] line-through ${DARK}:bg-[#A1BDD914] ${DARK}:text-[#8C9BAB]`,
};

/**
 * Colours for a status *pill* (the clickable status picker on rows and the detail page): the same
 * category background as the lozenge, but normal case, no strike-through and no border.
 */
export function statusPillClass(group?: string | null): string {
  const category = statusCategory(group);
  return cn(
    "border-transparent font-medium hover:brightness-95",
    CATEGORY_CLASSES[category === "cancelled" ? "todo" : category]
  );
}

type Props = {
  /** The state's name, shown as the label (e.g. "In Progress"). */
  name: string;
  /** The state's Plane group, which picks the colour. */
  group?: string | null;
  size?: "sm" | "md";
  className?: string;
};

/** Jira-style status chip: small bold uppercase text on a rounded, category-coloured background. */
export function StatusLozenge({ name, group, size = "md", className }: Props) {
  const category = statusCategory(group);
  return (
    <span
      data-status-category={category}
      className={cn(
        "inline-flex max-w-full shrink-0 items-center truncate rounded-[3px] font-bold tracking-wide whitespace-nowrap uppercase",
        size === "sm" ? "h-4 px-1 text-[10px] leading-4" : "h-[18px] px-1.5 text-[11px] leading-[18px]",
        CATEGORY_CLASSES[category],
        className
      )}
    >
      <span className="truncate">{name}</span>
    </span>
  );
}
