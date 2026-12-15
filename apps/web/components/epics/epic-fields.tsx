/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import useSWR from "swr";
import { EpicOutline } from "@makeplane/propel/icons";
import { SidebarPropertyListItem } from "@/components/common/layout/sidebar/property-list-item";
import { FieldPicker } from "@/components/work-types/field-picker";
import { useEpicLinks, useEpics, useProjectConfig } from "@/components/work-types/use-work-types";
import { WorkTypeIcon } from "@/components/work-types/work-type-icon";
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { formatMinutes } from "@/services/time-tracking.service";
import { workItemsService } from "@/services/workitems.service";
import { EpicChip, ProgressBar } from "./epic-chip";

type Props = {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
  disabled?: boolean;
  onSetParent: (parentId: string | null) => void;
};

const DONE_GROUPS = new Set(["completed", "cancelled"]);
const EPIC_COLORS = ["#904EE2", "#4BADE8", "#36B37E", "#FF991F", "#E5493A", "#00B8D9", "#6554C0", "#FF5630"];

/**
 * Jira's "Epic" row. Stories, tasks and bugs pick their epic (it becomes the parent).
 * Sub-tasks show the epic of their parent. On an epic itself, the row edits the epic colour.
 */
export const EpicRow = observer(function EpicRow(props: Props) {
  const { workspaceSlug, projectId, issueId, disabled, onSetParent } = props;
  const {
    issue: { getIssueById },
  } = useIssueDetail();
  const issue = getIssueById(issueId);
  const { data: config } = useProjectConfig(workspaceSlug, projectId);
  // Done epics too, so an item under a finished epic still shows it; the picker offers open ones only
  const { data: epicsData, mutate: mutateEpics } = useEpics(workspaceSlug, projectId, true);
  const { data: epicLinks } = useEpicLinks(workspaceSlug, projectId);
  const types = new Map((config?.types ?? []).map((t) => [t.id, t]));
  const type = issue?.type_id ? types.get(issue.type_id) : undefined;
  const parent = issue?.parent_id ? getIssueById(issue.parent_id) : undefined;
  const parentType = parent?.type_id ? types.get(parent.type_id) : undefined;
  const epics = epicsData?.epics ?? [];

  if (!issue || !config) return null;

  // An epic: colour picker instead of an epic link
  if (type?.is_epic) {
    const current = epics.find((e) => e.id === issueId)?.color;
    return (
      <SidebarPropertyListItem icon={EpicOutline} label="Epic colour">
        <div className="flex flex-wrap gap-1.5 px-2 py-1">
          {EPIC_COLORS.map((c) => (
            <button
              key={c}
              type="button"
              disabled={disabled}
              aria-label={`Epic colour ${c}`}
              aria-pressed={current === c}
              onClick={async () => {
                await workItemsService.updateIssueFields(workspaceSlug, projectId, issueId, { color: c });
                void mutateEpics();
              }}
              className="size-5 rounded-sm ring-offset-1 hover:scale-110 aria-pressed:ring-2 aria-pressed:ring-strong"
              style={{ backgroundColor: c }}
            />
          ))}
        </div>
      </SidebarPropertyListItem>
    );
  }

  // A sub-task: the epic comes from its parent
  if (type && type.level < 0) {
    const epicId = epicLinks?.[issueId] ?? parent?.parent_id;
    const epic = epics.find((e) => e.id === epicId);
    return (
      <SidebarPropertyListItem icon={EpicOutline} label="Epic">
        <span className="px-2 text-body-xs-regular">
          {epic ? <EpicChip name={epic.name} color={epic.color} /> : <span className="text-tertiary">From parent</span>}
        </span>
      </SidebarPropertyListItem>
    );
  }

  const parentEpic = epics.find((e) => e.id === issue.parent_id);
  const currentEpic = parentEpic || parentType?.is_epic ? issue.parent_id : null;
  const hasNonEpicParent = !!issue.parent_id && !currentEpic;
  const openEpics = epics.filter((e) => e.id === currentEpic || !e.state || !DONE_GROUPS.has(e.state.group));
  return (
    <SidebarPropertyListItem icon={EpicOutline} label="Epic">
      <FieldPicker
        ariaLabel="Epic"
        placeholder={hasNonEpicParent ? "Has a parent item" : "None"}
        disabled={disabled || hasNonEpicParent}
        options={openEpics.map((e) => ({
          id: e.id,
          label: e.name,
          hint: e.key,
          icon: <span className="size-2.5 shrink-0 rounded-sm" style={{ backgroundColor: e.color }} />,
        }))}
        value={currentEpic ? [currentEpic] : []}
        onChange={(next) => onSetParent(next[0] ?? null)}
        renderValue={(sel) => {
          const epic = epics.find((e) => e.id === sel[0]?.id);
          return epic ? <EpicChip name={epic.name} color={epic.color} /> : null;
        }}
        footer={
          type && (
            <span className="flex items-center gap-1.5 px-1 text-11 text-tertiary">
              <WorkTypeIcon icon={type.icon} color={type.color} size={12} /> Stories, tasks and bugs sit under an epic
            </span>
          )
        }
      />
    </SidebarPropertyListItem>
  );
});

/** Σ card: progress of children, story points and time over the whole subtree (Jira's Σ fields). */
export const RollupCard = observer(function RollupCard(props: {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
}) {
  const { workspaceSlug, projectId, issueId } = props;
  const {
    issue: { getIssueById },
  } = useIssueDetail();
  const issue = getIssueById(issueId);
  const hasChildren = (issue?.sub_issues_count ?? 0) > 0;
  const { data } = useSWR(
    hasChildren ? ["rollup", workspaceSlug, projectId, issueId, issue?.sub_issues_count] : null,
    () => workItemsService.rollup(workspaceSlug, projectId, issueId),
    { revalidateOnFocus: true }
  );
  if (!hasChildren || !data) return null;
  const { children, points, time } = data;
  return (
    <section className="rounded-lg border border-subtle px-4 py-3">
      <div className="mb-2 flex items-center justify-between">
        <span className="text-caption-md-medium text-tertiary">Child work items</span>
        <span className="text-12 font-medium text-primary">{data.progress}% done</span>
      </div>
      <ProgressBar done={children.done} inProgress={children.in_progress} total={children.total} />
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-12 text-secondary">
        <span>
          <b className="text-primary">{children.done}</b> done
        </span>
        <span>
          <b className="text-primary">{children.in_progress}</b> in progress
        </span>
        <span>
          <b className="text-primary">{children.todo}</b> to do
        </span>
      </div>
      {(points.total > 0 || time.original_minutes > 0 || time.spent_minutes > 0) && (
        <div className="mt-3 grid grid-cols-3 gap-2 border-t border-subtle pt-2 text-12">
          <Stat label="Σ Points" value={points.total ? `${points.done}/${points.total}` : "—"} />
          <Stat label="Σ Logged" value={formatMinutes(time.spent_minutes)} />
          <Stat label="Σ Remaining" value={formatMinutes(time.remaining_minutes)} />
        </div>
      )}
    </section>
  );
});

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-11 text-tertiary">{label}</p>
      <p className="font-medium text-primary tabular-nums">{value}</p>
    </div>
  );
}
