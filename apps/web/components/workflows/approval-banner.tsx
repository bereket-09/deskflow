/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import useSWR from "swr";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { TextArea, errorText } from "@/components/support/ui";
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { workflowsService } from "@/services/workflows.service";

export const approvalKey = (workspaceSlug: string, projectId: string, issueId: string) =>
  ["issue-approval", workspaceSlug, projectId, issueId] as const;

type Props = { workspaceSlug: string; projectId: string; issueId: string; stateId: string | null | undefined };

/** "Waiting for approval to move to <State>": Approve / Reject for approvers, "Requested by X" for everyone else. */
export const ApprovalBanner = observer(function ApprovalBanner(props: Props) {
  const { workspaceSlug, projectId, issueId, stateId } = props;
  const { fetchIssue, fetchActivities } = useIssueDetail();
  const { data: request, mutate } = useSWR(
    [...approvalKey(workspaceSlug, projectId, issueId), stateId],
    () => workflowsService.getIssueApproval(workspaceSlug, projectId, issueId),
    { revalidateOnFocus: true, refreshInterval: 30_000, shouldRetryOnError: false }
  );
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);

  if (!request || request.status !== "pending") return null;

  const decide = async (approve: boolean) => {
    setBusy(true);
    try {
      const result = await workflowsService.decideApproval(workspaceSlug, projectId, issueId, approve, reason);
      setRejecting(false);
      setReason("");
      if (approve && result.status === "approved")
        setToast({ type: "success", title: `Moved to ${result.to_state_name}` });
      else if (approve)
        setToast({
          type: "success",
          title: "Approved",
          message: `${result.approved_count} of ${result.required_count} approvals`,
        });
      else setToast({ type: "success", title: "Rejected", message: "The work item stays where it is." });
      await mutate();
      await Promise.all([
        fetchIssue(workspaceSlug, projectId, issueId),
        fetchActivities(workspaceSlug, projectId, issueId),
      ]);
    } catch (err) {
      setToast({ type: "error", title: "Could not save your decision", message: errorText(err) });
      await mutate();
    } finally {
      setBusy(false);
    }
  };

  const progress =
    request.required_count > 1 ? ` (${request.approved_count} of ${request.required_count} approvals)` : "";

  return (
    <div className="flex flex-col gap-2 rounded-md bg-layer-1 px-3 py-2.5 text-13" role="status">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <p className="min-w-0 flex-1 text-primary">
          Waiting for approval to move to <span className="font-medium">{request.to_state_name}</span>
          {progress}
          <span className="text-tertiary"> · Requested by {request.requested_by_name}</span>
        </p>
        {request.can_decide && !rejecting && (
          <div className="flex shrink-0 gap-2">
            <Button
              variant="primary"
              size="sm"
              stretch="auto"
              disabled={busy}
              onClick={() => void decide(true)}
              label="Approve"
            />
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              disabled={busy}
              onClick={() => setRejecting(true)}
              label="Reject"
            />
          </div>
        )}
      </div>
      {request.can_decide && rejecting && (
        <div className="flex flex-col gap-2">
          <TextArea
            // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor)
            autoFocus
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Why are you rejecting it?"
            className="min-h-16"
          />
          <div className="flex gap-2">
            <Button
              variant="primary"
              size="sm"
              stretch="auto"
              disabled={busy || !reason.trim()}
              onClick={() => void decide(false)}
              label="Reject"
            />
            <Button
              variant="ghost"
              size="sm"
              stretch="auto"
              disabled={busy}
              onClick={() => setRejecting(false)}
              label="Cancel"
            />
          </div>
        </div>
      )}
    </div>
  );
});
