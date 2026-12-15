/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { combine } from "@atlaskit/pragmatic-drag-and-drop/combine";
import { dropTargetForElements } from "@atlaskit/pragmatic-drag-and-drop/element/adapter";
import { Button } from "@makeplane/propel/components/button";
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@makeplane/propel/components/menu";
import {
  ChevronDownOutline,
  ChevronRightOutline,
  DeleteOutline,
  EditOutline,
  MoreHorizontalOutline,
} from "@makeplane/propel/icons";
import { ConfirmDialog } from "@plane/blocks/dialog";
import { setToast } from "@plane/blocks/toast";
import { cn } from "@plane/utils";
import { useRolePermissions } from "@/hooks/use-role-permissions";
import type { TBacklogItem, TSprint, TSprintInput } from "@/services/agile.service";
import { agileService } from "@/services/agile.service";
import { formatMinutes } from "@/services/time-tracking.service";
import { BacklogRow } from "./backlog-row";
import type { TCellContext } from "./row-cells";
import { AssigneeStack, categoryChip } from "./row-cells";
import { QuickCreate } from "./quick-create";
import { CompleteSprintDialog, SprintFormDialog } from "./sprint-dialogs";
import { BACKLOG_ID, DRAG_TYPE, PAGE_SIZE, errorText, sprintDateRange, timeByCategory } from "./utils";

type Props = {
  workspaceSlug: string;
  projectId: string;
  /** Undefined for the Backlog section. */
  sprint?: TSprint;
  otherSprints: TSprint[];
  items: TBacklogItem[];
  total: number;
  canEdit: boolean;
  selected: Set<string>;
  getDragIds: (id: string) => string[];
  onRowClick: (id: string, sectionId: string, event: React.MouseEvent) => void;
  onRowToggle: (id: string, sectionId: string, range: boolean) => void;
  /** Select or clear every row of this section. */
  onSelectSection?: (ids: string[], checked: boolean) => void;
  onCreateSprint?: () => Promise<void>;
  refresh: () => void | Promise<unknown>;
};

/** Jira's estimate chip: to do grey, in progress blue, done green. */
function EstimateChip({
  group,
  minutes,
  title,
}: {
  group: "unstarted" | "started" | "completed";
  minutes: number;
  title: string;
}) {
  return (
    <span
      title={`${title}: ${formatMinutes(minutes)}`}
      aria-label={`${title}: ${formatMinutes(minutes)}`}
      className={cn(
        "inline-flex h-5 min-w-8 items-center justify-center rounded-full px-1.5 text-caption-sm-medium tabular-nums",
        categoryChip(group)
      )}
    >
      {formatMinutes(minutes)}
    </span>
  );
}

