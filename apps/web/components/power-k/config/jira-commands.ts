/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import {
  BarOutline,
  CyclesOutline,
  EditOutline,
  RocketOutline,
  SearchOutline,
  WorkItemsOutline,
} from "@makeplane/propel/icons";
// components
import type { TPowerKCommandConfig, TPowerKContext } from "@/components/power-k/core/types";
import { handlePowerKNavigate } from "@/components/power-k/utils/navigation";
// hooks
import { useCommandPalette } from "@/hooks/store/use-command-palette";
import { usePowerK } from "@/hooks/store/use-power-k";
import { useUser } from "@/hooks/store/user";

/**
 * Jira style shortcuts, added to Plane's own power-k system (same registry, same "?" list):
 * c create, / search, j/k move in lists, o open, e edit title, m comment, . actions, g then b/a/t go to
 * board/backlog/reports. Plane's existing s, p, a, i, l (state, priority, assignee, assign to me, labels)
 * already match Jira on a work item.
 */

const ROW = "[data-kb-row]";
const ACTIVE = "data-kb-active";
const RING = ["ring-2", "ring-accent-strong", "ring-inset"];

const visibleRows = (): HTMLElement[] =>
  Array.from(document.querySelectorAll<HTMLElement>(ROW)).filter((el) => el.offsetParent !== null);

/** Move the highlighted row in whatever list is on screen (rows opt in with `data-kb-row`). */
export const moveActiveRow = (delta: 1 | -1) => {
  const rows = visibleRows();
  if (rows.length === 0) return;
  const current = rows.findIndex((r) => r.hasAttribute(ACTIVE));
  const next =
    current < 0 ? (delta === 1 ? 0 : rows.length - 1) : Math.min(Math.max(current + delta, 0), rows.length - 1);
  rows.forEach((r) => {
    r.removeAttribute(ACTIVE);
    r.classList.remove(...RING);
  });
  const el = rows[next];
  el.setAttribute(ACTIVE, "true");
  el.classList.add(...RING);
  el.scrollIntoView({ block: "nearest" });
};

export const openActiveRow = () => {
  const el = visibleRows().find((r) => r.hasAttribute(ACTIVE));
  const target = el?.querySelector<HTMLElement>("[data-kb-open]") ?? el;
  target?.click();
};

const focusEditor = (selector: string, last = false) => {
  const all = Array.from(document.querySelectorAll<HTMLElement>(selector));
  const el = last ? all[all.length - 1] : all[0];
  if (!el) return;
  el.scrollIntoView({ block: "center" });
  el.focus();
};

const inProject = (ctx: TPowerKContext) => Boolean(ctx.params.workspaceSlug && ctx.params.projectId);

export const usePowerKJiraCommands = (): TPowerKCommandConfig[] => {
  const { toggleCreateIssueModal } = useCommandPalette();
  const { togglePowerKModal, toggleShortcutsListModal } = usePowerK();
  const { canPerformAnyCreateAction } = useUser();

  const goProject = (ctx: TPowerKContext, page: string) =>
    handlePowerKNavigate(ctx, [
      ctx.params.workspaceSlug?.toString(),
      "projects",
      ctx.params.projectId?.toString(),
      page,
    ]);

  const base = { group: "miscellaneous", closeOnSelect: true, isEnabled: () => true, isVisible: () => true } as const;

  return [
    {
      ...base,
      id: "jira_create_work_item",
      i18n_title: "Create work item",
      icon: WorkItemsOutline,
      type: "action",
      shortcut: "c",
      action: () => toggleCreateIssueModal(true),
      isEnabled: () => Boolean(canPerformAnyCreateAction),
      isVisible: () => false,
    },
    {
      ...base,
      id: "jira_search",
      i18n_title: "Search",
      icon: SearchOutline,
      type: "action",
      shortcut: "/",
      action: () => togglePowerKModal(true),
      isVisible: () => false,
    },
    {
      ...base,
      id: "jira_show_shortcuts",
      i18n_title: "Show keyboard shortcuts",
      icon: RocketOutline,
      type: "action",
      modifierShortcut: "shift+/",
      action: () => toggleShortcutsListModal(true),
      isVisible: () => false,
    },
    {
      ...base,
      id: "jira_next_row",
      i18n_title: "Next item in list",
      type: "action",
      shortcut: "j",
      action: () => moveActiveRow(1),
      isVisible: () => false,
    },
    {
      ...base,
      id: "jira_prev_row",
      i18n_title: "Previous item in list",
      type: "action",
      shortcut: "k",
      action: () => moveActiveRow(-1),
      isVisible: () => false,
    },
    {
      ...base,
      id: "jira_open_row",
      i18n_title: "Open the highlighted item",
      type: "action",
      shortcut: "o",
      action: () => openActiveRow(),
      isVisible: () => false,
    },
    {
      ...base,
      id: "jira_edit_title",
      i18n_title: "Edit work item title",
      icon: EditOutline,
      type: "action",
      shortcut: "e",
      action: () => focusEditor("#title-input"),
      isVisible: () => false,
    },
    {
      ...base,
      id: "jira_comment",
      i18n_title: "Comment on work item",
      type: "action",
      shortcut: "m",
      action: () => focusEditor('.ProseMirror[contenteditable="true"]', true),
      isVisible: () => false,
    },
    {
      ...base,
      id: "jira_actions",
      i18n_title: "Open the actions menu",
      type: "action",
      shortcut: ".",
      action: () => togglePowerKModal(true),
      isVisible: () => false,
    },
    {
      ...base,
      id: "jira_go_board",
      i18n_title: "Go to the board",
      icon: CyclesOutline,
      type: "action",
      keySequence: "gb",
      action: (ctx) => goProject(ctx, "board"),
      isEnabled: inProject,
      isVisible: inProject,
    },
    {
      ...base,
      id: "jira_go_backlog",
      i18n_title: "Go to the backlog",
      icon: WorkItemsOutline,
      type: "action",
      keySequence: "ga",
      action: (ctx) => goProject(ctx, "backlog"),
      isEnabled: inProject,
      isVisible: inProject,
    },
    {
      ...base,
      id: "jira_go_list",
      i18n_title: "Go to the work items list",
      icon: WorkItemsOutline,
      type: "action",
      keySequence: "gl",
      action: (ctx) => goProject(ctx, "issues"),
      isEnabled: inProject,
      isVisible: inProject,
    },
    {
      ...base,
      id: "jira_go_agile_reports",
      i18n_title: "Go to sprint reports",
      icon: BarOutline,
      type: "action",
      keySequence: "gt",
      action: (ctx) => goProject(ctx, "agile-reports"),
      isEnabled: inProject,
      isVisible: inProject,
    },
  ];
};
