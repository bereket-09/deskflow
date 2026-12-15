/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useId, useMemo } from "react";
import { observer } from "mobx-react";
// plane package imports
import type { TActivityFilters } from "@plane/constants";
import { E_SORT_ORDER, EActivityFilterType, defaultActivityFilters } from "@plane/constants";
import { useLocalStorage } from "@plane/hooks";
// i18n
import { useTranslation } from "@plane/i18n";
//types
import type { TFileSignedURLResponse, TIssueComment } from "@plane/types";
// components
import { useRolePermissions } from "@/hooks/use-role-permissions";
import { CommentCreate } from "@/components/comments/comment-create";
// hooks
import { useProject } from "@/hooks/store/use-project";
import { SupportTicketPanel } from "@/components/support/ticket-panel";
import { useSupportDesk } from "@/components/support/use-support-desk";
// local imports
import { IssueActivityCommentRoot } from "./activity-comment-root";
import type { TActivityTab } from "./activity-tabs";
import { ActivityTabs, getActivityTabId, getActivityTabPanelId } from "./activity-tabs";
import { useWorkItemCommentOperations } from "./helper";
import { ActivitySortRoot } from "./sort-root";
import { WorklogTab } from "@/components/time-tracking/worklog-tab";

type TIssueActivity = {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
  disabled?: boolean;
  isIntakeIssue?: boolean;
};

type TActivityTabKey = "all" | "comment" | "history" | "worklog";

// fork: open on Comments (the conversation), not the full mixed feed
const DEFAULT_ACTIVITY_TAB: TActivityTabKey = "comment";

/** What each activity tab lists, as in Jira: All, Comments, History, Work log. */
const ACTIVITY_TAB_FILTERS: Record<TActivityTabKey, TActivityFilters[]> = {
  all: [...defaultActivityFilters, EActivityFilterType.DEFAULT],
  comment: [EActivityFilterType.COMMENT],
  history: [
    EActivityFilterType.ACTIVITY,
    EActivityFilterType.STATE,
    EActivityFilterType.ASSIGNEE,
    EActivityFilterType.DEFAULT,
  ],
  worklog: [],
};

const isActivityTabKey = (key: string | null | undefined): key is TActivityTabKey =>
  !!key && Object.prototype.hasOwnProperty.call(ACTIVITY_TAB_FILTERS, key);

export type TActivityOperations = {
  createComment: (data: Partial<TIssueComment>) => Promise<TIssueComment>;
  updateComment: (commentId: string, data: Partial<TIssueComment>) => Promise<void>;
  removeComment: (commentId: string) => Promise<void>;
  uploadCommentAsset: (blockId: string, file: File, commentId?: string) => Promise<TFileSignedURLResponse>;
};

export const IssueActivity = observer(function IssueActivity(props: TIssueActivity) {
  const { workspaceSlug, projectId, issueId, disabled = false, isIntakeIssue = false } = props;
  const roles = useRolePermissions(workspaceSlug, projectId);
  // i18n
  const { t } = useTranslation();
  // hooks
  const { setValue: setSortOrder, storedValue: sortOrder } = useLocalStorage("activity_sort_order", E_SORT_ORDER.ASC);

  const { getProjectById } = useProject();

  const { setValue: setActiveTabKey, storedValue: storedActiveTabKey } = useLocalStorage<string>(
    // new key so everyone who had "All" saved starts on Comments once
    "issue_activity_tab",
    DEFAULT_ACTIVITY_TAB
  );
  const tabIdPrefix = useId();

  const activityTabs: TActivityTab<TActivityTabKey>[] = [
    { key: "all", label: t("common.all") },
    { key: "comment", label: t("common.comments") },
    { key: "history", label: "History" },
    { key: "worklog", label: "Work log" },
  ];
  const activeTabKey = isActivityTabKey(storedActiveTabKey) ? storedActiveTabKey : DEFAULT_ACTIVITY_TAB;
  const activeTabFilters = ACTIVITY_TAB_FILTERS[activeTabKey];

  const toggleSortOrder = () => {
    setSortOrder(sortOrder === E_SORT_ORDER.ASC ? E_SORT_ORDER.DESC : E_SORT_ORDER.ASC);
  };

  // helper hooks
  const activityOperations = useWorkItemCommentOperations(workspaceSlug, projectId, issueId);

  const project = getProjectById(projectId);
  const supportDesk = useSupportDesk(workspaceSlug, projectId);
  const isSupportTicket = !!supportDesk && !isIntakeIssue;
  const renderCommentCreationBox = useMemo(
    () => (
      <CommentCreate
        workspaceSlug={workspaceSlug}
        entityId={issueId}
        activityOperations={activityOperations}
        projectId={projectId}
        supportMode={isSupportTicket}
      />
    ),
    [workspaceSlug, issueId, activityOperations, projectId, isSupportTicket]
  );
  if (!project) return <></>;

  const tabPanelId = getActivityTabPanelId(tabIdPrefix);
  const showCommentBox = !disabled && roles.can("comment") && (activeTabKey === "all" || activeTabKey === "comment");

  return (
    <div className="py-8">
      {isSupportTicket && <SupportTicketPanel workspaceSlug={workspaceSlug} issueId={issueId} />}
      <ActivityTabs
        tabs={activityTabs}
        activeTab={activeTabKey}
        onTabChange={(key) => setActiveTabKey(key)}
        idPrefix={tabIdPrefix}
        ariaLabel={t("common.activity")}
        actionsElement={
          <>
            <ActivitySortRoot sortOrder={sortOrder || E_SORT_ORDER.ASC} toggleSort={toggleSortOrder} />
          </>
        }
      />

      {/* rendering activity */}
      <div
        id={tabPanelId}
        role="tabpanel"
        aria-labelledby={getActivityTabId(tabIdPrefix, activeTabKey)}
        className="flex flex-col gap-5 py-6"
      >
        {activeTabKey === "worklog" ? (
          <WorklogTab workspaceSlug={workspaceSlug} projectId={projectId} issueId={issueId} disabled={disabled} />
        ) : (
          <div className="min-h-[200px]">
            <div className="space-y-3">
              {showCommentBox && sortOrder === E_SORT_ORDER.DESC && renderCommentCreationBox}
              <IssueActivityCommentRoot
                projectId={projectId}
                workspaceSlug={workspaceSlug}
                isIntakeIssue={isIntakeIssue}
                issueId={issueId}
                selectedFilters={activeTabFilters}
                activityOperations={activityOperations}
                showAccessSpecifier={!!project.anchor || isSupportTicket}
                disabled={disabled}
                sortOrder={sortOrder || E_SORT_ORDER.ASC}
              />
              {showCommentBox && sortOrder === E_SORT_ORDER.ASC && renderCommentCreationBox}
            </div>
          </div>
        )}
      </div>
    </div>
  );
});
