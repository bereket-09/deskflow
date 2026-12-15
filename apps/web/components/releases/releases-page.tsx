/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
import { setToast } from "@plane/blocks/toast";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { cn } from "@plane/utils";
import { StatusLozenge } from "@/components/common/status-lozenge";
import { EmptyState, errorText } from "@/components/support/ui";
import { useProject } from "@/hooks/store/use-project";
import { useUserPermissions } from "@/hooks/store/user";
import { ReleaseNotesPanel } from "@/components/releases/release-notes-panel";
import { WorkTypeIcon } from "@/components/work-types/work-type-icon";
import { formatShortDate, todayISODate, useWorkitemsConfig } from "@/components/workitems-admin/shared";
import { jqlService } from "@/services/jql.service";
import type { TRelease, TReleaseStatus } from "@/services/workitems-admin.service";
import { workitemsAdminService } from "@/services/workitems-admin.service";

type Props = { workspaceSlug: string; projectId: string };

const TABS: { key: "unreleased" | "released" | "all"; label: string }[] = [
  { key: "unreleased", label: "Unreleased" },
  { key: "released", label: "Released" },
  { key: "all", label: "All" },
];

/**
 * Jira's Releases page for a project: each version with its progress, a Release / Unrelease action for admins
 * and the work items fixed in it (click a row to open them). Editing names and dates lives in project settings.
 */
export const ReleasesPage = observer(function ReleasesPage({ workspaceSlug, projectId }: Props) {
  const { data: config, isLoading, mutate } = useWorkitemsConfig(workspaceSlug, projectId);
  const { allowPermissions } = useUserPermissions();
  const { getProjectById } = useProject();
  const projectKey = getProjectById(projectId)?.identifier ?? "";
  const canAdmin = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.PROJECT, workspaceSlug, projectId);
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("unreleased");
  const [openId, setOpenId] = useState<string | null>(null);
  const [notesId, setNotesId] = useState<string | null>(null);
  const today = todayISODate();

  const versions = (config?.versions ?? []).filter((v) => v.status !== "archived");
  const rows = versions.filter((v) => tab === "all" || v.status === tab);

  const setStatus = async (release: TRelease, status: TReleaseStatus) => {
    try {
      await workitemsAdminService.updateVersion(workspaceSlug, projectId, release.id, { status });
      await mutate();
      setToast({
        type: "success",
        title: status === "released" ? "Release shipped" : "Release reopened",
        message: release.name,
      });
    } catch (err) {
      setToast({ type: "error", title: "Could not update release", message: errorText(err) });
    }
  };

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-4 p-6">
      <div className="flex items-end justify-between gap-4">
        <div>
          <h1 className="text-18 font-semibold text-primary">Releases</h1>
          <p className="text-13 text-tertiary">
            Versions your work ships in. Edit names and dates in project settings.
          </p>
        </div>
        {canAdmin && (
          <a
            href={`/${workspaceSlug}/settings/projects/${projectId}/releases`}
            className="text-13 font-medium text-accent-primary hover:underline"
          >
            Manage releases
          </a>
        )}
      </div>
      <div className="flex items-center gap-4 border-b border-subtle" role="tablist">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={tab === t.key}
            onClick={() => setTab(t.key)}
            className={cn(
              "-mb-px border-b-2 px-1 pb-2 text-13 font-medium",
              tab === t.key
                ? "border-accent-strong text-primary"
                : "border-transparent text-tertiary hover:text-primary"
            )}
          >
            {t.label}
            <span className="ml-1.5 text-11 text-tertiary">
              {versions.filter((v) => t.key === "all" || v.status === t.key).length}
            </span>
          </button>
        ))}
      </div>
      {isLoading ? (
        <div className="h-32 animate-pulse rounded-lg bg-layer-1" aria-busy="true" />
      ) : rows.length === 0 ? (
        <EmptyState
          title={versions.length === 0 ? "No releases yet" : "Nothing here"}
          body={
            versions.length === 0
              ? "Create a release in project settings, then set it as the fix version on work items."
              : "No releases in this tab."
          }
        />
      ) : (
        <ul className="divide-y divide-subtle">
          {rows.map((v) => (
            <ReleaseRow
              key={v.id}
              release={v}
              open={openId === v.id}
              overdue={v.status === "unreleased" && !!v.release_date && v.release_date < today}
              canAdmin={canAdmin}
              workspaceSlug={workspaceSlug}
              projectId={projectId}
              projectKey={projectKey}
              notesOpen={notesId === v.id}
              onNotes={() => setNotesId(notesId === v.id ? null : v.id)}
              onNotesSaved={() => void mutate()}
              onToggle={() => setOpenId(openId === v.id ? null : v.id)}
              onStatus={(status) => void setStatus(v, status)}
            />
          ))}
        </ul>
      )}
    </div>
  );
});

