/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useRef, useState } from "react";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
// plane imports
import type { EditorRefApi } from "@plane/editor";
import type { TIssueComment, TCommentsOperations } from "@plane/types";
// hooks
import { EIssueServiceType } from "@plane/types";
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
// local imports
import { CommentQuickActions } from "../quick-actions";
import { CommentReplies } from "../replies";
import { CommentCardDisplay } from "./display";

type TCommentCard = {
  workspaceSlug: string;
  entityId: string;
  comment: TIssueComment | undefined;
  activityOperations: TCommentsOperations;
  ends: "top" | "bottom" | undefined;
  showAccessSpecifier: boolean;
  showCopyLinkOption: boolean;
  enableReplies: boolean;
  disabled?: boolean;
  projectId?: string;
};

export const CommentCard = observer(function CommentCard(props: TCommentCard) {
  const {
    workspaceSlug,
    entityId,
    comment,
    activityOperations,
    ends,
    showAccessSpecifier,
    showCopyLinkOption,
    enableReplies,
    disabled = false,
    projectId,
  } = props;
  // states
  const [isEditing, setIsEditing] = useState(false);
  const [isReplying, setIsReplying] = useState(false);
  // store hooks
  const {
    comment: { getRepliesByCommentId },
  } = useIssueDetail();
  // epics keep their comments in their own store; one of the two lists is always empty
  const {
    comment: { getRepliesByCommentId: getEpicRepliesByCommentId },
  } = useIssueDetail(EIssueServiceType.EPICS);
  // refs
  const readOnlyEditorRef = useRef<EditorRefApi>(null);
  // derived values
  const workspaceId = comment?.workspace;

  if (!comment || !workspaceId) return null;

  // Threads are one level deep: only a top-level comment has replies and can be replied to.
  const canHaveReplies = enableReplies && !comment.parent;
  const replies = canHaveReplies
    ? [...getRepliesByCommentId(entityId, comment.id), ...getEpicRepliesByCommentId(entityId, comment.id)]
    : [];
  const isDeletedPlaceholder = comment.external_source === "comment_deleted";
  // the placeholder only exists to hold its replies
  if (isDeletedPlaceholder && replies.length === 0) return null;

  return (
    <CommentCardDisplay
      activityOperations={activityOperations}
      entityId={entityId}
      comment={comment}
      disabled={disabled}
      projectId={projectId}
      readOnlyEditorRef={readOnlyEditorRef}
      showAccessSpecifier={showAccessSpecifier}
      workspaceId={workspaceId}
      workspaceSlug={workspaceSlug}
      isEditing={isEditing}
      setIsEditing={setIsEditing}
      showConnector={ends !== "bottom"}
      isDeleted={isDeletedPlaceholder}
      renderFooter={(reactions) =>
        canHaveReplies ? (
          <div className="flex flex-col gap-2">
            {(reactions || (!disabled && !isReplying)) && (
              <div className="flex flex-wrap items-center gap-2">
                {reactions}
                {!disabled && !isReplying && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    stretch="auto"
                    label="Reply"
                    onClick={() => setIsReplying(true)}
                  />
                )}
              </div>
            )}
            <CommentReplies
              workspaceSlug={workspaceSlug}
              workspaceId={workspaceId}
              entityId={entityId}
              projectId={projectId}
              parentId={comment.id}
              replies={replies}
              activityOperations={activityOperations}
              disabled={disabled}
              showCopyLinkOption={showCopyLinkOption}
              isComposerOpen={isReplying}
              onCloseComposer={() => setIsReplying(false)}
            />
          </div>
        ) : (
          reactions
        )
      }
      renderQuickActions={() => (
        <CommentQuickActions
          activityOperations={activityOperations}
          comment={comment}
          setEditMode={() => setIsEditing(true)}
          showAccessSpecifier={showAccessSpecifier}
          showCopyLinkOption={showCopyLinkOption}
        />
      )}
    />
  );
});
