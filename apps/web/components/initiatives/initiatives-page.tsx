/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import { useNavigate } from "react-router";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { useUserPermissions } from "@/hooks/store/user";
import { initiativesService } from "@/services/initiatives.service";
import { InitiativeModal } from "./initiative-modal";
import { InitiativeStatus, PersonAvatar, ProgressBar, fmtDate } from "./common";

const COLS = "grid-cols-[minmax(0,1fr)_9rem_6.5rem_11rem_12rem]";

/** Fork: workspace initiatives — groups of epics and projects with a rolled-up progress bar. */
export const InitiativesPage = observer(function InitiativesPage({ workspaceSlug }: { workspaceSlug: string }) {
  const navigate = useNavigate();
  const { allowPermissions } = useUserPermissions();
  const canEdit = allowPermissions(
    [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
    EUserPermissionsLevel.WORKSPACE,
    workspaceSlug
  );
  const [creating, setCreating] = useState(false);
  const { data, error, mutate } = useSWR(["initiatives", workspaceSlug], () => initiativesService.list(workspaceSlug), {
    revalidateOnFocus: false,
  });

  return (
    <div className="h-full overflow-y-auto px-8 py-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-h4-semibold text-primary">Initiatives</h1>
          <p className="mt-1 text-13 text-tertiary">
            Group epics and whole projects across boards and follow them together.
          </p>
        </div>
        {canEdit && (
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label="Create initiative"
            onClick={() => setCreating(true)}
          />
        )}
      </div>
      {error && <p className="mt-6 text-13 text-tertiary">Couldn&apos;t load initiatives.</p>}
      {!data && !error && <p className="mt-6 text-13 text-tertiary">Loading…</p>}
      {data && data.length === 0 && <p className="mt-6 text-13 text-tertiary">No initiatives yet.</p>}
      {data && data.length > 0 && (
        <div className="mt-5 max-w-6xl">
          <div
            className={`grid ${COLS} gap-4 border-b border-subtle px-3 pb-2 text-11 font-medium tracking-wide text-tertiary uppercase`}
          >
            <span>Name</span>
            <span>Lead</span>
            <span>Status</span>
            <span>Dates</span>
            <span>Progress</span>
          </div>
          {data.map((i) => (
            <button
              key={i.id}
              type="button"
              onClick={() => navigate(`/${workspaceSlug}/initiatives/${i.id}/`)}
              className={`grid ${COLS} w-full items-center gap-4 border-b border-subtle px-3 py-2.5 text-left hover:bg-layer-1`}
            >
              <div className="min-w-0">
                <div className="truncate text-13 font-medium text-primary">{i.name}</div>
                <div className="text-12 text-tertiary">
                  {i.epic_count} epic{i.epic_count === 1 ? "" : "s"} · {i.project_count} project
                  {i.project_count === 1 ? "" : "s"}
                </div>
              </div>
              <PersonAvatar person={i.lead_detail} />
              <InitiativeStatus status={i.status} />
              <span className="text-12 text-secondary tabular-nums">
                {fmtDate(i.start_date)} – {fmtDate(i.target_date)}
              </span>
              <ProgressBar progress={i.progress} />
            </button>
          ))}
        </div>
      )}
      {creating && (
        <InitiativeModal
          workspaceSlug={workspaceSlug}
          open
          onClose={() => setCreating(false)}
          onSaved={(created) => {
            void mutate();
            navigate(`/${workspaceSlug}/initiatives/${created.id}/`);
          }}
        />
      )}
    </div>
  );
});
