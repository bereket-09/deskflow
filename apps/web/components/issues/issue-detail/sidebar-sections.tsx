/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// plane imports
import {
  CompletedAtOutline,
  CreatedAtOutline,
  CyclesOutline,
  DueDateOutline,
  EstimateOutline,
  LabelsOutline,
  MembersOutline,
  ModuleOutline,
  ParentOutline,
  PriorityOutline,
  StartDateOutline,
  UpdatedAtOutline,
  UserOutline,
} from "@makeplane/propel/icons";
import { DateSelect } from "@plane/blocks/property-select";
import { useTranslation } from "@plane/i18n";
import {
  calculateTimeAgo,
  cn,
  getDate,
  getIssueDueDateClassName,
  renderFormattedDate,
  renderFormattedPayloadDate,
} from "@plane/utils";
// components
import { SidebarPropertyListItem } from "@/components/common/layout/sidebar/property-list-item";
import { EstimateSelect } from "@/components/dropdowns/estimate/estimate-select";
import { MemberSelect } from "@/components/dropdowns/member/member-select";
import { PrioritySelect } from "@/components/dropdowns/priority/priority-select";
import { StateSelect } from "@/components/dropdowns/state/state-select";
import { IssueParentSelectRoot } from "@/components/issues/parent-select-root";
// hooks
import { useProjectEstimates } from "@/hooks/store/estimates";
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { useMember } from "@/hooks/store/use-member";
import { useProject } from "@/hooks/store/use-project";
import { useProjectState } from "@/hooks/store/use-project-state";
import { useUser, useUserProfile } from "@/hooks/store/user";
import { useRolePermissions } from "@/hooks/use-role-permissions";
import { ItemRestrictionRow } from "@/components/roles/item-restriction";
import { CustomerImpactRow } from "@/components/support/customer-impact";
import { SlaChips } from "@/components/support/sla-chips";
import { TimeInStatusList } from "@/components/issues/issue-detail/time-in-status-list";
import { TimeTrackingSection } from "@/components/time-tracking/time-tracking-section";
import { JiraFieldRows, WorkTypeSelect } from "@/components/work-types/jira-fields";
// local imports
import { IssueCycleSelect } from "./cycle-select";
import { IssueLabel } from "./label";
import { IssueModuleSelect } from "./module-select";
import { EpicRow, RollupCard } from "@/components/epics/epic-fields";
import type { TIssueOperations } from "./root";
import { DevelopmentRow } from "./development-row";
import { IssueDetailSidebarGroup } from "./sidebar-group";

type Props = {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
  issueOperations: TIssueOperations;
  disabled: boolean;
  /** Show "Updated <time ago>" beside the Properties title (detail page). */
  showUpdatedMeta?: boolean;
  /**
   * Full Jira-style panel (detail page): status button on top, then a Details card with assignee,
   * reporter, priority, labels, parent, sprint, epic and dates, then time tracking. The peek overview
   * leaves this off because it shows status, priority, assignee and dates in its own row.
   */
  detailLayout?: boolean;
};

const AUDIT_DATE_FORMAT = "MMM d, yyyy h:mma";

const formatAuditDate = (date: string | null | undefined) =>
  date ? renderFormattedDate(new Date(date), AUDIT_DATE_FORMAT) : undefined;

/**
 * Work item properties shared by the detail page sidebar and the peek overview: grouped into
 * collapsible "Details" and "Project structure" sections, followed by created/updated metadata.
 */