export function SprintSection(props: Props) {
  const {
    workspaceSlug,
    projectId,
    sprint,
    otherSprints,
    items,
    total,
    canEdit,
    selected,
    getDragIds,
    onRowClick,
    onRowToggle,
    onSelectSection,
    onCreateSprint,
    refresh,
  } = props;
  const sectionId = sprint?.id ?? BACKLOG_ID;
  const sprintRole = useRolePermissions(workspaceSlug, projectId);
  const canSprints = canEdit && sprintRole.can("manage_sprints");
  const [collapsed, setCollapsed] = useState(false);
  const [visible, setVisible] = useState(PAGE_SIZE);
  const [dragOver, setDragOver] = useState(false);
  const [dialog, setDialog] = useState<"start" | "edit" | "complete" | "delete" | null>(null);
  const [creating, setCreating] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const element = ref.current;
    if (!element || !canEdit) return;
    return combine(
      dropTargetForElements({
        element,
        canDrop: ({ source }) => source.data.type === DRAG_TYPE,
        getData: () => ({ kind: "section", sectionId }),
        onDragEnter: () => setDragOver(true),
        onDragLeave: () => setDragOver(false),
        onDrop: () => setDragOver(false),
      })
    );
  }, [canEdit, sectionId]);

  const totals = useMemo(() => sprint?.time_by_category ?? timeByCategory(items), [sprint?.time_by_category, items]);
  const cell = useMemo<TCellContext>(
    () => ({ workspaceSlug, projectId, canEdit, refresh }),
    [workspaceSlug, projectId, canEdit, refresh]
  );
  const allSelected = items.length > 0 && items.every((i) => selected.has(i.id));
  const someSelected = !allSelected && items.some((i) => selected.has(i.id));
  const assigneeIds = useMemo(
    () => sprint?.assignee_ids ?? [...new Set(items.flatMap((i) => i.assignee_ids))],
    [sprint?.assignee_ids, items]
  );
  const shown = items.slice(0, visible);
  const status = sprint?.status;

  const run = async (action: () => Promise<unknown>, failure: string) => {
    try {
      await action();
      await refresh();
    } catch (err) {
      setToast({
        type: "error",
        title: failure,
        message: errorText(err, "Please try again."),
      });
      throw err;
    }
  };

  const saveForm = (mode: "start" | "edit") => async (data: TSprintInput) => {
    if (!sprint) return;
    await run(
      () =>
        mode === "start"
          ? agileService.startSprint(workspaceSlug, projectId, sprint.id, data)
          : agileService.updateSprint(workspaceSlug, projectId, sprint.id, data),
      mode === "start" ? "Couldn't start the sprint" : "Couldn't save the sprint"
    );
  };

  return (
    <section
      ref={ref}
      aria-label={sprint?.name ?? "Backlog"}
      className={cn(
        "rounded-lg border border-subtle bg-surface-1 transition-shadow",
        dragOver && "ring-accent-primary ring-2"
      )}
    >
      <header className="flex min-h-11 flex-wrap items-center gap-2 border-b border-subtle bg-layer-1 px-3 py-1.5">
        {canEdit && onSelectSection && (
          <input
            type="checkbox"
            checked={allSelected}
            ref={(el) => {
              if (el) el.indeterminate = someSelected;
            }}
            disabled={items.length === 0}
            onChange={(event) =>
              onSelectSection(
                items.map((i) => i.id),
                event.target.checked
              )
            }
            aria-label={`Select all work items in ${sprint?.name ?? "Backlog"}`}
            className="size-3.5 shrink-0 cursor-pointer accent-[var(--color-accent-primary,#3f76ff)]"
          />
        )}
        <button
          type="button"
          onClick={() => setCollapsed((c) => !c)}
          aria-expanded={!collapsed}
          aria-label={collapsed ? "Expand section" : "Collapse section"}
          className="flex size-6 shrink-0 items-center justify-center rounded-sm text-tertiary hover:bg-layer-1-hover"
        >
          {collapsed ? <ChevronRightOutline className="size-4" /> : <ChevronDownOutline className="size-4" />}
        </button>
        <h2 className="truncate text-body-md-medium text-primary">{sprint?.name ?? "Backlog"}</h2>
        <span className="text-caption-md-regular whitespace-nowrap text-tertiary">
          {sprint && sprintDateRange(sprint) ? `${sprintDateRange(sprint)} ` : ""}({total} work item
          {total === 1 ? "" : "s"})
        </span>
        {sprint?.goal && (
          <span
            className="hidden max-w-60 truncate text-caption-md-regular text-tertiary xl:inline"
            title={sprint.goal}
          >
            Goal: {sprint.goal}
          </span>
        )}
        <span className="ml-1 flex items-center">
          <AssigneeStack ids={assigneeIds} max={5} placeholder={false} />
        </span>
        <div className="ml-auto flex items-center gap-2">
          <EstimateChip group="unstarted" minutes={totals.todo} title="To do estimate" />
          <EstimateChip group="started" minutes={totals.in_progress} title="In progress estimate" />
          <EstimateChip group="completed" minutes={totals.done} title="Done estimate" />
          {canSprints && sprint && status === "planned" && (
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="Start sprint"
              onClick={() => setDialog("start")}
            />
          )}
          {canSprints && sprint && status === "active" && (
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="Complete sprint"
              onClick={() => setDialog("complete")}
            />
          )}
          {canSprints && sprint && (
            <Menu>
              <MenuTrigger
                render={
                  <IconButton
                    variant="ghost"
                    size="sm"
                    aria-label="Sprint actions"
                    icon={<Icon icon={MoreHorizontalOutline} />}
                  />
                }
              />
              <MenuContent align="end">
                <MenuItem
                  label="Edit sprint"
                  icon={<EditOutline className="size-4" />}
                  onClick={() => setDialog("edit")}
                />
                <MenuItem
                  label="Delete sprint"
                  variant="danger"
                  icon={<DeleteOutline className="size-4" />}
                  onClick={() => setDialog("delete")}
                />
              </MenuContent>
            </Menu>
          )}
          {canSprints && !sprint && onCreateSprint && (
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="Create sprint"
              loading={creating}
              onClick={async () => {
                setCreating(true);
                try {
                  await onCreateSprint();
                } finally {
                  setCreating(false);
                }
              }}
            />
          )}
        </div>
      </header>

      {!collapsed && (
        // oxlint-disable-next-line jsx_a11y/prefer-tag-over-role -- div-based grid layout; rowgroup is only valid here as an ARIA role
        <div role="rowgroup">
          {items.length === 0 ? (
            <div className="px-4 py-6 text-center text-body-sm-regular text-tertiary">
              {sprint
                ? "Plan a sprint by dragging work items here."
                : "Your backlog is empty. Work items without a sprint appear here."}
            </div>
          ) : (
            shown.map((item) => (
              <BacklogRow
                key={item.id}
                item={item}
                sectionId={sectionId}
                selected={selected.has(item.id)}
                canEdit={canEdit}
                cell={cell}
                getDragIds={getDragIds}
                onClick={onRowClick}
                onToggle={onRowToggle}
              />
            ))
          )}
          {items.length > visible && (
            <button
              type="button"
              className="w-full border-b border-subtle py-2 text-body-sm-regular text-accent-primary hover:bg-layer-1"
              onClick={() => setVisible((v) => v + PAGE_SIZE)}
            >
              Show {Math.min(PAGE_SIZE, items.length - visible)} more ({items.length - visible} hidden)
            </button>
          )}
          {canEdit && (
            <QuickCreate
              workspaceSlug={workspaceSlug}
              projectId={projectId}
              sectionId={sectionId}
              onCreated={refresh}
            />
          )}
        </div>
      )}

      {sprint && (
        <>
          <SprintFormDialog
            mode={dialog === "edit" ? "edit" : "start"}
            sprint={sprint}
            isOpen={dialog === "start" || dialog === "edit"}
            itemCount={items.length}
            onClose={() => setDialog(null)}
            onSubmit={saveForm(dialog === "edit" ? "edit" : "start")}
          />
          <CompleteSprintDialog
            sprint={sprint}
            items={items}
            otherSprints={otherSprints}
            isOpen={dialog === "complete"}
            onClose={() => setDialog(null)}
            onSubmit={(target) =>
              run(
                () => agileService.completeSprint(workspaceSlug, projectId, sprint.id, target),
                "Couldn't complete the sprint"
              )
            }
          />
          <ConfirmDialog
            isOpen={dialog === "delete"}
            handleClose={() => setDialog(null)}
            handleSubmit={async () => {
              await run(
                () => agileService.deleteSprint(workspaceSlug, projectId, sprint.id),
                "Couldn't delete the sprint"
              );
              setDialog(null);
            }}
            isSubmitting={false}
            title="Delete sprint"
            content={
              <>
                Delete <span className="font-medium text-primary">{sprint.name}</span>? Its work items move back to the
                backlog. This can't be undone.
              </>
            }
          />
        </>
      )}
    </section>
  );
}