function ReleaseRow(props: {
  release: TRelease;
  open: boolean;
  overdue: boolean;
  canAdmin: boolean;
  workspaceSlug: string;
  projectId: string;
  projectKey: string;
  onToggle: () => void;
  notesOpen: boolean;
  onNotes: () => void;
  onNotesSaved: () => void;
  onStatus: (status: TReleaseStatus) => void;
}) {
  const { release: v, open, overdue, canAdmin, workspaceSlug, projectId } = props;
  const pct = v.issue_count > 0 ? Math.round((v.done_count / v.issue_count) * 100) : 0;
  return (
    <li className="py-3">
      <div className="flex items-center gap-4">
        <button
          type="button"
          aria-expanded={open}
          onClick={props.onToggle}
          className="grid min-w-0 flex-1 grid-cols-[minmax(0,1.5fr)_8.5rem_minmax(0,9rem)_8rem] items-center gap-4 text-left"
        >
          <span className="min-w-0">
            <span className="block truncate text-14 font-medium text-primary">{v.name}</span>
            {v.description && <span className="block truncate text-12 text-tertiary">{v.description}</span>}
          </span>
          <span>
            <StatusLozenge
              name={v.status === "released" ? "Released" : "Unreleased"}
              group={v.status === "released" ? "completed" : "started"}
              size="sm"
            />
          </span>
          <span
            className="flex items-center gap-2"
            title={v.issue_count ? `${v.done_count} done of ${v.issue_count}` : "No work items"}
          >
            <span className="h-1.5 w-full overflow-hidden rounded-full bg-layer-2">
              <span
                className={cn("block h-full rounded-full", pct === 100 ? "bg-success-primary" : "bg-accent-primary")}
                style={{ width: `${pct}%` }}
              />
            </span>
            <span className="text-12 text-secondary tabular-nums">
              {v.done_count}/{v.issue_count}
            </span>
          </span>
          <span className={cn("text-12", overdue ? "font-medium text-warning-primary" : "text-secondary")}>
            {v.status === "released"
              ? formatShortDate(v.released_at?.slice(0, 10) ?? v.release_date)
              : formatShortDate(v.release_date)}
          </span>
        </button>
        <button
          type="button"
          className="text-13 font-medium text-accent-primary hover:underline"
          onClick={props.onNotes}
        >
          Release notes
        </button>
        {canAdmin && (
          <button
            type="button"
            className="text-13 font-medium text-accent-primary hover:underline"
            onClick={() => props.onStatus(v.status === "released" ? "unreleased" : "released")}
          >
            {v.status === "released" ? "Unrelease" : "Release"}
          </button>
        )}
      </div>
      {props.notesOpen && (
        <ReleaseNotesPanel
          release={v}
          workspaceSlug={workspaceSlug}
          projectId={projectId}
          canAdmin={canAdmin}
          onSaved={props.onNotesSaved}
        />
      )}
      {open && (
        <ReleaseItems release={v} workspaceSlug={workspaceSlug} projectId={projectId} projectKey={props.projectKey} />
      )}
    </li>
  );
}

const jqlQuote = (text: string) => `"${text.replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;

function ReleaseItems({
  release,
  workspaceSlug,
  projectId,
  projectKey,
}: {
  release: TRelease;
  workspaceSlug: string;
  projectId: string;
  projectKey: string;
}) {
  const jql = `project = ${jqlQuote(projectKey)} AND fixVersion = ${jqlQuote(release.name)} ORDER BY created DESC`;
  const { data, error } = useSWR(
    projectKey ? ["release-items", workspaceSlug, projectId, release.id] : null,
    () => jqlService.search(workspaceSlug, { jql, max_results: 100 }),
    { revalidateOnFocus: false }
  );
  const { data: config } = useWorkitemsConfig(workspaceSlug, projectId);
  const typeById = new Map((config?.types ?? []).map((t) => [t.id, t]));

  return (
    <div className="mt-3 pl-1">
      {error ? (
        <p className="text-13 text-tertiary">Could not load the work items.</p>
      ) : !data ? (
        <div className="h-16 animate-pulse rounded bg-layer-1" aria-busy="true" />
      ) : data.issues.length === 0 ? (
        <p className="text-13 text-tertiary">No work items have this fix version yet.</p>
      ) : (
        <ul>
          {data.issues.map((i) => {
            const type = i.type_id ? typeById.get(i.type_id) : undefined;
            return (
              <li key={i.id}>
                <a
                  href={`/${workspaceSlug}/browse/${i.key}/`}
                  className="grid grid-cols-[1rem_5.5rem_minmax(0,1fr)_auto] items-center gap-3 rounded px-2 py-1.5 text-13 hover:bg-layer-1"
                >
                  {type ? <WorkTypeIcon icon={type.icon} color={type.color} name={type.name} size={14} /> : <span />}
                  <span className="text-tertiary">{i.key}</span>
                  <span className="truncate text-primary">{i.name}</span>
                  {i.state && <StatusLozenge name={i.state.name} group={i.state.group} size="sm" />}
                </a>
              </li>
            );
          })}
        </ul>
      )}
      {data && data.total > data.issues.length && (
        <p className="px-2 pt-1 text-12 text-tertiary">
          Showing {data.issues.length} of {data.total}.
        </p>
      )}
      <a
        href={`/${workspaceSlug}/search?jql=${encodeURIComponent(jql)}`}
        className="mt-1 inline-block px-2 text-12 font-medium text-accent-primary hover:underline"
      >
        Open in issue navigator
      </a>
    </div>
  );
}