export const IssueDetailSidebarSections = observer(function IssueDetailSidebarSections(props: Props) {
  const {
    workspaceSlug,
    projectId,
    issueId,
    issueOperations,
    disabled,
    showUpdatedMeta = false,
    detailLayout = false,
  } = props;
  // hooks
  const { t } = useTranslation();
  const { getProjectById } = useProject();
  const { areEstimateEnabledByProjectId } = useProjectEstimates();
  const {
    issue: { getIssueById },
  } = useIssueDetail();
  const { getUserDetails } = useMember();
  const { getStateById } = useProjectState();
  const { data: currentUser } = useUser();
  const { data: userProfile } = useUserProfile();
  const roleFields = useRolePermissions(workspaceSlug, projectId);
  // derived values
  const issue = getIssueById(issueId);
  if (!issue) return null;
  // Restricted fields of a custom role: hidden rows are not drawn, read-only rows are disabled
  const hideField = (field: string) => roleFields.fieldMode(field) === "hidden";
  const lockField = (field: string) => disabled || roleFields.fieldMode(field) === "readonly";

  const projectDetails = getProjectById(issue.project_id);
  const createdByDetails = getUserDetails(issue.created_by);
  const createdByName = createdByDetails?.display_name?.includes("-intake") ? "Intake" : createdByDetails?.display_name;
  const hasProjectStructureProperties = !!projectDetails?.cycle_view || !!projectDetails?.module_view;
  const auditRows = [
    createdByName
      ? {
          key: "created_by",
          icon: UserOutline,
          text: `${t("common.created_by")} ${createdByName}`,
        }
      : null,
    formatAuditDate(issue.created_at)
      ? {
          key: "created_on",
          icon: CreatedAtOutline,
          text: `${t("common.created_on")} ${formatAuditDate(issue.created_at)}`,
        }
      : null,
    formatAuditDate(issue.updated_at)
      ? {
          key: "updated_on",
          icon: UpdatedAtOutline,
          text: `${t("common.updated_on")} ${formatAuditDate(issue.updated_at)}`,
        }
      : null,
    formatAuditDate(issue.completed_at)
      ? {
          key: "completed_on",
          icon: CompletedAtOutline,
          text: `${t("common.completed_on")} ${formatAuditDate(issue.completed_at)}`,
        }
      : null,
  ].filter((row) => row !== null);

  const update = (data: Parameters<TIssueOperations["update"]>[3]) =>
    issueOperations.update(workspaceSlug, projectId, issueId, data);

  if (detailLayout)
    return (
      <div className="flex w-full flex-col gap-5">
        {/* Status first, as in Jira: one obvious button to move the item along */}
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <WorkTypeSelect workspaceSlug={workspaceSlug} projectId={projectId} issueId={issueId} disabled={disabled} />
            <div className="max-w-72 min-w-44 [&_button]:w-auto">
              <StateSelect
                testId="work-item-state-select"
                value={issue.state_id}
                onChange={(val) => update({ state_id: val })}
                projectId={projectId}
                disabled={disabled}
                variant="select-md"
                tooltip
              />
            </div>
          </div>
          {showUpdatedMeta && issue.updated_at && (
            <span className="truncate text-caption-sm-regular text-tertiary">
              {t("issue.updated_time_ago", {
                time: calculateTimeAgo(issue.updated_at),
              })}
            </span>
          )}
        </div>

        <SlaChips workspaceSlug={workspaceSlug} projectId={projectId} issueId={issueId} />
        {!hideField("customer") && <CustomerImpactRow workspaceSlug={workspaceSlug} issueId={issueId} />}
        <ItemRestrictionRow workspaceSlug={workspaceSlug} projectId={projectId} issueId={issueId} />
        <RollupCard workspaceSlug={workspaceSlug} projectId={projectId} issueId={issueId} />
        <DevelopmentRow workspaceSlug={workspaceSlug} issueId={issueId} />

        <div className={cn("flex flex-col", { "opacity-60": disabled })}>
          <h5 className="pb-2 text-body-sm-semibold text-primary">Details</h5>
          <div className="flex flex-col gap-0.5">
            {!hideField("assignees") && (
              <SidebarPropertyListItem icon={MembersOutline} label={t("common.assignees")}>
                <div className="flex w-full flex-col items-start">
                  <MemberSelect
                    includeGuests
                    testId="work-item-assignee-select"
                    value={issue.assignee_ids ?? []}
                    onChange={(val) => update({ assignee_ids: val })}
                    disabled={lockField("assignees")}
                    projectId={projectId}
                    placeholder="Unassigned"
                    multiple
                    variant="select-ghost-md"
                    multipleLabel={(count) => t("issue.assignee_count", { count })}
                  />
                  {!lockField("assignees") && currentUser && !(issue.assignee_ids ?? []).includes(currentUser.id) && (
                    <button
                      type="button"
                      className="px-2 text-12 text-accent-primary hover:underline"
                      onClick={() =>
                        update({
                          assignee_ids: [...(issue.assignee_ids ?? []), currentUser.id],
                        })
                      }
                    >
                      Assign to me
                    </button>
                  )}
                </div>
              </SidebarPropertyListItem>
            )}

            <JiraFieldRows
              workspaceSlug={workspaceSlug}
              projectId={projectId}
              issueId={issueId}
              disabled={disabled}
              section="reporter"
            />

            {!hideField("priority") && (
              <SidebarPropertyListItem icon={PriorityOutline} label={t("common.priority")}>
                <PrioritySelect
                  testId="work-item-priority-select"
                  value={issue.priority}
                  onChange={(val) => update({ priority: val })}
                  disabled={lockField("priority")}
                  className="w-full"
                  variant="select-ghost-md"
                />
              </SidebarPropertyListItem>
            )}

            {projectDetails?.cycle_view && (
              <SidebarPropertyListItem icon={CyclesOutline} label="Sprint">
                <IssueCycleSelect
                  className="h-8 w-full grow"
                  workspaceSlug={workspaceSlug}
                  projectId={projectId}
                  issueId={issueId}
                  issueOperations={issueOperations}
                  disabled={disabled}
                />
              </SidebarPropertyListItem>
            )}

            <EpicRow
              workspaceSlug={workspaceSlug}
              projectId={projectId}
              issueId={issueId}
              disabled={disabled}
              onSetParent={(parentId) => update({ parent_id: parentId })}
            />

            <SidebarPropertyListItem icon={ParentOutline} label={t("common.parent")}>
              <IssueParentSelectRoot
                className="w-full grow"
                workspaceSlug={workspaceSlug}
                projectId={projectId}
                issueId={issueId}
                issueOperations={issueOperations}
                disabled={disabled}
              />
            </SidebarPropertyListItem>

            {!hideField("labels") && (
              <SidebarPropertyListItem icon={LabelsOutline} label={t("common.labels")}>
                <IssueLabel
                  workspaceSlug={workspaceSlug}
                  projectId={projectId}
                  issueId={issueId}
                  disabled={lockField("labels")}
                />
              </SidebarPropertyListItem>
            )}

            <JiraFieldRows
              workspaceSlug={workspaceSlug}
              projectId={projectId}
              issueId={issueId}
              disabled={disabled}
              section="classification"
            />

            {projectId && areEstimateEnabledByProjectId(projectId) && !hideField("story_points") && (
              <SidebarPropertyListItem icon={EstimateOutline} label="Story points">
                <EstimateSelect
                  value={issue.estimate_point ?? undefined}
                  onChange={(val: string | null) => update({ estimate_point: val })}
                  projectId={projectId}
                  disabled={lockField("story_points")}
                  variant="select-ghost-md"
                  className="h-8"
                  placeholder={t("common.none")}
                />
              </SidebarPropertyListItem>
            )}
          </div>
        </div>

        {!hideField("time_tracking") && (
          <TimeTrackingSection
            workspaceSlug={workspaceSlug}
            projectId={projectId}
            issueId={issueId}
            disabled={lockField("time_tracking")}
          />
        )}

        <IssueDetailSidebarGroup label="Time in status" defaultOpen={false}>
          <TimeInStatusList workspaceSlug={workspaceSlug} projectId={projectId} issueId={issueId} />
        </IssueDetailSidebarGroup>

        <div className={cn({ "opacity-60": disabled })}>
          <IssueDetailSidebarGroup label="More fields" defaultOpen={false}>
            {!hideField("dates") && (
              <>
                <SidebarPropertyListItem icon={StartDateOutline} label={t("common.order_by.start_date")}>
                  <DateSelect
                    testId="work-item-start-date-select"
                    placeholder="None"
                    value={getDate(issue.start_date) ?? null}
                    onChange={(val) =>
                      update({
                        start_date: val ? renderFormattedPayloadDate(val) : null,
                      })
                    }
                    maxDate={getDate(issue.target_date) ?? undefined}
                    disabled={lockField("dates")}
                    clearable
                    weekStartsOn={userProfile?.start_of_the_week}
                    variant="select-ghost-md"
                  />
                </SidebarPropertyListItem>

                <SidebarPropertyListItem icon={DueDateOutline} label={t("common.order_by.due_date")}>
                  <DateSelect
                    testId="work-item-due-date-select"
                    placeholder="None"
                    value={getDate(issue.target_date) ?? null}
                    onChange={(val) =>
                      update({
                        target_date: val ? renderFormattedPayloadDate(val) : null,
                      })
                    }
                    minDate={getDate(issue.start_date) ?? undefined}
                    disabled={lockField("dates")}
                    clearable
                    className={getIssueDueDateClassName(issue.target_date, getStateById(issue.state_id)?.group)}
                    weekStartsOn={userProfile?.start_of_the_week}
                    variant="select-ghost-md"
                  />
                </SidebarPropertyListItem>
              </>
            )}

            <JiraFieldRows
              workspaceSlug={workspaceSlug}
              projectId={projectId}
              issueId={issueId}
              disabled={disabled}
              section="more"
            />
          </IssueDetailSidebarGroup>
        </div>

        {auditRows.length > 0 && (
          <div className="flex flex-col gap-0.5 px-1">
            {auditRows.map((row) => (
              <div key={row.key} className="flex items-center gap-2 py-0.5">
                <row.icon className="size-3.5 shrink-0 text-placeholder" />
                <span className="text-caption-md-regular text-placeholder">{row.text}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    );

  return (
    <div className="flex w-full flex-col gap-5">
      <div className="flex w-full items-center justify-between gap-2">
        <h5 className="text-body-sm-semibold text-primary">{t("common.properties")}</h5>
        {showUpdatedMeta && issue.updated_at && (
          <span className="truncate text-caption-sm-regular text-tertiary">
            {t("issue.updated_time_ago", {
              time: calculateTimeAgo(issue.updated_at),
            })}
          </span>
        )}
      </div>

      <div className={cn("flex flex-col gap-5", { "opacity-60": disabled })}>
        <IssueDetailSidebarGroup label={t("common.details")}>
          <SidebarPropertyListItem icon={ParentOutline} label={t("common.parent")}>
            <IssueParentSelectRoot
              className="w-full grow"
              workspaceSlug={workspaceSlug}
              projectId={projectId}
              issueId={issueId}
              issueOperations={issueOperations}
              disabled={disabled}
            />
          </SidebarPropertyListItem>

          {!hideField("labels") && (
            <SidebarPropertyListItem icon={LabelsOutline} label={t("common.labels")}>
              <IssueLabel
                workspaceSlug={workspaceSlug}
                projectId={projectId}
                issueId={issueId}
                disabled={lockField("labels")}
              />
            </SidebarPropertyListItem>
          )}

          {projectId && areEstimateEnabledByProjectId(projectId) && !hideField("story_points") && (
            <SidebarPropertyListItem icon={EstimateOutline} label={t("common.estimate")}>
              <EstimateSelect
                value={issue.estimate_point ?? undefined}
                onChange={(val: string | null) =>
                  issueOperations.update(workspaceSlug, projectId, issueId, {
                    estimate_point: val,
                  })
                }
                projectId={projectId}
                disabled={lockField("story_points")}
                variant="select-ghost-md"
                className="h-8"
                placeholder={t("common.none")}
                tooltip
              />
            </SidebarPropertyListItem>
          )}
        </IssueDetailSidebarGroup>

        <div className="w-full border-t border-subtle" />
        {!hideField("time_tracking") && (
          <TimeTrackingSection
            workspaceSlug={workspaceSlug}
            projectId={projectId}
            issueId={issueId}
            disabled={lockField("time_tracking")}
          />
        )}

        {hasProjectStructureProperties && (
          <>
            <div className="w-full border-t border-subtle" />

            <IssueDetailSidebarGroup label={t("common.project_structure")}>
              {projectDetails?.cycle_view && (
                <SidebarPropertyListItem icon={CyclesOutline} label={t("common.cycle")}>
                  <IssueCycleSelect
                    className="h-8 w-full grow"
                    workspaceSlug={workspaceSlug}
                    projectId={projectId}
                    issueId={issueId}
                    issueOperations={issueOperations}
                    disabled={disabled}
                  />
                </SidebarPropertyListItem>
              )}

              {projectDetails?.module_view && (
                <SidebarPropertyListItem icon={ModuleOutline} label={t("common.modules")}>
                  <IssueModuleSelect
                    className="w-full grow"
                    workspaceSlug={workspaceSlug}
                    projectId={projectId}
                    issueId={issueId}
                    issueOperations={issueOperations}
                    disabled={disabled}
                  />
                </SidebarPropertyListItem>
              )}
            </IssueDetailSidebarGroup>
          </>
        )}
      </div>

      {auditRows.length > 0 && (
        <div
          className={cn("flex flex-col gap-1 py-6", {
            "opacity-60": disabled,
          })}
        >
          {auditRows.map((row) => (
            <div key={row.key} className="flex items-center gap-2 rounded-sm py-1">
              <row.icon className="size-3.5 shrink-0 text-placeholder" />
              <span className="text-caption-md-regular text-placeholder">{row.text}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
});
