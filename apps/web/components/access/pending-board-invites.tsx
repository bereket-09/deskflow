/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
// services
import { accessService } from "@/services/access.service";

type Props = {
  workspaceSlug: string;
  /** Only the invitations for this board; all boards the person manages when omitted. */
  projectId?: string;
  canEdit: boolean;
  refreshKey?: number;
};

export const PendingBoardInvites = observer(function PendingBoardInvites(props: Props) {
  const { workspaceSlug, projectId, canEdit, refreshKey = 0 } = props;
  const { data, mutate } = useSWR(["board-invites", workspaceSlug, projectId, refreshKey], () =>
    accessService.pending(workspaceSlug, projectId)
  );
  const rows = data?.results ?? [];
  if (rows.length === 0) return null;

  return (
    <div className="mb-4 flex flex-col">
      <div className="pb-2 text-body-xs-medium text-tertiary">Pending invitations ({rows.length})</div>
      {rows.map((r) => (
        <div
          key={r.email}
          className="flex items-center justify-between gap-3 border-b border-subtle py-2 text-body-xs-regular last:border-0"
        >
          <div className="min-w-0 flex-1 truncate">{r.email}</div>
          <div className="text-tertiary">{r.kind === "customer" ? "Customer" : "Staff"}</div>
          <div className="w-40 truncate text-tertiary">{r.boards.map((b) => b.identifier).join(", ")}</div>
          {canEdit && (
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="Withdraw"
              onClick={async () => {
                await accessService.withdraw(workspaceSlug, r.email, projectId);
                await mutate();
              }}
            />
          )}
        </div>
      ))}
    </div>
  );
});
