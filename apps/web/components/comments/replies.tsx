/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import { observer } from "mobx-react";
// plane imports
import { Avatar } from "@makeplane/propel/components/avatar";
import { Button } from "@makeplane/propel/components/button";
import { ActivityTimelineTimestamp } from "@plane/blocks/activity";
import { EmojiReactionButton, EmojiReactionPicker } from "@plane/blocks/emoji-reaction";
import type { EditorRefApi } from "@plane/editor";
import type { TCommentsOperations, TIssueComment } from "@plane/types";
import { cn, calculateTimeAgo, getFileURL, renderFormattedDate, renderFormattedTime } from "@plane/utils";
// components
import { LiteTextEditor } from "@/components/editor/lite-text";
// hooks
import { useMember } from "@/hooks/store/use-member";
// local imports
import { CommentCardEditForm } from "./card/edit-form";
import { CommentReactions } from "./comment-reaction";
import { CommentCreate } from "./comment-create";
import { CommentQuickActions } from "./quick-actions";

/** More replies than this collapse behind a "Show N replies" button. */
export const REPLIES_COLLAPSE_THRESHOLD = 2;

type TCommentReplyItem = {
  workspaceSlug: string;
  workspaceId: string;
  projectId?: string;
  reply: TIssueComment;
  activityOperations: TCommentsOperations;
  disabled: boolean;
  showCopyLinkOption: boolean;
};

/** One reply in a thread: same edit, delete and reactions as a comment, in a compact layout. */
const CommentReplyItem = observer(function CommentReplyItem(props: TCommentReplyItem) {
  const { workspaceSlug, workspaceId, projectId, reply, activityOperations, disabled, showCopyLinkOption } = props;
  // states
  const [isEditing, setIsEditing] = useState(false);
  const [isPickerOpen, setIsPickerOpen] = useState(false);
  const [isHighlighted, setIsHighlighted] = useState(false);
  // refs
  const readOnlyEditorRef = useRef<EditorRefApi>(null);
  // store hooks
  const { getUserDetails } = useMember();
  // derived values
  const userDetails = getUserDetails(reply.actor);
  const displayName = reply.actor_detail?.is_bot
    ? reply.actor_detail?.first_name + "Bot"
    : (userDetails?.display_name ?? reply.actor_detail?.display_name);
  const avatarUrl = userDetails?.avatar_url ?? reply.actor_detail?.avatar_url;
  const blockId = `comment-${reply.id}`;
  const userReactions = activityOperations.userReactions(reply.id);
  const reactionIds = activityOperations.reactionIds(reply.id);
  const hasReactions = !!reactionIds && Object.keys(reactionIds).some((key) => reactionIds[key]?.length > 0);

  // highlight when opened from a deep link (…#comment-<id>)
  useEffect(() => {
    if (typeof window === "undefined" || window.location.hash !== `#${blockId}`) return;
    document.getElementById(blockId)?.scrollIntoView({ block: "center" });
    setIsHighlighted(true);
    const timeout = setTimeout(() => setIsHighlighted(false), 8000);
    return () => clearTimeout(timeout);
  }, [blockId]);

  return (
    <div
      id={blockId}
      className={cn("flex items-start gap-2.5 rounded-lg py-2 transition-colors duration-500", {
        "bg-accent-subtle": isHighlighted,
      })}
    >
      <div className="mt-0.5 flex shrink-0 items-center justify-center">
        <Avatar alt={displayName} fallback={displayName?.[0]?.toUpperCase()} size="xs" src={getFileURL(avatarUrl)} />
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <div className="flex min-h-6 min-w-0 items-center gap-2">
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-1.5">
            <span className="truncate text-body-xs-medium text-primary">{displayName}</span>
            <ActivityTimelineTimestamp
              tooltip={`${renderFormattedDate(reply.created_at)} at ${renderFormattedTime(reply.created_at)}`}
            >
              {calculateTimeAgo(reply.created_at)}
              {reply.edited_at && " (edited)"}
            </ActivityTimelineTimestamp>
          </div>
          {!disabled && !isEditing && (
            <div className="flex shrink-0 items-center gap-1">
              <EmojiReactionPicker
                isOpen={isPickerOpen}
                handleToggle={setIsPickerOpen}
                onChange={(emoji) => {
                  if (userReactions) void activityOperations.react(reply.id, emoji, userReactions);
                }}
                disabled={disabled}
                render={<EmojiReactionButton />}
                placement="bottom-start"
              />
              <CommentQuickActions
                activityOperations={activityOperations}
                comment={reply}
                setEditMode={() => setIsEditing(true)}
                showAccessSpecifier={false}
                showCopyLinkOption={showCopyLinkOption}
              />
            </div>
          )}
        </div>
        <div className="min-w-0 text-body-xs-regular text-primary">
          {isEditing ? (
            <CommentCardEditForm
              activityOperations={activityOperations}
              comment={reply}
              isEditing={isEditing}
              readOnlyEditorRef={readOnlyEditorRef.current}
              setIsEditing={setIsEditing}
              projectId={projectId}
              workspaceId={workspaceId}
              workspaceSlug={workspaceSlug}
            />
          ) : (
            <LiteTextEditor
              editable={false}
              ref={readOnlyEditorRef}
              id={reply.id}
              initialValue={reply.comment_html ?? ""}
              workspaceId={workspaceId}
              workspaceSlug={workspaceSlug}
              containerClassName="p-0!"
              projectId={projectId?.toString()}
              displayConfig={{ fontSize: "small-font" }}
              parentClassName="border-none"
            />
          )}
        </div>
        {!isEditing && hasReactions && !disabled && (
          <CommentReactions comment={reply} disabled={disabled} activityOperations={activityOperations} />
        )}
      </div>
    </div>
  );
});

type TCommentReplies = {
  workspaceSlug: string;
  workspaceId: string;
  entityId: string;
  projectId?: string;
  parentId: string;
  replies: TIssueComment[];
  activityOperations: TCommentsOperations;
  disabled: boolean;
  showCopyLinkOption: boolean;
  /** The composer is open (driven by the parent's "Reply" action). */
  isComposerOpen: boolean;
  onCloseComposer: () => void;
};

/**
 * The replies under a comment, indented with a rail, plus the inline reply composer. With more than
 * two replies the thread is collapsed behind "Show N replies".
 */
export const CommentReplies = observer(function CommentReplies(props: TCommentReplies) {
  const {
    workspaceSlug,
    workspaceId,
    entityId,
    projectId,
    parentId,
    replies,
    activityOperations,
    disabled,
    showCopyLinkOption,
    isComposerOpen,
    onCloseComposer,
  } = props;
  // open the thread when a deep link points at one of its replies
  const linksToReply =
    typeof window !== "undefined" && replies.some((reply) => window.location.hash === `#comment-${reply.id}`);
  const [isExpanded, setIsExpanded] = useState(linksToReply);

  if (replies.length === 0 && !isComposerOpen) return null;

  const isCollapsed = replies.length > REPLIES_COLLAPSE_THRESHOLD && !isExpanded;

  return (
    <div className="flex flex-col border-l-2 border-subtle pl-3">
      {isCollapsed ? (
        <div className="py-1">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            stretch="auto"
            label={`Show ${replies.length} replies`}
            onClick={() => setIsExpanded(true)}
          />
        </div>
      ) : (
        <>
          {replies.map((reply) => (
            <CommentReplyItem
              key={reply.id}
              workspaceSlug={workspaceSlug}
              workspaceId={workspaceId}
              projectId={projectId}
              reply={reply}
              activityOperations={activityOperations}
              disabled={disabled}
              showCopyLinkOption={showCopyLinkOption}
            />
          ))}
          {replies.length > REPLIES_COLLAPSE_THRESHOLD && (
            <div className="py-1">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                stretch="auto"
                label="Hide replies"
                onClick={() => setIsExpanded(false)}
              />
            </div>
          )}
        </>
      )}
      {isComposerOpen && !disabled && (
        <div className="py-2">
          <CommentCreate
            workspaceSlug={workspaceSlug}
            entityId={entityId}
            projectId={projectId}
            activityOperations={activityOperations}
            parentId={parentId}
            onCancel={onCloseComposer}
            onSubmitCallback={() => {
              setIsExpanded(true);
              onCloseComposer();
            }}
          />
        </div>
      )}
    </div>
  );
});
